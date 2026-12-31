"""Actual Windows pinned-file and SQLite/FTS fixture acceptance tests."""
import copy
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import brain
import scoped_ingest as si


@unittest.skipUnless(os.name=="nt","Windows fixture")
class ScopedTests(unittest.TestCase):
    def setUp(self):
        self.home=Path.home().resolve()
        self.tmp=Path(tempfile.mkdtemp(prefix="jz_scoped_fixture_",dir=self.home))
        self.addCleanup(self.cleanup)
        self.root=self.tmp/"docs";self.root.mkdir()
        self.state=self.tmp/"fixture-db";self.state.mkdir()
        self.patcher=patch.multiple(brain,STATE_DIR=self.state,DB_FILE=self.state/"brain.sqlite3",
                                    RAW_DIR=self.tmp/"fixture-notes")
        self.patcher.start();self.addCleanup(self.patcher.stop)
        db=brain._db();db.close()
        self.ollama=patch.object(brain,"_ollama",side_effect=AssertionError("provider invoked"))
        self.ollama.start();self.addCleanup(self.ollama.stop)

    def cleanup(self):
        actual=self.tmp.resolve()
        if actual.parent!=self.home or not actual.name.startswith("jz_scoped_fixture_"):
            raise RuntimeError("unsafe fixture cleanup")
        shutil.rmtree(actual)

    def file(self,name="alpha.txt",text="synthetic scoped needle alpha"):
        p=self.root/name;p.write_text(text,encoding="utf8");return p

    def entry(self,p,ident="a"):
        return {"id":ident,"path":str(p),"activity":"INACTIVE_CONFIRMED",
                **si.inspect_source(str(p),[str(self.root)])}

    def manifest(self,entries):
        return {"version":1,"operation_id":"fixture-run","mode":"metadata_fts_only",
                "roots":[str(self.root)],"entries":entries}

    def auth(self,m,apply=True):
        return si.ScopeAuthorization(si.manifest_digest(m),(str(self.root),),
                                     "TEST-SCOPE","fixture",apply)

    def apply(self,m):
        return si.run_manifest(m,self.auth(m),dry_run=False,db_factory=brain._db,
                               stop_requested=lambda:False)

    def count(self,table):
        db=brain._db()
        try:return db.execute("SELECT count(*) FROM "+table).fetchone()[0]
        finally:db.close()

    def test_real_fts_idempotent_and_no_outside(self):
        p=self.file();other=self.file("outside-list.txt","synthetic unrelated")
        m=self.manifest([self.entry(p)])
        r=self.apply(m)
        self.assertEqual(r["status_counts"],{"EXTRACTED_FTS":1})
        self.assertIsNotNone(r["items"][0]["receipt_id"])
        self.assertEqual(self.count("documents"),1)
        self.assertEqual(self.count("raw_fts"),1)
        self.assertEqual(self.count("chunks"),0)
        self.assertEqual(self.count("jobs"),0)
        self.assertEqual(self.count("agent_mutations"),1)
        db=brain._db()
        try:
            self.assertEqual([x[0] for x in db.execute("SELECT path FROM raw_fts WHERE raw_fts MATCH 'needle'")],[str(p)])
            self.assertIsNone(db.execute("SELECT id FROM documents WHERE path=?",(str(other),)).fetchone())
        finally:db.close()
        result=brain.search("needle",mode="lexical")
        self.assertIn(str(p),[x["path"] for x in result["results"]])
        self.assertEqual(self.apply(m)["status_counts"],{"UNCHANGED":1})
        self.assertEqual(self.count("agent_mutations"),1)
        self.assertTrue(p.exists() and other.exists())


    def inv_factory(self):
        import inventario
        with patch.multiple(inventario,STATE_DIR=self.state,DB_FILE=self.state/"fixture_inventory.sqlite3"):
            return inventario.connect()

    def reconcile(self,m,r,stop=lambda:False):
        return si.reconcile_inventory(m,self.auth(m),r,brain_db_factory=brain._db,
              inventory_db_factory=self.inv_factory,stop_requested=stop)

    def test_inventory_scoped_and_retry(self):
        p=self.file();other=self.file("unlisted.txt")
        m=self.manifest([self.entry(p)])
        r=self.apply(m)
        v=self.reconcile(m,r)
        self.assertTrue(v["inventory_reconciled"])
        self.assertFalse(v["atomic_across_databases"])
        self.assertEqual(v["status_counts"],{"INVENTORY_RECORDED":1})
        db=self.inv_factory()
        try:
            self.assertEqual(db.execute("SELECT path,size FROM items").fetchall(),[(str(p),p.stat().st_size)])
            self.assertEqual(db.execute("SELECT count(*) FROM runs").fetchone()[0],0)
            self.assertEqual(db.execute("SELECT count(*) FROM directories").fetchone()[0],0)
        finally:db.close()
        again=self.reconcile(m,self.apply(m))
        self.assertEqual(again["status_counts"],{"INVENTORY_UNCHANGED":1})
        self.assertEqual(again["items"][0]["inventory_receipt_id"],v["items"][0]["inventory_receipt_id"])
        self.assertEqual(self.count("agent_mutations"),2)
        self.assertTrue(p.exists() and other.exists())

    def test_inventory_forged_brain_receipt(self):
        m=self.manifest([self.entry(self.file())])
        r=self.apply(m)
        r["items"][0]["doc_id"]+=1
        v=self.reconcile(m,r)
        self.assertEqual(v["status_counts"],{"BRAIN_EVIDENCE_MISMATCH":1})
        self.assertFalse(v["inventory_reconciled"])
        db=self.inv_factory()
        try:self.assertEqual(db.execute("SELECT count(*) FROM items").fetchone()[0],0)
        finally:db.close()

    def test_inventory_changed_between_stages(self):
        p=self.file();m=self.manifest([self.entry(p)])
        r=self.apply(m)
        p.write_text("different source")
        self.assertEqual(self.reconcile(m,r)["status_counts"],{"CHANGED":1})

    def test_inventory_receipt_failure_retry(self):
        p=self.file();m=self.manifest([self.entry(p)]);r=self.apply(m)
        db=brain._db()
        try:
            db.execute("CREATE TRIGGER fixture_fail_ledger BEFORE INSERT ON agent_mutations "
                       "WHEN NEW.operation='inventory_metadata_verified' "
                       "BEGIN SELECT RAISE(ABORT,'fixture fail'); END")
            db.commit()
        finally:db.close()
        self.assertEqual(self.reconcile(m,r)["status_counts"],{"INVENTORY_COMMITTED_RECEIPT_PENDING":1})
        db=self.inv_factory()
        try:self.assertEqual(db.execute("SELECT count(*) FROM items").fetchone()[0],1)
        finally:db.close()
        db=brain._db()
        try:db.execute("DROP TRIGGER fixture_fail_ledger");db.commit()
        finally:db.close()
        self.assertEqual(self.reconcile(m,r)["status_counts"],{"INVENTORY_UNCHANGED":1})
        self.assertEqual(self.count("agent_mutations"),2)

    def test_inventory_conflict_not_overwritten(self):
        p=self.file();m=self.manifest([self.entry(p)]);r=self.apply(m)
        self.reconcile(m,r)
        db=self.inv_factory()
        try:db.execute("UPDATE items SET size=1");db.commit()
        finally:db.close()
        self.assertEqual(self.reconcile(m,r)["status_counts"],{"INVENTORY_CONFLICT_REVIEW":1})
        db=self.inv_factory()
        try:self.assertEqual(db.execute("SELECT size FROM items").fetchone()[0],1)
        finally:db.close()

    def test_inventory_stop_and_non_eligible(self):
        m=self.manifest([self.entry(self.file())]);r=self.apply(m)
        self.assertEqual(self.reconcile(m,r,stop=lambda:True)["status_counts"],{"STOPPED":1})
        r["items"][0]["status"]="SENSITIVE_REVIEW"
        self.assertEqual(self.reconcile(m,r)["status_counts"],{"NOT_ELIGIBLE":1})
        db=self.inv_factory()
        try:self.assertEqual(db.execute("SELECT count(*) FROM items").fetchone()[0],0)
        finally:db.close()


    def test_fts_content_seal_and_exact_receipt(self):
        import hashlib,json
        p=self.file();m=self.manifest([self.entry(p)]);r=self.apply(m)
        row=r["items"][0]
        db=brain._db()
        try:
            body=db.execute("SELECT body FROM raw_fts WHERE rowid=?",(row["doc_id"],)).fetchone()[0]
            self.assertEqual(row["fts_sha256"],hashlib.sha256(body.encode("utf-8")).hexdigest())
            self.assertEqual(si.verify_fts_receipt(db,p,m["entries"][0],self.auth(m),row),body)
            rec=json.loads(db.execute("SELECT evidence FROM agent_mutations WHERE id=?",(row["receipt_id"],)).fetchone()[0])
            self.assertEqual(rec["fts_sha256"],row["fts_sha256"])
            bogus=dict(row,receipt_id=row["receipt_id"]+1)
            with self.assertRaisesRegex(si.ScopeError,"INVALID_FTS_RECEIPT"):
                si.verify_fts_receipt(db,p,m["entries"][0],self.auth(m),bogus)
        finally:db.close()
        repeated=self.apply(m)["items"][0]
        self.assertEqual(repeated["status"],"UNCHANGED")
        self.assertEqual(repeated["receipt_id"],row["receipt_id"])
        self.assertEqual(repeated["fts_sha256"],row["fts_sha256"])

    def test_fts_stale_or_mismatched_body_cannot_reach_inventory(self):
        p=self.file();m=self.manifest([self.entry(p)]);r=self.apply(m)
        bogus=copy.deepcopy(r);bogus["items"][0]["fts_sha256"]="0"*64
        self.assertEqual(self.reconcile(m,bogus)["status_counts"],{"FTS_SEAL_MISMATCH":1})
        db=brain._db()
        try:db.execute("UPDATE raw_fts SET body='tampered text'");db.commit()
        finally:db.close()
        self.assertEqual(self.reconcile(m,r)["status_counts"],{"FTS_SEAL_MISMATCH":1})
        self.assertEqual(self.apply(m)["status_counts"],{"FTS_SEAL_MISMATCH":1})
        db=self.inv_factory()
        try:self.assertEqual(db.execute("SELECT count(*) FROM items").fetchone()[0],0)
        finally:db.close()


    def test_shared_metadata_sensitivity_no_read(self):
        import jardinero
        p=self.file("01_motor_factura.txt")
        self.assertTrue(jardinero.denied(p,pots=[self.root]))
        self.assertEqual(si._deny(p,[self.root]),"SENSITIVE_REVIEW")
        e={"id":"sensitive","path":str(p),"size":0,"mtime_ns":0,
           "file_id":"0"*8+":"+"0"*16,"sha256":"0"*64,"activity":"INACTIVE_CONFIRMED"}
        m=self.manifest([e])
        with patch.object(si,"_pinned",side_effect=AssertionError("sensitive source opened")):
            self.assertEqual(self.apply(m)["status_counts"],{"SENSITIVE_REVIEW":1})
        self.assertEqual(self.count("documents"),0)
        self.assertEqual(self.count("raw_fts"),0)

    def test_shared_content_sensitivity_before_fts(self):
        # Synthetic identifier pattern deliberately not a real user identity.
        import jardinero
        text="synthetic private pattern 9-0000-0000"
        self.assertTrue(jardinero.PRIVATE_PATTERN.search(text))
        self.assertTrue(brain.scoped_sensitive_text(text))
        p=self.file(text=text);m=self.manifest([self.entry(p)])
        r=self.apply(m)
        self.assertEqual(r["status_counts"],{"SENSITIVE_REVIEW":1})
        self.assertEqual(self.count("raw_fts"),0)
        db=brain._db()
        try:self.assertIsNone(db.execute("SELECT raw_gzip FROM documents").fetchone()[0])
        finally:db.close()
        self.assertFalse(self.reconcile(m,r)["inventory_reconciled"])
        allowed=self.file("technical.txt","synthetic motor technical document")
        self.assertFalse(brain.scoped_sensitive_text("synthetic motor technical document"))
        self.assertEqual(self.apply(self.manifest([self.entry(allowed)]))["status_counts"],{"EXTRACTED_FTS":1})

    def test_dry_run_opens_no_database(self):
        m=self.manifest([self.entry(self.file())])
        r=si.run_manifest(m,self.auth(m),db_factory=lambda:self.fail("DB opened during preview"))
        self.assertEqual(r["status_counts"],{"READY_PREVIEW":1})
        self.assertEqual(self.count("documents"),0)

    def test_scope_digest_duplicate_and_outside(self):
        m=self.manifest([self.entry(self.file())]);auth=self.auth(m)
        bad=copy.deepcopy(m);bad["entries"][0]["sha256"]="0"*64
        with self.assertRaisesRegex(si.ScopeError,"MANIFEST_DIGEST_MISMATCH"):
            si.run_manifest(bad,auth)
        bad=copy.deepcopy(m);bad["roots"]=[str(self.tmp)]
        with self.assertRaisesRegex(si.ScopeError,"ROOT_AUTHORIZATION_MISMATCH"):
            si.run_manifest(bad,self.auth(bad))
        bad=copy.deepcopy(m);bad["entries"][0]["path"]=str(self.tmp/"other.txt")
        with self.assertRaisesRegex(si.ScopeError,"OUT_OF_SCOPE"):
            self.apply(bad)
        dupe=self.manifest([m["entries"][0],dict(m["entries"][0],id="b")])
        with self.assertRaisesRegex(si.ScopeError,"DUPLICATE_PATH"):
            self.apply(dupe)
        self.assertEqual(self.count("documents"),0)

    def test_apply_authorization_required(self):
        m=self.manifest([self.entry(self.file())])
        with self.assertRaisesRegex(si.ScopeError,"APPLY_AUTHORIZATION_REQUIRED"):
            si.run_manifest(m,self.auth(m,False),dry_run=False,db_factory=brain._db,
                            stop_requested=lambda:False)

    def test_secret_name_denied_before_read(self):
        p=self.file("auth.json")
        e={"id":"secret","path":str(p),"size":0,"mtime_ns":0,"file_id":"0"*8+":"+"0"*16,
           "sha256":"0"*64,"activity":"INACTIVE_CONFIRMED"}
        m=self.manifest([e])
        with patch.object(si,"_pinned",side_effect=AssertionError("secret read")):
            self.assertEqual(self.apply(m)["status_counts"],{"SENSITIVE_REVIEW":1})
        self.assertEqual(self.count("documents"),0)

    def test_content_secret_no_raw_fts(self):
        m=self.manifest([self.entry(self.file(text="password=abcdefghijklmnopQRST"))])
        self.assertEqual(self.apply(m)["status_counts"],{"SENSITIVE_REVIEW":1})
        self.assertEqual(self.count("raw_fts"),0)
        db=brain._db()
        try:self.assertIsNone(db.execute("SELECT raw_gzip FROM documents").fetchone()[0])
        finally:db.close()

    def test_changed_source_rejected(self):
        p=self.file();m=self.manifest([self.entry(p)])
        p.write_text("different text",encoding="utf8")
        self.assertEqual(self.apply(m)["status_counts"],{"CHANGED":1})
        self.assertEqual(self.count("documents"),0)

    def test_activity_and_unsupported_no_source_read(self):
        e=self.entry(self.file());e["activity"]="REVIEW"
        b=self.entry(self.file("fixture.jpg","synthetic media"),"b")
        m=self.manifest([e,b])
        with patch.object(si,"_pinned",side_effect=AssertionError("unapproved source read")):
            self.assertEqual(self.apply(m)["status_counts"],{"ACTIVE_REVIEW":1,"METADATA_ONLY_UNSUPPORTED":1})

    def test_actual_windows_lock(self):
        p=self.file();m=self.manifest([self.entry(p)])
        win=ctypes.WinDLL("kernel32",use_last_error=True)
        create=win.CreateFileW
        create.argtypes=[wintypes.LPCWSTR,wintypes.DWORD,wintypes.DWORD,wintypes.LPVOID,
                         wintypes.DWORD,wintypes.DWORD,wintypes.HANDLE]
        create.restype=wintypes.HANDLE
        close=win.CloseHandle;close.argtypes=[wintypes.HANDLE]
        h=create(str(p),0x80000000,0,None,3,0x80,None)
        self.assertNotIn(h,(None,ctypes.c_void_p(-1).value))
        try:self.assertEqual(self.apply(m)["status_counts"],{"ACTIVE_OR_INACCESSIBLE":1})
        finally:close(h)

    def test_hardlink_rejected(self):
        p=self.file();m=self.manifest([self.entry(p)])
        os.link(p,self.root/"alias.txt")
        self.assertEqual(self.apply(m)["status_counts"],{"LINK_OR_NOT_FILE":1})
        self.assertEqual(self.count("documents"),0)

    def test_stop_no_source_read(self):
        m=self.manifest([self.entry(self.file())])
        with patch.object(si,"_pinned",side_effect=AssertionError("source read during STOP")):
            r=si.run_manifest(m,self.auth(m),dry_run=False,db_factory=brain._db,
                              stop_requested=lambda:True)
        self.assertEqual(r["status_counts"],{"STOPPED":1})

    def test_receipt_atomic_rollback(self):
        m=self.manifest([self.entry(self.file())])
        with patch.object(si,"_record_index",side_effect=RuntimeError("fixture failure")):
            self.assertEqual(self.apply(m)["status_counts"],{"INDEX_ERROR":1})
        self.assertEqual(self.count("documents"),0)
        self.assertEqual(self.count("raw_fts"),0)
        self.assertEqual(self.count("agent_mutations"),0)

    def test_existing_changed_no_overwrite(self):
        p=self.file();self.apply(self.manifest([self.entry(p)]))
        p.write_text("new fixture content",encoding="utf8")
        result=self.apply(self.manifest([self.entry(p)]))
        self.assertEqual(result["status_counts"],{"REVIEW_EXISTING_CHANGED":1})
        self.assertEqual(self.count("documents"),1)
        self.assertEqual(self.count("agent_mutations"),1)

    def test_global_job_active_not_interfered(self):
        db=brain._db()
        try:
            now=brain._now()
            db.execute("INSERT INTO jobs(started_at,updated_at,status,roots,total_items,phase) "
                       "VALUES(?,?,'running','[]',1,'scan')",(now,now))
            db.commit()
        finally:db.close()
        m=self.manifest([self.entry(self.file())])
        self.assertEqual(self.apply(m)["status_counts"],{"GLOBAL_JOB_ACTIVE":1})
        self.assertEqual(self.count("jobs"),1)
        self.assertEqual(self.count("documents"),0)

    def test_real_reparse_ancestor(self):
        target=self.tmp/"outside"
        target.mkdir()
        (target/"test.txt").write_text("synthetic",encoding="utf8")
        link=self.root/"fixture-link"
        try:
            os.symlink(str(target),str(link),target_is_directory=True)
        except OSError:
            # A junction within this synthetic fixture does not require symlink privilege.
            script="$null=New-Item -ItemType Junction -Path "+repr(str(link))+" -Target "+repr(str(target))
            r=subprocess.run(["powershell","-NoProfile","-NonInteractive","-Command",script],
                             capture_output=True,timeout=8,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            if r.returncode!=0 or not link.is_junction():
                self.skipTest("Windows symlink and junction unavailable")
        try:
            with self.assertRaisesRegex(si.ScopeError,"REPARSE_OFFLINE"):
                si.inspect_source(str(link/"test.txt"),[str(self.root)])
        finally:
            # Remove only our own synthetic reparse entry; never traverse target.
            if (link.is_symlink() or link.is_junction()) and link.parent==self.root:
                os.rmdir(link)

    def test_reserved_alias_rejected_before_read(self):
        for suffix in ("auth.json.","CON.txt","file.txt:stream"):
            with self.assertRaisesRegex(si.ScopeError,"INVALID_PATH"):
                si.inspect_source(str(self.root/suffix),[str(self.root)])

    def test_metadata_drift_not_claimed_unchanged(self):
        path=self.file()
        self.apply(self.manifest([self.entry(path)]))
        st=path.stat()
        os.utime(path,ns=(st.st_atime_ns,st.st_mtime_ns-5_000_000_000))
        self.assertEqual(self.apply(self.manifest([self.entry(path)]))["status_counts"],
                         {"REVIEW_EXISTING_METADATA_DRIFT":1})
        self.assertEqual(self.count("documents"),1)

    def test_existing_writer_default_embedding_queue_preserved(self):
        path=self.file(text="synthetic writer default fixture long enough for an embedding chunk")
        st=path.stat()
        db=brain._db()
        try:
            state=brain._process_file_once(db,(str(path),path.name,path.suffix,
                                                 st.st_size,st.st_mtime))
            db.commit()
            self.assertEqual(state,"EXTRACTED")
            self.assertGreater(db.execute("SELECT count(*) FROM chunks WHERE state='pending'").fetchone()[0],0)
        finally:db.close()

    def test_master_manifest_must_partition_authorized_batches(self):
        e=self.entry(self.file());m=self.manifest([dict(e,id=str(i)) for i in range(31)])
        with self.assertRaisesRegex(si.ScopeError,"INVALID_BATCH_SIZE"):
            self.apply(m)


if __name__=="__main__":
    unittest.main()
