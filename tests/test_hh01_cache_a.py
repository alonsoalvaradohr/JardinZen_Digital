import hashlib
import unittest
from copy import deepcopy
from hh01_cache_a import CacheABounds, CacheAScope, CacheARejected, digest, prepare_metaprompt, seal_cache_a, reconcile_checkpoint

class CacheATest(unittest.TestCase):
    def setUp(self):
        self.scope=CacheAScope("RUN-fixture","1","fixture-principal","a"*64,"b"*64,"cp1")
        self.bounds=CacheABounds()
        self.src={"source_id":"doc","version":"v1","sha256":"c"*64,"classification":"PRIVATE_LOCAL","locator":"fixture://authorized/doc","methods":["lexical","vector"]}
        self.manifest={"scope":self.scope.material(),"sources":[self.src],"scout_id":"scout","researcher_id":"researcher","issued_at":10,"expires_at":200,"authorization_id":"fixture-auth"}
        self.reg=lambda *_:True
        self.rec={"source_id":"doc","version":"v1","document_sha256":"c"*64,"classification":"PRIVATE_LOCAL","method":"vector","scope_sha256":"b"*64,
                  "run_id":"RUN-fixture","revision":"1","policy_sha256":"a"*64,"principal":"fixture-principal","scout_id":"scout","researcher_id":"researcher",
                  "attestation_id":"fixture-retrieval","outcome":"FOUND","fragments":[{"fragment_id":"f1","text":"synthetic","sha256":hashlib.sha256(b"synthetic").hexdigest()}],
                  "doubts":[],"contradictions":[],"observed_at":11,"issued_at":12,"expires_at":100,"token_count":4,"elapsed_seconds":.1}
    def sealed(self,record=None):
        record=deepcopy(self.rec if record is None else record)
        record.pop("receipt_sha256",None)
        return record|{"receipt_sha256":digest(record)}
    def both(self):
        return [self.sealed(), self.sealed(self.rec|{"method":"lexical","attestation_id":"lexical-attestation"})]
    def run_cache(self,records=None,**extra):
        return seal_cache_a(self.scope,self.manifest,self.bounds,self.both() if records is None else records,
                            authority=extra.get("auth",self.reg),verify_receipt=extra.get("verifier",self.reg),now=extra.get("now",20))
    def test_plan_and_checkpoint_replay(self):
        plan=prepare_metaprompt(self.scope,self.manifest,self.bounds,authority=self.reg,now=20)
        self.assertEqual(plan["source_ids"],["doc"])
        self.assertNotIn("fixture://authorized/doc",str(plan))
        packet=self.run_cache()
        self.assertEqual(packet["status"],"HOLD_AWAITING_ATOMIC_CHECKPOINT")
        self.assertEqual(packet["evidence_disposition"],"COMPLETE_EVIDENCE_CANDIDATE")
        self.assertFalse(packet["authority_current"])
        self.assertFalse(packet["checkpoint_persisted"])
        self.assertFalse(packet["stage_advanced"])
        self.assertFalse(packet["external_egress"])
        args=dict(manifest=self.manifest,bounds=self.bounds,authority=self.reg,verify_receipt=self.reg,now=20)
        self.assertEqual(reconcile_checkpoint(self.scope,packet,None,**args),"HOST_ATOMIC_COMMIT_REQUIRED")
        self.assertEqual(reconcile_checkpoint(self.scope,packet,packet,**args),"MATCHING_CANDIDATE_NO_REPLAY")
        with self.assertRaises(CacheARejected):reconcile_checkpoint(self.scope,packet,packet|{"status":"changed"},**args)
    def test_unknown_authority_and_receipt(self):
        for kwargs in ({"auth":None},{"auth":lambda *_:1},{"verifier":lambda *_:False}):
            with self.assertRaises(CacheARejected):self.run_cache(**kwargs)
    def test_scope_and_hash(self):
        for patch in ({"principal":"other"},{"scope_sha256":"d"*64},{"document_sha256":"d"*64},{"document_sha256":"sha-1"},{"classification":"PUBLIC_VERIFIED"},{"version":"v2"},{"researcher_id":"scout"}):
            with self.assertRaises(CacheARejected):self.run_cache([self.sealed(self.rec|patch)])
    def test_unknown_before_attestation(self):
        calls=[]
        with self.assertRaises(CacheARejected):self.run_cache([self.sealed(self.rec|{"source_id":"foreign"})],verifier=lambda *_:calls.append(1))
        self.assertEqual(calls,[])
    def test_negative_vs_unavailable_and_missing(self):
        self.assertEqual(self.run_cache([])["evidence_disposition"],"INCOMPLETE_MISSING_OR_UNAVAILABLE")
        self.assertEqual(self.run_cache([self.sealed(self.rec|{"outcome":"UNAVAILABLE","fragments":[]})])["evidence_disposition"],"INCOMPLETE_MISSING_OR_UNAVAILABLE")
        self.assertEqual(self.run_cache([self.sealed(self.rec|{"outcome":"NO_MATCH","fragments":[]}), self.sealed(self.rec|{"method":"lexical","attestation_id":"lexical-attestation","outcome":"NO_MATCH","fragments":[]})])["evidence_disposition"],"COMPLETE_EVIDENCE_CANDIDATE")
        with self.assertRaises(CacheARejected):self.run_cache([self.sealed(self.rec|{"fragments":[]})])
    def test_lexical_not_vector_and_receipt_tamper(self):
        packet=self.run_cache([self.sealed(self.rec|{"method":"lexical"})])
        self.assertFalse(packet["lexical_vector_evidence_present"])
        self.assertEqual(packet["evidence_disposition"],"INCOMPLETE_MISSING_OR_UNAVAILABLE")
        with self.assertRaises(CacheARejected):self.run_cache([self.sealed()|{"method":"lexical"}])
    def test_ttl_and_clock(self):
        for now in (9,100,200):
            with self.assertRaises(CacheARejected):self.run_cache(now=now)
    def test_limits_duplicates_tamper(self):
        with self.assertRaises(CacheARejected):self.run_cache([self.sealed(),self.sealed()])
        with self.assertRaises(CacheARejected):self.run_cache([self.sealed(self.rec|{"token_count":65537})])
        with self.assertRaises(CacheARejected):self.run_cache([self.sealed(self.rec|{"elapsed_seconds":-1})])
        with self.assertRaises(CacheARejected):self.run_cache([self.sealed(self.rec|{"fragments":[self.rec["fragments"][0]|{"sha256":"d"*64}]})])
        self.bounds=CacheABounds(max_bytes=100)
        with self.assertRaises(CacheARejected):self.run_cache()
    def test_callback_alias_cannot_change_packet(self):
        def mutate(manifest, source, record):
            manifest["scope"]["principal"]="attacker"
            source["classification"]="PUBLIC_VERIFIED"
            record["classification"]="PUBLIC_VERIFIED"
            return True
        packet=self.run_cache(verifier=mutate)
        self.assertEqual(packet["scope"]["principal"],"fixture-principal")
        self.assertEqual(packet["records"][0]["classification"],"PRIVATE_LOCAL")
    def test_vector_only_and_two_methods(self):
        vector=self.run_cache([self.sealed()])
        self.assertEqual(vector["evidence_disposition"],"INCOMPLETE_MISSING_OR_UNAVAILABLE")
        self.assertEqual(vector["missing_source_methods"],[["doc","lexical"]])
        self.assertEqual(self.run_cache()["evidence_disposition"],"COMPLETE_EVIDENCE_CANDIDATE")

    def test_late_revoke_expiry_never_current_or_ready(self):
        current={"authorized":True,"now":20}
        def verifier(*_):
            current.update(authorized=False,now=201)
            return True
        packet=self.run_cache(auth=lambda *_:current["authorized"],verifier=verifier,now=current["now"])
        self.assertEqual(packet["status"],"HOLD_AWAITING_ATOMIC_CHECKPOINT")
        self.assertFalse(packet["authority_current"])
        self.assertFalse(packet["checkpoint_persisted"])
        with self.assertRaises(CacheARejected):
            reconcile_checkpoint(self.scope,packet,None,manifest=self.manifest,bounds=self.bounds,
                                 authority=lambda *_:current["authorized"],verify_receipt=self.reg,now=current["now"])

    def test_final_digest_counts_toward_byte_limit(self):
        from hh01_cache_a import _canonical
        initial=self.run_cache()
        # bounds are part of packet, and this lower bound excludes its own digest.
        before_digest=len(_canonical({k:v for k,v in initial.items() if k!="checkpoint_sha256"}))
        self.bounds=CacheABounds(max_bytes=before_digest+1)
        with self.assertRaises(CacheARejected):self.run_cache()
    def test_invalid_bound_and_source(self):
        self.bounds=CacheABounds(max_seconds=float("nan"))
        with self.assertRaises(CacheARejected):self.run_cache()
        self.bounds=CacheABounds()
        self.src["sha256"]="not-sha"
        with self.assertRaises(CacheARejected):self.run_cache()
if __name__=="__main__":unittest.main()
