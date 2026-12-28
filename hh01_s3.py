"""HH-01 S3 public-source retrieval component (#19), dormant by default.

The existing harness_contract.Trace is the canonical phase contract. This module
does not create S2/Cache A, decide authority, dispatch an effect, call Trace.accept,
or authorize S4. The callback comes from a registered trusted supervisor, never
from user/model data. When no authentic issuer is registered, the bridge holds.

Provenance: AGY 39c5d8f, exact review delta 86aa4650; base Jardín ba945e3.
"""
from __future__ import annotations
import json
from harness_contract import Trace

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable, FrozenSet, Tuple


class SecurityRejectionError(Exception):
    """Raised when any S3 or Cache-B security, authority, or freshness invariant fails."""

    def __init__(self, code: str, detail: str) -> None:
        self.code = code
        self.detail = detail
        super().__init__(f"[{code}] {detail}")


ManifestVerifier = Callable[["MissionManifest", datetime], bool]


@dataclass(frozen=True)
class MissionManifest:
    """Mission manifest; authority must be verified by an injected supervisor callback."""

    mission_id: str
    run_id: str
    rev: str
    scope: str
    stage: str
    issued_at: datetime
    expires_at: datetime
    allowed_domains: FrozenSet[str]
    excluded_patterns: Tuple[str, ...] = field(default_factory=tuple)

    def validate(self, now: datetime | None = None) -> None:
        current = now or datetime.now(timezone.utc)
        if not all([self.mission_id, self.run_id, self.rev, self.scope, self.stage]):
            raise SecurityRejectionError(
                "MANIFEST_INCOMPLETE",
                "Manifest requires mission_id, run_id, rev, scope, and stage.",
            )
        if self.issued_at > current:
            raise SecurityRejectionError(
                "MANIFEST_FUTURE_ISSUED_AT",
                f"Manifest issued_at {self.issued_at.isoformat()} is in the future.",
            )
        if self.expires_at <= self.issued_at or self.expires_at <= current:
            raise SecurityRejectionError(
                "MANIFEST_EXPIRED",
                f"Manifest expired at {self.expires_at.isoformat()}.",
            )
        if not self.allowed_domains:
            raise SecurityRejectionError(
                "MANIFEST_NO_OFFICIAL_SOURCES",
                "Manifest must declare at least one official allowed domain.",
            )


@dataclass(frozen=True)
class EvidenceRecord:
    """Traceable S3 evidence unit with full URL+date+hash+run/rev/scope/stage/expiry metadata."""

    url: str
    fetched_at: datetime
    content_sha256: str
    run_id: str
    rev: str
    scope: str
    stage: str
    expiry: datetime
    mission_id: str
    source_tier: str
    content: str


import hashlib
import math
import re
import http.client
import ipaddress
import ssl
import socket
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Callable, Dict, Optional, Tuple, Union
from urllib.parse import urlsplit, unquote


MAX_PAYLOAD_BYTES = 1_048_576  # 1 MiB
MAX_CACHE_ENTRIES = 64
MAX_CACHE_TOTAL_BYTES = 4 * 1_048_576  # 4 MiB
MAX_TTL = timedelta(hours=24)
DEFAULT_TIMEOUT_SECONDS = 10.0
DEFAULT_DEADLINE_SECONDS = 15.0
FetchResult = Union[Tuple[int, str], Tuple[int, str, str]]
ClockFn = Callable[[], datetime]
MonotonicFn = Callable[[], float]


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _verify_manifest(
    manifest: MissionManifest,
    verifier: ManifestVerifier,
    now: datetime,
) -> None:
    manifest.validate(now=now)
    if not callable(verifier):
        raise SecurityRejectionError(
            "VERIFIER_MISSING",
            "A trusted supervisor manifest_verifier callback is required.",
        )
    if verifier(manifest, now) is not True:
        raise SecurityRejectionError(
            "AUTHORIZATION_REJECTED",
            "Supervisor verifier did not return exact True.",
        )


# Reviewed official public evidence origins. Adding a domain is a source-policy
# change, not a model-provided URL or a claim that arbitrary DNS is public.
REGISTERED_PUBLIC_HOSTS = frozenset({
    "docs.python.org", "docs.ollama.com", "docs.github.com", "github.com",
    "platform.openai.com", "developers.openai.com", "antigravity.google",
    "arxiv.org", "www.rfc-editor.org", "www.w3.org", "docs.rust-lang.org",
})


def _registered_public_host(host: str) -> bool:
    return isinstance(host, str) and host in REGISTERED_PUBLIC_HOSTS


def _public_ip(raw: str):
    addr = ipaddress.ip_address(raw)
    if (not addr.is_global or addr.is_multicast or addr.is_reserved or addr.is_loopback
        or addr.is_link_local or addr.is_unspecified or getattr(addr, "ipv4_mapped", None) is not None
        or getattr(addr, "scope_id", None) is not None or getattr(addr, "is_site_local", False)
        or getattr(addr, "sixtofour", None) is not None or getattr(addr, "teredo", None) is not None
        or (addr.version == 6 and any(addr in ipaddress.ip_network(n) for n in ("64:ff9b::/96", "64:ff9b:1::/48")))
        or (addr.version == 4 and any(addr in ipaddress.ip_network(n) for n in ("192.0.0.0/24", "192.88.99.0/24")))):
        raise SecurityRejectionError("NONPUBLIC_DNS", "A source resolved to a non-public destination.")
    return addr


def _connect_public_https(host, timeout, ctx, guard):
    """Resolve once, reject mixed public/private answers, connect pinned bytes.

    Stdlib HTTPSConnection still validates the certificate and SNI for the
    original registered hostname. No second DNS resolution, proxy or redirect.
    OS DNS/TLS may block; late setup is rejected before HTTP request bytes.
    """
    if not _registered_public_host(host):
        raise SecurityRejectionError("UNREGISTERED_PUBLIC_SOURCE", "Source is not in the reviewed registry.")
    if ctx.verify_mode != ssl.CERT_REQUIRED or ctx.check_hostname is not True:
        raise SecurityRejectionError("TLS_VALIDATION_REQUIRED", "TLS hostname validation is required.")
    guard()
    records = socket.getaddrinfo(host, 443, socket.AF_UNSPEC, socket.SOCK_STREAM, socket.IPPROTO_TCP)
    if not 1 <= len(records) <= 64:
        raise SecurityRejectionError("NONPUBLIC_DNS", "Invalid or empty resolution.")
    vetted = []
    for family, kind, proto, _, sockaddr in records:
        if family not in (socket.AF_INET, socket.AF_INET6) or kind != socket.SOCK_STREAM or proto != socket.IPPROTO_TCP or sockaddr[1] != 443:
            raise SecurityRejectionError("NONPUBLIC_DNS", "Unexpected DNS socket address.")
        addr = _public_ip(sockaddr[0])
        if (family == socket.AF_INET and (addr.version != 4 or len(sockaddr) != 2)) or (family == socket.AF_INET6 and (addr.version != 6 or len(sockaddr) != 4 or sockaddr[2:] != (0,0))):
            raise SecurityRejectionError("NONPUBLIC_DNS", "Unexpected IP family or scope.")
        vetted.append((family, kind, proto, sockaddr, addr))
    family, kind, proto, sockaddr, addr = vetted[0]
    guard()
    conn = http.client.HTTPSConnection(host, port=443, timeout=timeout, context=ctx)
    def pinned(address, requested_timeout, source_address=None):
        if address != (host, 443) or source_address is not None:
            raise SecurityRejectionError("DNS_PIN_MISMATCH", "Unexpected connection target.")
        remaining = guard()
        raw = socket.socket(family, kind, proto)
        try:
            raw.settimeout(min(timeout, remaining))
            # Numeric sockaddr from the vetted DNS response, no second resolver.
            raw.connect(sockaddr)
            if _public_ip(raw.getpeername()[0]) != addr or raw.getpeername()[1] != 443:
                raise SecurityRejectionError("DNS_PIN_MISMATCH", "Connected peer differs from vetted address.")
            raw.settimeout(min(timeout, guard()))
            return raw
        except BaseException:
            raw.close()
            raise
    conn._create_connection = pinned
    try:
        conn.connect()
        guard()
        if conn.sock is None or _public_ip(conn.sock.getpeername()[0]) != addr or conn.sock.getpeername()[1] != 443:
            raise SecurityRejectionError("DNS_PIN_MISMATCH", "TLS peer differs from vetted address.")
        return conn
    except BaseException:
        conn.close()
        raise


def _validate_canonical_https_url(
    url: str,
    allowed_domains: frozenset[str],
    *,
    is_redirect: bool = False,
) -> str:
    if not isinstance(url, str) or url != url.strip() or any(ord(c) < 32 or ord(c) == 127 or c == chr(92) for c in url):
        raise SecurityRejectionError("INVALID_URL", "Ambiguous URL.")
    if re.search(r"%(?![0-9A-Fa-f]{2})", url):
        raise SecurityRejectionError("INVALID_URL", "Malformed escape.")
    try:
        parsed = urlsplit(url)
    except ValueError as exc:
        raise SecurityRejectionError("INVALID_URL", "Malformed URL.") from exc
    if parsed.fragment:
        raise SecurityRejectionError("INVALID_URL", "URL fragments are not evidence targets.")
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        raise SecurityRejectionError(
            "REDIRECT_OUTSIDE_ALLOWLIST" if is_redirect else "DISALLOWED_SOURCE_SCHEME",
            "S3 requires an exact HTTPS URL.",
        )
    if parsed.username is not None or parsed.password is not None:
        raise SecurityRejectionError(
            "USERINFO_FORBIDDEN",
            "URL userinfo (username/password) is forbidden.",
        )
    try:
        port = parsed.port
    except ValueError as exc:
        raise SecurityRejectionError("DISALLOWED_PORT", "Invalid URL port.") from exc
    if port is not None and port != 443:
        raise SecurityRejectionError(
            "DISALLOWED_PORT",
            f"Only default HTTPS port 443 is allowed; got {port}.",
        )
    canonical_host = parsed.hostname.lower().rstrip(".")
    exact_allowed = {d.lower().rstrip(".") for d in allowed_domains}
    if canonical_host not in exact_allowed:
        raise SecurityRejectionError(
            "REDIRECT_OUTSIDE_ALLOWLIST" if is_redirect else "DISALLOWED_SOURCE_DOMAIN",
            f"Domain '{canonical_host}' is not an exact match in allowed_domains.",
        )
    if parsed.hostname != canonical_host or not _registered_public_host(canonical_host):
        raise SecurityRejectionError("UNREGISTERED_PUBLIC_SOURCE", "Source is not in the reviewed registry.")
    return canonical_host


def _enforce_url_exclusion_before_io(url: str, excluded_patterns: Tuple[str, ...]) -> None:
    views = [url]
    try:
        for _ in range(3):
            decoded = unquote(views[-1], errors="strict")
            if decoded == views[-1]:
                break
            views.append(decoded)
        if unquote(views[-1], errors="strict") != views[-1]:
            raise SecurityRejectionError("INVALID_URL", "Ambiguous nested URL encoding.")
    except UnicodeError as exc:
        raise SecurityRejectionError("INVALID_URL", "Invalid encoded URL.") from exc
    if any(any(ord(c) < 32 or ord(c) == 127 or c == chr(92) for c in v) for v in views):
        raise SecurityRejectionError("INVALID_URL", "Decoded URL contains unsafe characters.")
    for pattern in excluded_patterns:
        if pattern and any(pattern in v for v in views):
            raise SecurityRejectionError(
                "EXCLUDED_BEFORE_IO",
                "URL matched an exclusion before I/O.",
            )


def _enforce_content_exclusion_before_exposure(content: str, excluded_patterns: Tuple[str, ...]) -> None:
    for pattern in excluded_patterns:
        if pattern and pattern in content:
            raise SecurityRejectionError(
                "EXCLUDED_BEFORE_EXPOSURE",
                "Content matched an exclusion before exposure.",
            )


def _validate_transport_bounds(status_code: int, content: str) -> None:
    if 300 <= status_code < 400:
        raise SecurityRejectionError(
            "REDIRECT_NOT_FOLLOWED",
            f"Rejected unverified HTTP redirect status {status_code} before any second I/O.",
        )
    if status_code != 200:
        raise SecurityRejectionError(
            "INVALID_HTTP_STATUS",
            f"Rejected HTTP status {status_code}; expected 200.",
        )
    if not content or not content.strip():
        raise SecurityRejectionError("EMPTY_RESPONSE", "Rejected empty response body.")
    if len(content.encode("utf-8")) > MAX_PAYLOAD_BYTES:
        raise SecurityRejectionError("PAYLOAD_TOO_LARGE", "Rejected payload exceeding 1 MiB.")


class HttpsTransport:
    """HTTPS without redirects; response deadline cancels its own connected socket.

    DNS, connect and TLS rely on platform timeouts; late completion is rejected.
    """

    def __init__(
        self,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        deadline_seconds: float = DEFAULT_DEADLINE_SECONDS,
        max_bytes: int = MAX_PAYLOAD_BYTES,
        monotonic: MonotonicFn = time.monotonic,
    ) -> None:
        if not all(type(x) in (int,float) and math.isfinite(x) and x > 0 for x in (timeout,deadline_seconds)) or timeout > DEFAULT_TIMEOUT_SECONDS or deadline_seconds > DEFAULT_DEADLINE_SECONDS or type(max_bytes) is not int or not 0 < max_bytes <= MAX_PAYLOAD_BYTES:
            raise SecurityRejectionError("INVALID_TRANSPORT_LIMIT", "Transport bounds invalid.")
        self._timeout = min(timeout, deadline_seconds)
        self._deadline_seconds = deadline_seconds
        self._max_bytes = max_bytes
        self._monotonic = monotonic

    def fetch(
        self,
        url: str,
        on_chunk_check: Optional[Callable[[], None]] = None,
    ) -> Tuple[int, str]:
        parsed = urlsplit(url)
        host = parsed.hostname
        if not host:
            raise SecurityRejectionError("DISALLOWED_SOURCE_SCHEME", "Missing hostname.")
        path = parsed.path or "/"
        if parsed.query:
            path = f"{path}?{parsed.query}"

        start_mono = self._monotonic()

        expired = threading.Event()

        def guard():
            if expired.is_set():
                raise SecurityRejectionError("DEADLINE_EXCEEDED", "Response deadline exceeded.")
            remaining = self._deadline_seconds - (self._monotonic() - start_mono)
            if remaining <= 0:
                raise SecurityRejectionError("DEADLINE_EXCEEDED", "Monotonic deadline exceeded.")
            if on_chunk_check is not None:
                on_chunk_check()
            remaining = self._deadline_seconds - (self._monotonic() - start_mono)
            if remaining <= 0:
                raise SecurityRejectionError("DEADLINE_EXCEEDED", "Monotonic deadline exceeded.")
            return remaining

        def bound_socket(sock):
            remaining = guard()
            if sock is not None:
                sock.settimeout(min(self._timeout, remaining))

        ctx = ssl.create_default_context()
        conn = _connect_public_https(host, self._timeout, ctx, guard)
        deadline_timer = None
        try:
            guard()
            conn.request("GET", path, headers={"Accept-Encoding": "identity", "Connection": "close"})
            response_socket = getattr(conn, "sock", None)
            bound_socket(response_socket)
            # Socket timeouts bound individual reads, not the whole header parse.
            # Cancel only this connection's socket at the absolute response deadline.
            if response_socket is not None:
                def expire_response():
                    expired.set()
                    try:
                        response_socket.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
                deadline_timer = threading.Timer(guard(), expire_response)
                deadline_timer.daemon = True
                deadline_timer.start()
            resp = conn.getresponse()
            guard()
            if 300 <= resp.status < 400:
                raise SecurityRejectionError(
                    "REDIRECT_NOT_FOLLOWED",
                    f"Rejected HTTP redirect {resp.status} without following.",
                )
            length_headers = resp.headers.get_all("Content-Length", [])
            transfer_headers = resp.headers.get_all("Transfer-Encoding", [])
            declared_length = None
            if length_headers:
                if (len(length_headers) != 1 or transfer_headers
                    or not re.fullmatch(r"[0-9]+", length_headers[0].strip())):
                    raise SecurityRejectionError("INVALID_CONTENT_LENGTH", "Ambiguous or invalid Content-Length.")
                length_text = length_headers[0].strip().lstrip("0") or "0"
                if len(length_text) > len(str(self._max_bytes)) or int(length_text) > self._max_bytes:
                    raise SecurityRejectionError("PAYLOAD_TOO_LARGE", "Declared response exceeds byte limit.")
                declared_length = int(length_text)
            if transfer_headers and (len(transfer_headers) != 1 or transfer_headers[0].strip().lower() != "chunked"):
                raise SecurityRejectionError("INVALID_TRANSFER_ENCODING", "Unsupported response framing.")
            chunks = []
            total = 0
            while True:
                response_sock = getattr(conn, "sock", None)
                if response_sock is None:
                    response_sock = getattr(getattr(getattr(resp, "fp", None), "raw", None), "_sock", None)
                bound_socket(response_sock)
                chunk = resp.read1(min(16384, self._max_bytes - total + 1))
                guard()  # includes final EOF; a late completion is never evidence.
                if not chunk:
                    if declared_length is not None and total != declared_length:
                        raise SecurityRejectionError("INCOMPLETE_RESPONSE", "EOF before declared Content-Length.")
                    break
                total += len(chunk)
                if total > self._max_bytes:
                    raise SecurityRejectionError(
                        "PAYLOAD_TOO_LARGE",
                        f"Streamed response exceeded {self._max_bytes} bytes.",
                    )
                chunks.append(chunk)
            body = b"".join(chunks).decode("utf-8", errors="replace")
            guard()
            return resp.status, body
        except (OSError, http.client.HTTPException) as exc:
            if expired.is_set() or self._monotonic() - start_mono >= self._deadline_seconds:
                raise SecurityRejectionError("DEADLINE_EXCEEDED", "Response deadline exceeded.") from exc
            if isinstance(exc, http.client.IncompleteRead):
                raise SecurityRejectionError("INCOMPLETE_RESPONSE", "Incomplete HTTP response.") from exc
            raise
        finally:
            if deadline_timer is not None:
                deadline_timer.cancel()
                deadline_timer.join()
            conn.close()


class MissionCacheB:
    """Per-mission isolated Cache B with aggregate limits and full S3 provenance."""

    def __init__(
        self,
        manifest: MissionManifest,
        manifest_verifier: ManifestVerifier,
        clock: ClockFn = _utc_now,
        max_entries: int = MAX_CACHE_ENTRIES,
        max_total_bytes: int = MAX_CACHE_TOTAL_BYTES,
    ) -> None:
        self._clock = clock
        now = self._clock()
        _verify_manifest(manifest, manifest_verifier, now)
        self._manifest = manifest
        self._verifier = manifest_verifier
        if type(max_entries) is not int or not 0 < max_entries <= MAX_CACHE_ENTRIES or type(max_total_bytes) is not int or not 0 < max_total_bytes <= MAX_CACHE_TOTAL_BYTES:
            raise SecurityRejectionError("INVALID_CACHE_LIMIT", "Cache bounds invalid.")
        self._max_entries = max_entries
        self._max_total_bytes = max_total_bytes
        self._store: Dict[str, EvidenceRecord] = {}

    def _total_bytes(self) -> int:
        return sum(len(r.content.encode("utf-8")) for r in self._store.values())

    def _put(self, record: EvidenceRecord) -> None:
        current = self._clock()
        _verify_manifest(self._manifest, self._verifier, current)
        self._assert_full_s3_provenance(record, current)
        new_size = len(record.content.encode("utf-8"))
        existing_size = len(self._store[record.url].content.encode("utf-8")) if record.url in self._store else 0
        if record.url not in self._store and len(self._store) >= self._max_entries:
            raise SecurityRejectionError("CACHE_LIMIT_EXCEEDED", "Cache B max_entries exceeded.")
        if self._total_bytes() - existing_size + new_size > self._max_total_bytes:
            raise SecurityRejectionError("CACHE_LIMIT_EXCEEDED", "Cache B max_total_bytes exceeded.")
        self._store[record.url] = record

    def get(self, url: str) -> EvidenceRecord | None:
        current = self._clock()
        _verify_manifest(self._manifest, self._verifier, current)
        _enforce_url_exclusion_before_io(url, self._manifest.excluded_patterns)
        record = self._store.get(url)
        if record is None:
            return None
        try:
            self._assert_full_s3_provenance(record, current)
        except SecurityRejectionError as exc:
            if exc.code == "EVIDENCE_EXPIRED":
                del self._store[url]
            raise
        _verify_manifest(self._manifest, self._verifier, self._clock())
        self._assert_full_s3_provenance(record, self._clock())
        return record

    def _assert_full_s3_provenance(self, record: EvidenceRecord, current: datetime) -> None:
        m = self._manifest
        if record.source_tier != "S3":
            raise SecurityRejectionError(
                "INVALID_SOURCE_TIER",
                f"Cache B only accepts S3 records; got '{record.source_tier}'.",
            )
        if (
            record.mission_id != m.mission_id
            or record.run_id != m.run_id
            or record.rev != m.rev
            or record.scope != m.scope
            or record.stage != m.stage
        ):
            raise SecurityRejectionError(
                "FOREIGN_CACHE_REJECTED",
                (
                    f"Foreign cache entry rejected: expected "
                    f"({m.mission_id}, {m.run_id}, {m.rev}, {m.scope}, {m.stage}), "
                    f"got ({record.mission_id}, {record.run_id}, {record.rev}, {record.scope}, {record.stage})."
                ),
            )
        _validate_canonical_https_url(record.url, m.allowed_domains)
        _enforce_url_exclusion_before_io(record.url, m.excluded_patterns)
        _enforce_content_exclusion_before_exposure(record.content, m.excluded_patterns)
        if record.fetched_at < m.issued_at:
            raise SecurityRejectionError(
                "PRE_ISSUE_FETCHED_AT",
                f"Evidence fetched_at {record.fetched_at.isoformat()} predates manifest issued_at.",
            )
        if record.fetched_at > current:
            raise SecurityRejectionError(
                "FUTURE_FETCHED_AT",
                f"Evidence fetched_at {record.fetched_at.isoformat()} is in the future.",
            )
        max_allowed_expiry = min(m.expires_at, record.fetched_at + MAX_TTL)
        if record.expiry > max_allowed_expiry:
            raise SecurityRejectionError(
                "EXPIRY_EXCEEDS_MANIFEST",
                f"Evidence expiry {record.expiry.isoformat()} exceeds bounded manifest/TTL limit.",
            )
        if record.expiry <= current:
            raise SecurityRejectionError(
                "EVIDENCE_EXPIRED",
                f"Evidence for {record.url} expired at {record.expiry.isoformat()}.",
            )
        if not isinstance(record.content,str) or not record.content.strip() or len(record.content.encode("utf-8"))>MAX_PAYLOAD_BYTES:
            raise SecurityRejectionError("INVALID_RECEIPT_CONTENT", "Receipt payload invalid.")
        if record.content_sha256 != _sha256_text(record.content):
            raise SecurityRejectionError(
                "RECEIPT_HASH_MISMATCH",
                f"Cached receipt SHA-256 mismatch for {record.url}.",
            )


class S3WebRetriever:
    """S3 official-source web retriever backed by per-mission Cache B.

    Production mode uses concrete HttpsTransport only; arbitrary fetcher callbacks are disallowed.
    """

    def __init__(
        self,
        manifest: MissionManifest,
        manifest_verifier: ManifestVerifier,
        transport: Optional[HttpsTransport] = None,
        cache: MissionCacheB | None = None,
        default_ttl: timedelta = timedelta(hours=1),
        clock: ClockFn = _utc_now,
    ) -> None:
        if default_ttl <= timedelta(0) or default_ttl > MAX_TTL:
            raise SecurityRejectionError("INVALID_TTL", "default_ttl must be in (0, 24h].")
        self._clock = clock
        now = self._clock()
        _verify_manifest(manifest, manifest_verifier, now)
        self._manifest = manifest
        self._verifier = manifest_verifier
        if transport is not None and not isinstance(transport, HttpsTransport):
            raise SecurityRejectionError(
                "ARBITRARY_FETCHER_FORBIDDEN",
                "Production mode requires HttpsTransport; arbitrary callbacks are forbidden.",
            )
        self._transport = transport if transport is not None else HttpsTransport()
        if cache is not None:
            if cache._manifest != manifest or cache._verifier is not manifest_verifier:
                raise SecurityRejectionError(
                    "FOREIGN_CACHE_REJECTED",
                    "Injected cache is not bound to the exact manifest and verifier.",
                )
            self._cache = cache
        else:
            self._cache = MissionCacheB(manifest, manifest_verifier, clock=clock)
        self._default_ttl = default_ttl

    def retrieve(self, url: str) -> EvidenceRecord:
        pre_now = self._clock()
        _verify_manifest(self._manifest, self._verifier, pre_now)
        _validate_canonical_https_url(url, self._manifest.allowed_domains)
        _enforce_url_exclusion_before_io(url, self._manifest.excluded_patterns)

        cached = self._cache.get(url)
        if cached is not None:
            _verify_manifest(self._manifest, self._verifier, self._clock())
            self._cache._assert_full_s3_provenance(cached, self._clock())
            return cached

        def on_chunk_check() -> None:
            _verify_manifest(self._manifest, self._verifier, self._clock())

        status_code, body = self._transport.fetch(url, on_chunk_check=on_chunk_check)

        post_now = self._clock()
        _verify_manifest(self._manifest, self._verifier, post_now)
        _validate_transport_bounds(status_code, body)
        _enforce_content_exclusion_before_exposure(body, self._manifest.excluded_patterns)

        expiry = min(post_now + self._default_ttl, self._manifest.expires_at)
        if expiry <= post_now:
            raise SecurityRejectionError(
                "EVIDENCE_EXPIRED",
                "Computed evidence expiry is already in the past.",
            )
        record = EvidenceRecord(
            url=url,
            fetched_at=post_now,
            content_sha256=_sha256_text(body),
            run_id=self._manifest.run_id,
            rev=self._manifest.rev,
            scope=self._manifest.scope,
            stage=self._manifest.stage,
            expiry=expiry,
            mission_id=self._manifest.mission_id,
            source_tier="S3",
            content=body,
        )
        self._cache._put(record)
        _verify_manifest(self._manifest, self._verifier, self._clock())
        return record

# Only the existing supervisor may register this callback. The opaque S2 receipt
# is checked by its actual issuer, not reconstructed here. A Trace alone is
# evidence of checked declarations, not an authenticated receipt.
SourceAuthority = Callable[[str, str, object, MissionManifest, datetime], bool]


@dataclass(frozen=True)
class S3Handoff:
    status: str
    reason: str
    packet: dict | None = None
    records: Tuple[EvidenceRecord, ...] = ()


def prepare_s3_handoff(
    trace: Trace,
    manifest: MissionManifest,
    s2_receipt: object,
    urls: Tuple[str, ...],
    *,
    source_authority: SourceAuthority | None = None,
    _clock: ClockFn = _utc_now,
) -> S3Handoff:
    """Build reviewable S4 input, not a plan/phase transition or production pass.

    No supervisor registration exists in this component. Absence/rejection of
    that authority, source receipt or valid S3 trace yields HOLD before I/O.
    The existing kernel must persist and verify the sealed packet and accept
    any S3/S4 transition itself. Records remain local, temporary untrusted data.
    """
    hold = lambda reason: S3Handoff("HOLD", reason)
    if not callable(source_authority):
        return hold("source_authority_unregistered")
    if type(trace) is not Trace or type(manifest) is not MissionManifest:
        return hold("invalid_canonical_contract")
    if trace.step != "S3" or not trace.cache_a or manifest.stage != "S3" or s2_receipt is None:
        return hold("s2_or_s3_not_verified")
    if not isinstance(urls, tuple) or not 0 < len(urls) <= MAX_CACHE_ENTRIES or not all(isinstance(u,str) and u for u in urls) or len(set(urls)) != len(urls):
        return hold("invalid_public_source_list")
    ticket, cache_a = trace.ticket, trace.cache_a

    def verified(candidate: MissionManifest, now: datetime) -> bool:
        if candidate != manifest or trace.ticket != ticket or trace.step != "S3" or trace.cache_a != cache_a:
            return False
        try:
            return source_authority(ticket, cache_a, s2_receipt, candidate, now) is True
        except Exception:
            return False

    try:
        retriever = S3WebRetriever(manifest, verified, clock=_clock)
        # Validate all candidate requests before the first network effect.
        for url in urls:
            _validate_canonical_https_url(url, manifest.allowed_domains)
            _enforce_url_exclusion_before_io(url, manifest.excluded_patterns)
        records = tuple(retriever.retrieve(url) for url in urls)
        now = _clock()
        _verify_manifest(manifest, verified, now)
        for record in records:
            retriever._cache._assert_full_s3_provenance(record, now)
        refs = [{ "url": r.url, "content_sha256": r.content_sha256,
                  "fetched_at": r.fetched_at.isoformat(), "expiry": r.expiry.isoformat(),
                  "source_tier": r.source_tier} for r in records]
        sealed = {"mission_id":manifest.mission_id,"run_id":manifest.run_id,
                  "rev":manifest.rev,"scope":manifest.scope,"stage":"S3",
                  "cache_a":cache_a,"references":refs}
        cache_b = _sha256_text(json.dumps(sealed,sort_keys=True,separators=(",",":")))
        if cache_b == cache_a:
            return hold("cache_separation_required")
        packet = dict(sealed,ticket=ticket,cache_b_sha256=cache_b,
                      next_stage="S4",trace_advanced=False,
                      requires_kernel_verification=True)
        packet["packet_sha256"] = _sha256_text(json.dumps(packet,sort_keys=True,separators=(",",":")))
        return S3Handoff("S3_PACKET_READY_FOR_REVIEW","not_a_phase_approval",packet,records)
    except SecurityRejectionError as exc:
        return hold(exc.code)
    except Exception:
        return hold("retrieval_or_authority_unverified")
