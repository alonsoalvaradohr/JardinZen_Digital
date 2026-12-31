import json,tempfile,time,unittest
from pathlib import Path
from unittest.mock import Mock,patch
import ollama_calibration as c

class CalibrationTests(unittest.TestCase):
    def setUp(self):
        self.clock=patch("ollama_calibration.time.time",return_value=c.CUTOFF_UTC-60)
        self.clock.start();self.addCleanup(self.clock.stop)
    def sample(self,ram=4,commit=20,vram=7,paging=0):return {"ram_gb":ram,"commit_gb":commit,"vram_gb":vram,"pages_read_sec":paging}
    def task(self,**extra):
        scope=c.request_scope();return dict(scope,scope_sha256=c.digest(scope),status="PENDING",next_check_at=0,**extra)
    def receipt(self):return {"prompt_tokens":3400,"output_tokens":12,"total_duration_ns":100,"load_duration_ns":20,"eval_duration_ns":30}
    def test_strict_identity_schema_and_tokens(self):
        data={"model":c.MODEL,"done":True,"done_reason":"stop","response":"{\"ok\":true}","prompt_eval_count":3400,"eval_count":12,"total_duration":100,"load_duration":20,"eval_duration":30}
        self.assertEqual(c.validate_response(data)["prompt_tokens"],3400)
        for bad in ({"response":"{\"ok\":1}"},{"prompt_eval_count":100},{"done_reason":"length"},{"model":"another"},{"eval_count":257}):
            with self.assertRaises(ValueError):c.validate_response(dict(data,**bad))
    def test_peak_profile_and_approval(self):
        b=[self.sample()]*4;cold=[self.sample(3,18,4)];warm=[self.sample(2.8,17.9,3.8)];after=[self.sample()]
        p=c.derived_profile(b,cold,warm,after,[self.receipt(),self.receipt()]);self.assertEqual(p["incremental_vram_gb"],3.2);self.assertEqual(p["max_calibrated_prompt_tokens"],3400);self.assertFalse(p["owner_profiled_policy_approved"])
        margins={"ram_gb":.3,"commit_gb":.3,"vram_gb":.3};live=self.sample(2,4,5)
        self.assertFalse(c.profiled_admission(p,live,margins=margins));self.assertTrue(c.profiled_admission(p,live,margins=margins,owner_approved=True))
        self.assertTrue(c.profiled_admission(p,self.sample(.5,4,5),margins=margins,owner_approved=True));p["context_limit"]=8192;self.assertFalse(c.profiled_admission(p,live,margins=margins,owner_approved=True))
    def test_paging_or_gpu_unknown_fail(self):
        with self.assertRaises(ValueError):c.derived_profile([self.sample(paging=100)]*4,[self.sample(3,18,4)],[self.sample(3,18,4)],[self.sample()],[self.receipt(),self.receipt()])
        with self.assertRaises(ValueError):c.derived_profile([self.sample()]*4,[self.sample(3,18,7)],[self.sample(3,18,7)],[self.sample()],[self.receipt(),self.receipt()])
    def test_cutoff_and_manual_off_fail_closed(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"task.json";profile=Path(d)/"profile.json";model=Mock();rm=Mock();manager=Mock();manager.requested.return_value=True;gen=Mock();x=c.Calibration(path=p,profile=profile,model=model,manager=manager,resources=rm,generate=gen)
            c.atomic(p,self.task());
            with patch("ollama_calibration.time.time",return_value=c.CUTOFF_UTC+1):x.tick(Mock(),Mock(),Mock(),Mock())
            self.assertEqual(c.read(p)["status"],"EXPIRED");rm.assert_not_called()
            c.atomic(p,self.task());model._read.return_value={"requested":False,"model":c.MODEL};x.tick(Mock(),Mock(),Mock(),Mock());self.assertEqual(c.read(p)["status"],"CANCELLED");gen.assert_not_called()
    def test_interrupted_not_automatically_retried(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"task.json";gen=Mock();x=c.Calibration(path=p,profile=Path(d)/"profile.json",generate=gen);t=self.task();t["status"]="IN_PROGRESS";c.atomic(p,t);x.tick(Mock(),Mock(),Mock(),Mock());self.assertEqual(c.read(p)["status"],"UNCERTAIN");self.assertTrue(x.status()["cleanup_pending"]);gen.assert_not_called()
    def test_low_resources_pending_no_load(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"task.json";model=Mock();model._read.return_value={"requested":True,"model":c.MODEL};manager=Mock();manager.requested.return_value=True;rm=Mock();rm.snapshot.return_value={"memory":{"free_gb":1.2}};gen=Mock();x=c.Calibration(path=p,profile=Path(d)/"profile.json",model=model,manager=manager,resources=lambda:rm,generate=gen)
            c.atomic(p,self.task());x.tick(Mock(),Mock(),Mock(),Mock());self.assertEqual(c.read(p)["status"],"PENDING");gen.assert_not_called()
    def test_tampered_deadline_denied(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"task.json";gen=Mock();x=c.Calibration(path=p,profile=Path(d)/"profile.json",generate=gen);t=self.task();t["expires_at"]+=86400;c.atomic(p,t);x.tick(Mock(),Mock(),Mock(),Mock());self.assertEqual(c.read(p)["status"],"FAILED");gen.assert_not_called()
    def test_server_explicit_off_cancelled(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"task.json";model=Mock();model._read.return_value={"requested":True,"model":c.MODEL};manager=Mock();manager.requested.return_value=False;gen=Mock();x=c.Calibration(path=p,profile=Path(d)/"profile.json",manager=manager,model=model,generate=gen);c.atomic(p,self.task());x.tick(Mock(),Mock(),Mock(),Mock());self.assertEqual(c.read(p)["status"],"CANCELLED");gen.assert_not_called()
    def effect_fixture(self):
        model=Mock();model._read.return_value={"requested":True,"model":c.MODEL};manager=Mock();manager.requested.return_value=True;rm=Mock();rm.measure_power.return_value={"power_source":"AC"};rm.detect_interactive_workload.return_value={"interactive_heavy_active":False};rm.update_pressure_state.return_value="NORMAL";x=c.Calibration(model=model,manager=manager);x._identity_and_idle=Mock(return_value=True)
        args=dict(phase="cold",t=self.task(),rm=rm,paging=Mock(),baseline=[self.sample()]*4,entry={"size":1024},identity={},marker="own",reservation="own-res",quiesce=Mock(return_value=True),marker_owned=Mock(return_value=True))
        return x,args
    def test_manual_pause_supersession_no_post(self):
        x,args=self.effect_fixture();args["marker_owned"].side_effect=[True,False]
        with patch("ollama_calibration.sample",return_value=self.sample()):
            with self.assertRaises(RuntimeError):x._fresh_effect(**args)
    def test_fresh_ram_commit_vram_paging_and_warm_guard(self):
        for phase in ("cold","warm"):
            x,args=self.effect_fixture();args["phase"]=phase
            with patch("ollama_calibration.sample",return_value=self.sample(ram=1,commit=1)):
                x._fresh_effect(**args)
        for phase,sample in (("cold",self.sample(vram=.1)),("cold",self.sample(paging=100))):
            x,args=self.effect_fixture();args["phase"]=phase
            with patch("ollama_calibration.sample",return_value=sample):
                with self.assertRaises(RuntimeError):x._fresh_effect(**args)
    def test_stolen_identity_before_unload(self):
        x,args=self.effect_fixture();args["phase"]="unload";x._identity_and_idle.side_effect=[True,False]
        with patch("ollama_calibration.sample",return_value=self.sample(ram=.3)):
            with self.assertRaises(RuntimeError):x._fresh_effect(**args)
    def test_durable_unknown_or_corrupt_state_not_resumable(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"task.json";p.write_text("garbage");x=c.Calibration(path=p,profile=Path(d)/"profile.json");self.assertEqual(x.status()["status"],"UNCERTAIN");self.assertTrue(x.status()["cleanup_pending"])
    def test_exact_resident_digest_required(self):
        x,args=self.effect_fixture();self.assertFalse(x._resident({"models":[{"name":c.MODEL,"digest":"other"}]},True));self.assertTrue(x._resident({"models":[{"name":c.MODEL,"digest":c.DIGEST}]},True))
    def rearm_fixture(self,d,**extra):
        p=Path(d)/"task.json";profile=Path(d)/"profile.json";local=Mock();local._read.return_value={"requested":True,"model":c.MODEL}
        manager=Mock();manager.requested.return_value=True;gen=Mock();x=c.Calibration(path=p,profile=profile,model=local,manager=manager,generate=gen)
        t=dict(self.task(),status="EXPIRED",**extra);c.atomic(p,t)
        return x,p,t,gen
    def test_rearm_expired_legacy_and_replay(self):
        with tempfile.TemporaryDirectory() as d,patch("ollama_calibration.time.time",return_value=c.CUTOFF_UTC+10):
            x,p,t,gen=self.rearm_fixture(d);s=x.rearm_status(authorize=True);self.assertTrue(s["can_rearm"])
            out=x.rearm(c.CUTOFF_UTC+600,s["rearm_nonce"],lambda:True);self.assertEqual(out["status"],"ok")
            active=c.read(p);self.assertTrue(c.valid_request(active));self.assertEqual(active["schema"],2);self.assertEqual(active["status"],"PENDING");self.assertTrue(x.wake.is_set())
            self.assertEqual(c.read(p.with_name(p.name+".expired-"+c.digest(t)+".json")),t)
            with self.assertRaises(PermissionError):x.rearm(c.CUTOFF_UTC+700,s["rearm_nonce"],lambda:True)
            self.assertEqual(c.read(p),active);gen.assert_not_called()
    def test_rearm_off_stop_or_active_and_deadline(self):
        with tempfile.TemporaryDirectory() as d,patch("ollama_calibration.time.time",return_value=c.CUTOFF_UTC+10):
            x,p,t,gen=self.rearm_fixture(d)
            for condition in ("off","stop","deadline"):
                x.local._read.return_value={"requested":condition!="off","model":c.MODEL}
                token=x.rearm_status(authorize=True)["rearm_nonce"]
                out=x.rearm(c.CUTOFF_UTC+(9000 if condition=="deadline" else 300),token,lambda:condition!="stop")
                self.assertEqual(out["status"],"blocked");self.assertEqual(c.read(p),t)
            gen.assert_not_called()
    def test_rearm_uncertain_and_stale_grant_rejected(self):
        with tempfile.TemporaryDirectory() as d,patch("ollama_calibration.time.time",return_value=c.CUTOFF_UTC+10):
            x,p,t,gen=self.rearm_fixture(d,cleanup_pending=True)
            self.assertFalse(x.rearm_status(authorize=True)["can_rearm"]);c.atomic(p,dict(t,cleanup_pending=False))
            token=x.rearm_status(authorize=True)["rearm_nonce"];c.atomic(p,dict(t,status="UNCERTAIN"))
            with self.assertRaises(PermissionError):x.rearm(c.CUTOFF_UTC+300,token,lambda:True)
            self.assertEqual(c.read(p)["status"],"UNCERTAIN");gen.assert_not_called()
    def test_dynamic_scope_tamper_and_deadline_invalid(self):
        with tempfile.TemporaryDirectory() as d,patch("ollama_calibration.time.time",return_value=c.CUTOFF_UTC+10):
            x,p,t,gen=self.rearm_fixture(d);nonce=x.rearm_status(authorize=True)["rearm_nonce"]
            x.rearm(c.CUTOFF_UTC+500,nonce,lambda:True);active=c.read(p);active["expires_at"]+=100
            self.assertFalse(c.valid_request(active))
            active["expires_at"]+=9000;active["scope_sha256"]=c.digest(c.session_scope(active));self.assertFalse(c.valid_request(active));gen.assert_not_called()
    def test_existing_profile_rearm_and_pending_preserves_evidence(self):
        with tempfile.TemporaryDirectory() as d,patch("ollama_calibration.time.time",return_value=c.CUTOFF_UTC+10):
            x,p,t,gen=self.rearm_fixture(d);token=x.rearm_status(authorize=True)["rearm_nonce"]
            x.profile.write_bytes(b"prior profile even if invalid");self.assertFalse(x.rearm_status(authorize=True)["can_rearm"])
            self.assertEqual(x.rearm(c.CUTOFF_UTC+300,token,lambda:True)["reason"],"profile_exists_or_unknown")
            self.assertEqual(c.read(p),t);self.assertEqual(x.profile.read_bytes(),b"prior profile even if invalid");gen.assert_not_called()
            x.profile.unlink();token=x.rearm_status(authorize=True)["rearm_nonce"];x.rearm(c.CUTOFF_UTC+300,token,lambda:True)
            x.profile.write_bytes(b"raced");x.tick(Mock(),Mock(),Mock(),Mock())
            self.assertEqual(c.read(p)["status"],"FAILED");self.assertEqual(x.profile.read_bytes(),b"raced");gen.assert_not_called()
    def test_profile_check_pre_effect_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            x,args=self.effect_fixture();x.profile=Path(d)/"evidence.json";x.profile.write_bytes(b"existing")
            with self.assertRaisesRegex(RuntimeError,"existing_profile_preserved"):x._fresh_effect(**args)
            with self.assertRaises(FileExistsError):c.atomic_new(x.profile,{"new":1})
            self.assertEqual(x.profile.read_bytes(),b"existing")
            x.profile.unlink();c.atomic_new(x.profile,{"new":1});self.assertEqual(c.read(x.profile),{"new":1})

class AdaptiveProfileTests(unittest.TestCase):
    def sample(self,ram=4,commit=20,vram=7,paging=0):return {"ram_gb":ram,"commit_gb":commit,"vram_gb":vram,"pages_read_sec":paging}
    def profile(self):
        receipt={"prompt_tokens":400,"output_tokens":12,"total_duration_ns":100,"load_duration_ns":20,"eval_duration_ns":30}
        return c.derived_profile([self.sample()]*4,[self.sample(3.3,18.8,4.7)],[self.sample(3.2,18.7,4.6)],[self.sample()],[receipt,receipt],c.calibration_plan(512))
    def test_exact_small_rung_and_payload(self):
        p=c.calibration_plan(512);body=c.request_body(p);self.assertEqual(body["options"]["num_ctx"],512);self.assertEqual(body["options"]["num_predict"],64);self.assertEqual(p["kv_increment_bytes_estimate"],18*2**20)
        self.assertLess(len(body["prompt"]),len(c.PROMPT));self.assertRaises(ValueError,c.calibration_plan,513)
    def test_adaptive_scope_exact_and_tamper(self):
        now=c.CUTOFF_UTC+1
        with patch("ollama_calibration.time.time",return_value=now):
            scope=c.adaptive_scope(dict(context_limit=512,issued_at=now,expires_at=now+300,authorization="authenticated-local-operator",session_id="a"*32,previous_scope_sha256="b"*64,previous_request_sha256="c"*64))
            t=dict(scope,scope_sha256=c.digest(scope));self.assertTrue(c.valid_request(t));self.assertEqual(c.request_plan(t),c.calibration_plan(512))
            t["context_limit"]=1024;self.assertFalse(c.valid_request(t));self.assertRaises(ValueError,c.request_plan,t)
    def test_actual_tokens_and_profile_rung(self):
        obj={"model":c.MODEL,"done":True,"done_reason":"stop","response":"{\"ok\":true}","prompt_eval_count":400,"eval_count":12,"total_duration":100,"load_duration":20,"eval_duration":30};p=c.calibration_plan(512);self.assertEqual(c.validate_response(obj,p)["prompt_tokens"],400)
        self.assertRaises(ValueError,c.validate_response,dict(obj,prompt_eval_count=500),p);self.assertRaises(ValueError,c.validate_response,dict(obj,eval_count=65),p)
        profile=self.profile();self.assertEqual(profile["context_limit"],512);self.assertEqual(profile["reserved_output_tokens"],64);self.assertEqual(profile["adaptive_plan_sha256"],c.digest(p));self.assertFalse(profile["owner_profiled_policy_approved"])
    def test_next_rung_requires_authority_and_measured_margin(self):
        p=self.profile();current=dict(self.sample(2.1,4,5),pressure="NORMAL");m={"ram_gb":.3,"commit_gb":.3,"vram_gb":.3}
        self.assertEqual(c.adaptive_next_plan(p,current,m,[],verify_owner=lambda _:False)["status"],"WAIT_PROFILE")
        r=c.adaptive_next_plan(p,current,m,[],verify_owner=lambda _:True);self.assertEqual(r["status"],"NEXT_RUNG_CANDIDATE");self.assertEqual(r["plan"]["context_limit"],1024);self.assertFalse(r["dispatch_authorized"])
        self.assertEqual(c.adaptive_next_plan(p,dict(current,pressure="CRITICAL"),m,[],verify_owner=lambda _:True)["status"],"WAIT_RESOURCE")
        self.assertEqual(c.adaptive_next_plan(p,current,m,[{"id":"a","ram_gb":2,"commit_gb":0,"vram_gb":5}],verify_owner=lambda _:True)["status"],"WAIT_RESOURCE")
    def test_profile_mutation_rejected(self):
        p=self.profile();current=dict(self.sample(2.1,4,5),pressure="NORMAL");m={"ram_gb":.3,"commit_gb":.3,"vram_gb":.3}
        def mutation(q):q["incremental_ram_gb"]=0;return True
        self.assertEqual(c.adaptive_next_plan(p,current,m,[],verify_owner=mutation)["status"],"WAIT_PROFILE")

if __name__=="__main__":unittest.main()
