import hashlib
import sqlite3
import struct
import unittest
import tempfile
from pathlib import Path
import re
from unittest.mock import patch
from copy import deepcopy
from hh01_cache_a import CacheAScope, CacheARejected
from hh01_scoped_retrieval import retrieve_scoped, MODEL

def sha(x):return hashlib.sha256(x).hexdigest()
def vec(v):return struct.pack("<1024f",v,*([0.0]*1023))
class RetrievalTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/"brain.db"
        self.con=sqlite3.connect(self.path);self.con.row_factory=sqlite3.Row;self.addCleanup(self.con.close)
        # Exact selected columns/types from current public brain.py schema.
        self.con.executescript("""CREATE TABLE documents(id INTEGER PRIMARY KEY,path TEXT NOT NULL UNIQUE COLLATE NOCASE,
          name TEXT NOT NULL,extension TEXT NOT NULL,size INTEGER,modified REAL,sha256 TEXT,parser TEXT,state TEXT NOT NULL,raw_gzip BLOB,
          char_count INTEGER NOT NULL DEFAULT 0,project_path TEXT,error TEXT,indexed_at TEXT NOT NULL);
          CREATE TABLE chunks(id INTEGER PRIMARY KEY,doc_id INTEGER NOT NULL,chunk_ix INTEGER NOT NULL,body TEXT NOT NULL,
          model TEXT,embedding BLOB,state TEXT NOT NULL DEFAULT 'pending',UNIQUE(doc_id,chunk_ix));""")
        self.scope=CacheAScope("RUN-x","1","fixture-owner","a"*64,"b"*64,"cp1")
        self.body="alpha synthetic"
        self.query="alpha"
        self.doc={"source_id":"local-doc","doc_id":1,"path":"/fixture/allowed.md","sha256":"c"*64,
                  "indexed_at":"version-1","parser":"jz019-extract-v1","classification":"PRIVATE_LOCAL","chunks":[
                    {"chunk_id":1,"chunk_ix":0,"body_sha256":sha(self.body.encode()),"model":MODEL,"state":"embedded","embedding_sha256":sha(vec(1.0)),"embedding_model_revision":"d"*64,"embedding_proof_id":"embedding-attested-fixture"}]}
        self.manifest={"scope":self.scope.material(),"authorization_id":"fixture-authority","database_path":str(self.path.resolve()),"database_identity":[self.path.stat().st_dev,self.path.stat().st_ino],"model":MODEL,"model_revision":"d"*64,
                       "issued_at":10,"expires_at":100,"documents":[self.doc]}
        self.con.execute("INSERT INTO documents(id,path,name,extension,sha256,parser,state,indexed_at) VALUES(1,?,?,?,?,?,'EXTRACTED',?)",
                         (self.doc["path"],"allowed.md",".md",self.doc["sha256"],self.doc["parser"],self.doc["indexed_at"]))
        self.con.execute("INSERT INTO chunks VALUES(1,1,0,?,?,?,'embedded')",(self.body,MODEL,vec(1.0)))
        self.con.execute("INSERT INTO documents(id,path,name,extension,sha256,parser,state,indexed_at) VALUES(2,'/foreign/secret.md','secret.md','.md',?,'jz019-extract-v1','EXTRACTED','version-1')",("e"*64,))
        self.con.execute("INSERT INTO chunks VALUES(2,2,0,'alpha alpha SECRET FOREIGN',?,?,'embedded')",(MODEL,vec(1.0)))
        self.vector=vec(1.0)
        self.receipt={"scope":self.scope.material(),"query_sha256":sha(self.query.encode()),"model":MODEL,"model_revision":"d"*64,
                      "dimension":1024,"embedding_sha256":sha(self.vector),"issued_at":11,"expires_at":90,"issuer_proof_id":"synthetic"}
        self.con.commit();self.con.execute("PRAGMA query_only=ON");self.con.execute("BEGIN")
    def retrieve(self,**kw):
        args=dict(verify_manifest=lambda _:True,path_allowed=lambda path:".env" not in path,
                  sensitive_patterns=(re.compile("SECRET"),),query_vector=self.vector,vector_receipt=self.receipt,
                  verify_vector=lambda *_:True,now=20)
        args.update(kw)
        return retrieve_scoped(self.scope,self.manifest,self.query,**args)
    def change(self,sql,params=()):
        self.con.rollback();self.con.execute("PRAGMA query_only=OFF");self.con.execute(sql,params);self.con.commit()
        self.con.execute("PRAGMA query_only=ON");self.con.execute("BEGIN")
    def test_exact_scoped_both_and_no_global_queries(self):
        statements=[];real=sqlite3.connect
        def connect(*args,**kwargs):
            con=real(*args,**kwargs);con.set_trace_callback(statements.append);return con
        with patch("hh01_scoped_retrieval.sqlite3.connect",side_effect=connect):p=self.retrieve()
        self.assertEqual([r["outcome"] for r in p["records"]],["FOUND","FOUND"])
        self.assertTrue(all(r["fragments"][0]["text"]==self.body for r in p["records"]))
        self.assertNotIn("FOREIGN",str(p));self.assertFalse(p["stage_advanced"]);self.assertFalse(p["external_egress"])
        self.assertEqual(p["status"],"HOLD_AWAITING_ATOMIC_CHECKPOINT")
        self.assertFalse(any("vec_chunks" in s or "raw_fts" in s or "bm25" in s for s in statements))
        self.assertFalse(any("doc_id=2" in s or "id=2 AND" in s for s in statements))
    def test_missing_vector_not_negative(self):
        self.assertEqual(self.retrieve(vector_receipt=None)["records"][1]["outcome"],"UNAVAILABLE")
        self.assertEqual(self.retrieve(verify_vector=lambda *_:1)["records"][1]["outcome"],"UNAVAILABLE")
        self.assertEqual(self.retrieve(vector_receipt=self.receipt|{"model_revision":"f"*64})["records"][1]["outcome"],"UNAVAILABLE")
    def test_negative_vector_and_lexical(self):
        self.query="beta";self.vector=vec(3.0)
        self.receipt.update(query_sha256=sha(b"beta"),embedding_sha256=sha(self.vector))
        self.assertEqual([r["outcome"] for r in self.retrieve()["records"]],["NO_MATCH","NO_MATCH"])
    def test_wrong_scope_hash_path_before_read(self):
        for key,val in (("path","/fixture/../other.md"),("sha256","f"*64),("indexed_at","different"),("path","/other.md")):
            prior=self.doc[key];self.doc[key]=val
            with self.assertRaises(CacheARejected):self.retrieve()
            self.doc[key]=prior
        with self.assertRaises(CacheARejected):self.retrieve(verify_manifest=lambda _:False)
    def test_path_policy_before_select(self):
        with patch("hh01_scoped_retrieval.sqlite3.connect") as opened:
            with self.assertRaises(CacheARejected):self.retrieve(path_allowed=lambda _:False)
            opened.assert_not_called()
    def test_secret_before_ranking(self):
        self.change("UPDATE chunks SET body=? WHERE id=1",("SECRET",));self.doc["chunks"][0]["body_sha256"]=sha(b"SECRET")
        with self.assertRaises(CacheARejected):self.retrieve()
    def test_stale_chunk_embedding_and_incomplete_coverage(self):
        self.change("UPDATE chunks SET embedding=? WHERE id=1",(vec(4.0),))
        with self.assertRaises(CacheARejected):self.retrieve()
        self.change("UPDATE chunks SET embedding=? WHERE id=1",(vec(1.0),))
        self.change("INSERT INTO chunks VALUES(3,1,1,'extra',NULL,NULL,'pending')")
        with self.assertRaises(CacheARejected):self.retrieve()
    def test_pending_embedding_vector_unavailable(self):
        self.change("UPDATE chunks SET state='pending',model=NULL,embedding=NULL WHERE id=1")
        self.doc["chunks"][0].update(state="pending",model=None,embedding_sha256=None,embedding_model_revision=None,embedding_proof_id=None)
        self.assertEqual([r["outcome"] for r in self.retrieve()["records"]],["FOUND","UNAVAILABLE"])
    def test_wrong_source_chunk_and_readonly(self):
        self.doc["chunks"][0]["chunk_id"]=2
        with self.assertRaises(CacheARejected):self.retrieve()
        self.doc["chunks"][0]["chunk_id"]=1
        self.manifest["database_identity"][1]+=1
        with patch("hh01_scoped_retrieval.sqlite3.connect") as opened:
            with self.assertRaises(CacheARejected):self.retrieve()
            opened.assert_not_called()
    def test_borrowed_rollback_and_revocation_zero_open(self):
        current={"allowed":True}
        def policy(_):
            self.con.rollback();self.con.execute("PRAGMA query_only=OFF")
            current["allowed"]=False
            return True
        with patch("hh01_scoped_retrieval.sqlite3.connect") as opened:
            with self.assertRaises(CacheARejected):self.retrieve(path_allowed=policy,verify_manifest=lambda _:current["allowed"])
            opened.assert_not_called()

    def test_chunk_embedding_model_revision_mismatch_zero_open(self):
        self.doc["chunks"][0]["embedding_model_revision"]="f"*64
        with patch("hh01_scoped_retrieval.sqlite3.connect") as opened:
            with self.assertRaises(CacheARejected):self.retrieve()
            opened.assert_not_called()

    def test_private_query_connection_is_readonly_and_no_callback_body(self):
        calls=[]
        real=sqlite3.connect
        def connect(filename,**kwargs):
            calls.append((filename,kwargs))
            return real(filename,**kwargs)
        with patch("hh01_scoped_retrieval.sqlite3.connect",side_effect=connect):
            result=self.retrieve()
        self.assertEqual(len(calls),1)
        self.assertTrue(calls[0][0].endswith("?mode=ro"))
        self.assertTrue(calls[0][1]["uri"])
        self.assertFalse(result["authority_current"])

    def test_snapshot_expiration_and_alias(self):
        with self.assertRaises(CacheARejected):self.retrieve(now=100)
        def verifier(body):
            body["documents"][0]["path"]="/foreign/secret.md"
            return True
        self.assertEqual(self.retrieve(verify_manifest=verifier)["records"][0]["fragments"][0]["text"],self.body)
if __name__=="__main__":unittest.main()
