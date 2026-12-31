"""Adversarial & positive regression tests for BRUJULA P0 #19 S3 + Cache B (no network)."""

from __future__ import annotations

import hashlib
import io
import socket
import threading
import time
from email.message import Message
import unittest
from unittest.mock import patch
import hh01_s3 as s3
from datetime import datetime, timedelta, timezone

import hh01_s3 as contracts
from hh01_s3 import EvidenceRecord, MissionManifest, SecurityRejectionError
from hh01_s3 import HttpsTransport, MissionCacheB, S3WebRetriever

BASE_NOW = datetime(2026, 12, 28, 10, 0, 0, tzinfo=timezone.utc)


def make_manifest(**overrides) -> MissionManifest:
    defaults = dict(
        mission_id="mission-A",
        run_id="run-001",
        rev="rev-a",
        scope="public-official",
        stage="verify",
        issued_at=BASE_NOW - timedelta(minutes=5),
        expires_at=BASE_NOW + timedelta(hours=2),
        allowed_domains=frozenset({"docs.python.org", "www.rfc-editor.org"}),
        excluded_patterns=("SECRET_TOKEN", "/internal-draft/"),
    )
    defaults.update(overrides)
    return MissionManifest(**defaults)


def allow_all(_manifest: MissionManifest, _now: datetime) -> bool:
    return True


class FakeHttpsTransport(HttpsTransport):
    """Test-only subclass of HttpsTransport simulating responses, 302s, and slow trickle without network."""

    def __init__(self, handler, **kwargs) -> None:
        super().__init__(**kwargs)
        self._handler = handler
        self.calls: list[str] = []

    def fetch(self, url: str, on_chunk_check=None):
        self.calls.append(url)
        return self._handler(url, on_chunk_check, self._monotonic, self._deadline_seconds)


class TestS3CounterexamplesAndRegressions(unittest.TestCase):
    def test_positive_regression_and_cache_hit(self) -> None:
        transport = FakeHttpsTransport(lambda _u, chk, _m, _d: (chk() if chk else None, (200, "Official Python 3.12 docs"))[1])
        retriever = S3WebRetriever(make_manifest(), allow_all, transport=transport, clock=lambda: BASE_NOW)
        r1 = retriever.retrieve("https://docs.python.org/3.12/index.html")
        r2 = retriever.retrieve("https://docs.python.org/3.12/index.html")
        self.assertEqual(len(transport.calls), 1)
        self.assertEqual(r1.content_sha256, r2.content_sha256)
        self.assertEqual(r1.source_tier, "S3")

    def test_A_retriever_with_foreign_cache_B_rejected(self) -> None:
        clock = lambda: BASE_NOW
        cache_b = MissionCacheB(make_manifest(mission_id="mission-B"), allow_all, clock=clock)
        with self.assertRaises(SecurityRejectionError) as ctx:
            S3WebRetriever(make_manifest(mission_id="mission-A"), allow_all, cache=cache_b, clock=clock)
        self.assertEqual(ctx.exception.code, "FOREIGN_CACHE_REJECTED")

    def test_B_excluded_url_rejected_before_io(self) -> None:
        transport = FakeHttpsTransport(lambda _u, _c, _m, _d: (200, "nope"))
        retriever = S3WebRetriever(make_manifest(), allow_all, transport=transport, clock=lambda: BASE_NOW)
        with self.assertRaises(SecurityRejectionError) as ctx:
            retriever.retrieve("https://docs.python.org/internal-draft/secret.html")
        self.assertEqual(ctx.exception.code, "EXCLUDED_BEFORE_IO")
        self.assertEqual(len(transport.calls), 0)

    def test_C_port_4443_and_userinfo_rejected(self) -> None:
        retriever = S3WebRetriever(make_manifest(), allow_all, clock=lambda: BASE_NOW)
        with self.assertRaises(SecurityRejectionError) as ctx_port:
            retriever.retrieve("https://docs.python.org:4443/3.12/index.html")
        self.assertEqual(ctx_port.exception.code, "DISALLOWED_PORT")

        with self.assertRaises(SecurityRejectionError) as ctx_user:
            retriever.retrieve("https://user:pass@docs.python.org/3.12/index.html")
        self.assertEqual(ctx_user.exception.code, "USERINFO_FORBIDDEN")

    def test_D_s2_stub_removed(self) -> None:
        self.assertFalse(hasattr(contracts, "S2AuthorityScope"))

    def test_E_cache_rejects_old_receipt_s2_http_future_and_excess_expiry(self) -> None:
        manifest = make_manifest()
        cache = MissionCacheB(manifest, allow_all, clock=lambda: BASE_NOW)
        self.assertFalse(hasattr(cache, "put"))

        body = "forged"
        sha = hashlib.sha256(body.encode("utf-8")).hexdigest()
        base_rec = dict(
            url="https://docs.python.org/3.12/index.html",
            fetched_at=BASE_NOW,
            content_sha256=sha,
            run_id=manifest.run_id,
            rev=manifest.rev,
            scope=manifest.scope,
            stage=manifest.stage,
            expiry=BASE_NOW + timedelta(minutes=10),
            mission_id=manifest.mission_id,
            source_tier="S3",
            content=body,
        )

        with self.assertRaises(SecurityRejectionError) as ctx_old:
            cache._put(EvidenceRecord(**{**base_rec, "fetched_at": manifest.issued_at - timedelta(seconds=1)}))
        self.assertEqual(ctx_old.exception.code, "PRE_ISSUE_FETCHED_AT")

        with self.assertRaises(SecurityRejectionError) as ctx_s2:
            cache._put(EvidenceRecord(**{**base_rec, "source_tier": "S2"}))
        self.assertEqual(ctx_s2.exception.code, "INVALID_SOURCE_TIER")

        with self.assertRaises(SecurityRejectionError) as ctx_http:
            cache._put(EvidenceRecord(**{**base_rec, "url": "http://evil.com/x"}))
        self.assertEqual(ctx_http.exception.code, "DISALLOWED_SOURCE_SCHEME")

        with self.assertRaises(SecurityRejectionError) as ctx_exp:
            cache._put(EvidenceRecord(**{**base_rec, "expiry": manifest.expires_at + timedelta(minutes=1)}))
        self.assertEqual(ctx_exp.exception.code, "EXPIRY_EXCEEDS_MANIFEST")

    def test_F_truthy_verifier_arbitrary_fetcher_redirect_and_slow_stream_deadline(self) -> None:
        # Truthy string verifier rejected
        with self.assertRaises(SecurityRejectionError) as ctx_truthy:
            S3WebRetriever(make_manifest(), lambda _m, _n: "false", clock=lambda: BASE_NOW)  # type: ignore[arg-type]
        self.assertEqual(ctx_truthy.exception.code, "AUTHORIZATION_REJECTED")

        # Arbitrary fetcher callback rejected in prod
        with self.assertRaises(SecurityRejectionError) as ctx_arb:
            S3WebRetriever(make_manifest(), allow_all, transport=lambda _u: (200, "ok"), clock=lambda: BASE_NOW)  # type: ignore[arg-type]
        self.assertEqual(ctx_arb.exception.code, "ARBITRARY_FETCHER_FORBIDDEN")

        # 302 redirect rejected
        t_302 = FakeHttpsTransport(lambda _u, _c, _m, _d: (302, "redirect"))
        r_302 = S3WebRetriever(make_manifest(), allow_all, transport=t_302, clock=lambda: BASE_NOW)
        with self.assertRaises(SecurityRejectionError) as ctx_302:
            r_302.retrieve("https://docs.python.org/3.12/old")
        self.assertEqual(ctx_302.exception.code, "REDIRECT_NOT_FOLLOWED")

        # Slow trickle exceeds monotonic deadline during stream
        mono = {"t": 100.0}

        def slow_handler(_u, _chk, mono_fn, deadline):
            start = mono_fn()
            mono["t"] = start + deadline + 0.5
            if mono_fn() - start > deadline:
                raise SecurityRejectionError("DEADLINE_EXCEEDED", "Monotonic deadline exceeded.")
            return 200, "too late"

        t_slow = FakeHttpsTransport(slow_handler, deadline_seconds=5.0, monotonic=lambda: mono["t"])
        r_slow = S3WebRetriever(make_manifest(), allow_all, transport=t_slow, clock=lambda: BASE_NOW)
        with self.assertRaises(SecurityRejectionError) as ctx_dl:
            r_slow.retrieve("https://docs.python.org/3.12/slow")
        self.assertEqual(ctx_dl.exception.code, "DEADLINE_EXCEEDED")

    def test_concrete_transport_deadline_after_eof_and_redirect(self):
        mono={"t":0.0}
        calls=[]
        class Response:
            status=200
            headers=Message()
            def __init__(self):self.calls=0
            def read1(self,n):
                self.calls+=1
                if self.calls==1:return b"ok"
                mono["t"]=16
                return b""
        class Connection:
            def __init__(self,*a,**kw):pass
            def request(self,*a,**kw):calls.append(a)
            def getresponse(self):return Response()
            def close(self):pass
        with patch.object(s3,"_connect_public_https",Connection):
            with self.assertRaises(SecurityRejectionError) as e:
                HttpsTransport(deadline_seconds=15,monotonic=lambda:mono["t"]).fetch("https://docs.python.org/x")
            self.assertEqual(e.exception.code,"DEADLINE_EXCEEDED")
        class Redirect:
            status=302
            def read1(self,n):raise AssertionError("redirect must not be read")
        class RedirectConnection(Connection):
            def getresponse(self):return Redirect()
        with patch.object(s3,"_connect_public_https",RedirectConnection):
            before=len(calls)
            with self.assertRaises(SecurityRejectionError) as e:
                HttpsTransport().fetch("https://docs.python.org/x")
            self.assertEqual(e.exception.code,"REDIRECT_NOT_FOLLOWED")
            self.assertEqual(len(calls)-before,1)

    def test_encoded_exclusions_before_io_and_exact_request_target(self):
        calls=[]
        class Response:
            status=200
            headers=Message()
            def __init__(self):self.calls=0
            def read1(self,n):
                self.calls+=1
                return b"ok" if self.calls==1 else b""
        class Connection:
            def __init__(self,*a,**kw):pass
            def request(self,*a,**kw):calls.append(a)
            def getresponse(self):return Response()
            def close(self):pass
        with patch.object(s3,"_connect_public_https",Connection):
            r=S3WebRetriever(make_manifest(),allow_all,clock=lambda:BASE_NOW)
            for u in ("https://docs.python.org/internal%2Ddraft/secret","https://docs.python.org/internal%252Ddraft/secret"):
                with self.assertRaises(SecurityRejectionError) as e:r.retrieve(u)
                self.assertEqual(e.exception.code,"EXCLUDED_BEFORE_IO")
            self.assertEqual(calls,[])
            record=r.retrieve("https://docs.python.org/official;other")
            self.assertEqual(calls[-1],("GET","/official;other"))
            self.assertEqual(record.url,"https://docs.python.org/official;other")

    def test_limits_cannot_be_enlarged(self):
        with self.assertRaises(SecurityRejectionError):
            HttpsTransport(max_bytes=s3.MAX_PAYLOAD_BYTES+1)
        with self.assertRaises(SecurityRejectionError):
            MissionCacheB(make_manifest(),allow_all,clock=lambda:BASE_NOW,max_entries=s3.MAX_CACHE_ENTRIES+1)



class TestExistingHH01Bridge(unittest.TestCase):
    # Synthetic declarations only; this fixture is NOT vector/issuer evidence.
    def trace_fixture(self):
        from harness_contract import Trace
        t=Trace("HH01-S2S3")
        common=dict(ticket=t.ticket,aligned=True,watcher_read_only=True,watcher="fixture-watcher")
        for e in (
            dict(step="S0",agent="fixture-receiver",channel="cli",authenticated=True,persisted=True,deduplicated=True,repo="public-fixture",branch="fixture",base="fixture-base",diff_ref="none",docs_ref="fixture-doc"),
            dict(step="S1",agent="fixture-coordinator",observed="fixture",desired="fixture",scope="public-official",criteria="fixture"),
            dict(step="S2a",agent="fixture-scout",metaprompt="fixture-only"),
            dict(step="S2b",agent="fixture-second",vector_verified=True,cache="synthetic-cache-a"),
        ):t.accept(dict(common,**e))
        return t

    def test_unregistered_or_rejected_issuer_holds_without_io(self):
        t=self.trace_fixture(); m=make_manifest(stage="S3")
        with patch.object(s3,"_connect_public_https",side_effect=AssertionError("no I/O")):
            self.assertEqual(s3.prepare_s3_handoff(t,m,object(),("https://docs.python.org/x",),_clock=lambda:BASE_NOW).status,"HOLD")
            self.assertEqual(s3.prepare_s3_handoff(t,m,object(),("https://docs.python.org/x",),source_authority=lambda *_:False,_clock=lambda:BASE_NOW).status,"HOLD")
        self.assertEqual(t.step,"S3")

    def test_public_fixture_receipt_to_s4_input_without_advancing_trace(self):
        t=self.trace_fixture();m=make_manifest(stage="S3")
        opaque=object(); seen=[]; requests=[]
        def authority(ticket,cache_a,receipt,manifest,now):
            seen.append((ticket,cache_a,receipt,manifest,now))
            return ticket==t.ticket and cache_a==t.cache_a and receipt is opaque and manifest==m
        class Response:
            status=200
            headers=Message()
            def __init__(self):self.calls=0
            def read1(self,n):
                self.calls+=1
                return b"Public synthetic official-source fixture" if self.calls==1 else b""
        class Connection:
            def __init__(self,*a,**kw):pass
            def request(self,*a,**kw):requests.append(a)
            def getresponse(self):return Response()
            def close(self):pass
        with patch.object(s3,"_connect_public_https",Connection):
            result=s3.prepare_s3_handoff(t,m,opaque,("https://docs.python.org/x",),source_authority=authority,_clock=lambda:BASE_NOW)
        self.assertEqual(result.status,"S3_PACKET_READY_FOR_REVIEW")
        self.assertEqual(result.packet["next_stage"],"S4")
        self.assertFalse(result.packet["trace_advanced"])
        self.assertTrue(result.packet["requires_kernel_verification"])
        self.assertEqual(result.packet["cache_a"],t.cache_a)
        self.assertNotEqual(result.packet["cache_a"],result.packet["cache_b_sha256"])
        self.assertEqual(len(result.records),1)
        self.assertEqual(result.packet["references"][0]["content_sha256"],result.records[0].content_sha256)
        self.assertGreater(len(seen),3)
        self.assertEqual(requests,[("GET","/x")])
        self.assertEqual(t.step,"S3")

    def test_invalid_second_url_blocks_all_io(self):
        t=self.trace_fixture();m=make_manifest(stage="S3")
        with patch.object(s3,"_connect_public_https",side_effect=AssertionError("must not attempt first URL")) as conn:
            result=s3.prepare_s3_handoff(t,m,object(),("https://docs.python.org/x","https://docs.python.org/internal%2Ddraft/secret"),source_authority=lambda *_:True,_clock=lambda:BASE_NOW)
            self.assertEqual(result.status,"HOLD")
            self.assertEqual(result.reason,"EXCLUDED_BEFORE_IO")
            conn.assert_not_called()
        self.assertEqual(t.step,"S3")


class TestConcreteResponseFraming(unittest.TestCase):
    class MemorySocket:
        def __init__(self, payload): self.payload = payload
        def makefile(self, *args, **kwargs): return io.BytesIO(self.payload)

    def request_with(self, raw, *, max_bytes=1024):
        # Real HTTPResponse parser; only the connection is injected.
        class Connection:
            def __init__(self, *a, **kw): pass
            def request(self, *a, **kw): pass
            def getresponse(self):
                resp = s3.http.client.HTTPResponse(TestConcreteResponseFraming.MemorySocket(raw))
                resp.begin()
                return resp
            def close(self): pass
        with patch.object(s3,"_connect_public_https",Connection):
            return HttpsTransport(max_bytes=max_bytes).fetch("https://docs.python.org/x")

    def test_declared_length_exact_and_truncated(self):
        prefix = b"HTTP/1.1 200 OK\r\nConnection: close\r\nContent-Length: "
        self.assertEqual(self.request_with(prefix+b"2\r\n\r\nok"),(200,"ok"))
        with self.assertRaises(SecurityRejectionError) as e:
            self.request_with(prefix+b"500\r\n\r\nshort")
        self.assertEqual(e.exception.code,"INCOMPLETE_RESPONSE")

    def test_invalid_duplicate_conflicting_and_oversized_lengths(self):
        prefix = b"HTTP/1.1 200 OK\r\nConnection: close\r\n"
        for headers, code in (
            (b"Content-Length: -1", "INVALID_CONTENT_LENGTH"),
            (b"Content-Length: 1, 1", "INVALID_CONTENT_LENGTH"),
            (b"Content-Length: 1\r\nContent-Length: 1", "INVALID_CONTENT_LENGTH"),
            (b"Content-Length: 1\r\nTransfer-Encoding: chunked", "INVALID_CONTENT_LENGTH"),
            (b"Content-Length: 99999999999999999", "PAYLOAD_TOO_LARGE"),
        ):
            with self.subTest(headers=headers), self.assertRaises(SecurityRejectionError) as e:
                self.request_with(prefix+headers+b"\r\n\r\nx")
            self.assertEqual(e.exception.code,code)

    def test_slow_headers_absolute_deadline(self):
        # Connected AF_UNIX socketpair; no external network. The real HTTP
        # parser sees a byte every 25ms, below per-read timeout, for >1s.
        client, server = socket.socketpair()
        interrupted = threading.Event()
        def trickle():
            try:
                for byte in b"HTTP/1.1 200 OK\r\nX-Padding: "+b"x"*100+b"\r\nContent-Length: 2\r\n\r\nok":
                    if interrupted.wait(.025): return
                    server.sendall(bytes([byte]))
            except OSError:
                pass
            finally:
                server.close()
        class Connection:
            def __init__(self, *a, **kw): self.sock=client
            def request(self,*a,**kw): pass
            def getresponse(self):
                resp=s3.http.client.HTTPResponse(self.sock)
                try: resp.begin()
                except BaseException: resp.close(); raise
                return resp
            def close(self): self.sock.close()
        sender=threading.Thread(target=trickle,daemon=True)
        sender.start()
        start=time.monotonic()
        try:
            with patch.object(s3,"_connect_public_https",Connection):
                with self.assertRaises(SecurityRejectionError) as e:
                    HttpsTransport(timeout=.1,deadline_seconds=.15).fetch("https://docs.python.org/x")
            self.assertEqual(e.exception.code,"DEADLINE_EXCEEDED")
            self.assertLess(time.monotonic()-start,.8)
        finally:
            interrupted.set()
            client.close()
            sender.join(1)
        self.assertFalse(sender.is_alive())


class TestPublicDNSPinning(unittest.TestCase):
    @staticmethod
    def answer(ip, family=socket.AF_INET):
        endpoint = (ip,443) if family==socket.AF_INET else (ip,443,0,0)
        return (family,socket.SOCK_STREAM,socket.IPPROTO_TCP,"",endpoint)

    def test_unregistered_source_before_dns(self):
        for host in ("localhost","127.0.0.1","intranet.local","unregistered.example","docs.python.org."):
            with self.subTest(host=host), patch.object(s3.socket,"getaddrinfo") as dns:
                with self.assertRaises(SecurityRejectionError):
                    s3._connect_public_https(host,1,s3.ssl.create_default_context(),lambda:1)
                dns.assert_not_called()

    def test_private_or_mixed_dns_no_socket(self):
        for bad,family in (("127.0.0.1",socket.AF_INET),("10.0.0.1",socket.AF_INET),("169.254.169.254",socket.AF_INET),("100.64.0.1",socket.AF_INET),("224.0.0.1",socket.AF_INET),("::1",socket.AF_INET6),("fe80::1",socket.AF_INET6),("::ffff:8.8.8.8",socket.AF_INET6)):
            with self.subTest(bad=bad),patch.object(s3.socket,"getaddrinfo",return_value=[self.answer("8.8.8.8"),self.answer(bad,family)]),patch.object(s3.socket,"socket") as raw:
                with self.assertRaises(SecurityRejectionError) as error:
                    s3._connect_public_https("docs.python.org",1,s3.ssl.create_default_context(),lambda:1)
                self.assertEqual(error.exception.code,"NONPUBLIC_DNS");raw.assert_not_called()

    def test_numeric_peer_pin_and_tls_original_host(self):
        # Actual stdlib HTTPSConnection.connect, only DNS/socket/TLS mocked;
        # any second DNS call is an adversarial rebinding signal.
        from unittest.mock import MagicMock
        ctx=s3.ssl.create_default_context();raw=MagicMock();raw.getpeername.return_value=("8.8.8.8",443)
        with patch.object(s3.socket,"getaddrinfo",side_effect=[[self.answer("8.8.8.8")],[self.answer("127.0.0.1")]]) as dns,patch.object(s3.socket,"socket",return_value=raw),patch.object(ctx,"wrap_socket",return_value=raw) as tls:
            conn=s3._connect_public_https("docs.python.org",1,ctx,lambda:1)
            self.assertEqual(dns.call_count,1);raw.connect.assert_called_once_with(("8.8.8.8",443))
            tls.assert_called_once_with(raw,server_hostname="docs.python.org")
            self.assertIs(conn.sock,raw);conn.close()
        ctx=s3.ssl.create_default_context();raw=MagicMock();raw.getpeername.return_value=("127.0.0.1",443)
        with patch.object(s3.socket,"getaddrinfo",return_value=[self.answer("8.8.8.8")]),patch.object(s3.socket,"socket",return_value=raw),patch.object(ctx,"wrap_socket") as tls:
            with self.assertRaises(SecurityRejectionError):s3._connect_public_https("docs.python.org",1,ctx,lambda:1)
            tls.assert_not_called();raw.close.assert_called()

    def test_guard_revoked_after_dns_before_connect(self):
        def guard():
            if dns.call_count:raise SecurityRejectionError("AUTHORIZATION_REJECTED","fixture revoked")
            return 1
        with patch.object(s3.socket,"getaddrinfo",return_value=[self.answer("8.8.8.8")]) as dns,patch.object(s3.socket,"socket") as raw:
            with self.assertRaises(SecurityRejectionError):s3._connect_public_https("docs.python.org",1,s3.ssl.create_default_context(),guard)
            raw.assert_not_called()


if __name__ == "__main__":
    unittest.main()
