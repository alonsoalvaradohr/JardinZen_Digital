import json,threading,tempfile,unittest,time
from pathlib import Path
from unittest import mock
from ollama_model_control import LocalModelControl
from quota_status import QuotaCache,parse_usage

class ModelTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
  self.server=mock.Mock();self.server.lock=threading.RLock();self.server.identity={"pid":1,"created":"t"}
  self.server.status.return_value={"owned":True};self.server.inspect.return_value={"connections":[]};self.server._owned.return_value=True
  self.rm=mock.Mock()
  self.rm.snapshot.return_value={"memory":{"free_gb":4},"gpu":{"vram_free_mb":7000},"concurrency":{"budgets":{"local_llm":{"max_vram_mb":6144}}},"pressure_mode":"NORMAL","workload":{},"power":{"power_source":"AC"}}
  self.rm.measure_memory.return_value={"free_gb":4};self.rm.reserve_task_atomic.return_value={"admitted":True}
  self.loaded=[];self.quiesced=True
  self.post=mock.Mock(side_effect=self.fake_post)
  self.controller=LocalModelControl(Path(self.tmp.name)/"request.json",self.server,self.api,self.post,lambda:self.rm)
 def api(self,path):
  return {"models":[{"name":"small","size":1024**3}]} if path=="/api/tags" else {"models":[{"name":m} for m in self.loaded]}
 def fake_post(self,path,body,timeout=30):
  if path=="/api/show":return {"capabilities":["completion"]}
  self.loaded=[body["model"]] if body["keep_alive"] else []
  return {"done":True}
 def action(self,on,model="small"):
  token=self.controller.status(authorize=True,quiesced=self.quiesced)["operator_nonce"]
  return self.controller.control(on,model,token,lambda _reservation=None:self.quiesced)
 def test_default_off_persistent_low_ram(self):
  self.assertFalse(self.controller.status()["requested"]);self.rm.snapshot.return_value["memory"]["free_gb"]=1.1
  self.assertEqual(self.action(True)["status"],"ok")
  self.assertTrue(self.controller.status()["requested"]);self.assertTrue(self.controller.status()["effective"])
  self.assertTrue((Path(self.tmp.name)/"request.json").exists())
  self.assertTrue(any(c.args[0]=="/api/generate" for c in self.post.call_args_list))
 def test_own_load_and_unload(self):
  self.assertTrue(self.action(True)["effective"]);self.assertTrue(self.controller.status()["effective"])
  self.assertFalse(self.action(False)["effective"]);self.assertEqual(self.loaded,[])
  self.assertEqual(self.rm.reserve_task_atomic.call_count,2);self.assertEqual(self.rm.release_active_task.call_count,2)
 def test_unknown_model_and_unowned_server(self):
  self.assertEqual(self.action(True,"unknown")["status"],"blocked");self.post.assert_not_called()
  self.server._owned.return_value=False
  self.assertEqual(self.action(True)["status"],"blocked");self.post.assert_not_called()
 def test_unowned_resident_never_unloaded(self):
  self.loaded=["small"];self.assertEqual(self.action(False)["status"],"blocked");self.post.assert_not_called()
 def test_quiesce_busy_and_reservation_denied(self):
  self.quiesced=False;self.assertEqual(self.action(True)["status"],"blocked");self.post.assert_not_called()
  self.quiesced=True;self.rm.reserve_task_atomic.return_value={"admitted":False,"reason":"busy"}
  self.assertEqual(self.action(True)["status"],"blocked");self.assertFalse(any(c.args[0]=="/api/generate" for c in self.post.call_args_list))
 def test_nonce_one_time(self):
  token=self.controller.status(authorize=True)["operator_nonce"]
  self.controller.control(True,"small",token,lambda _reservation=None:False)
  with self.assertRaises(PermissionError):self.controller.control(True,"small",token,lambda _reservation=None:True)
 def test_restart_persists_requested_not_ownership(self):
  self.action(True)
  new=LocalModelControl(self.controller.path,self.server,self.api,self.post,lambda:self.rm)
  self.assertTrue(new.status()["requested"]);self.assertIsNone(new.owned_model)
  token=new.status(authorize=True)["operator_nonce"]
  self.assertEqual(new.control(False,"small",token,lambda _reservation=None:True)["status"],"blocked")
  self.assertEqual(self.loaded,["small"])

class QuotaTests(unittest.TestCase):
 def test_fraction_validation(self):
  raw=json.dumps({"status":"SUCCESS","command":{"data":{"groups":[{"name":"Gemini Models","buckets":[{"window":"5h","remaining_fraction":.96},{"window":"weekly","remaining_fraction":.98}]}]}}})
  q=parse_usage(raw);self.assertEqual(q["gemini"]["short"]["remaining_fraction"],.96)
 def test_cache_on_demand_no_repeated_query(self):
  query=mock.Mock(return_value={"gemini":{"short":{"remaining_fraction":.9}}})
  cache=QuotaCache(query=query,memory=lambda:{"free_gb":1.2})
  self.assertIsNone(cache.status()["groups"]);query.assert_not_called()
  self.assertIsNotNone(cache.status(True)["groups"]);cache.status(True);query.assert_called_once()
 def test_low_ram_telemetry_only(self):
  query=mock.Mock();cache=QuotaCache(query=query,memory=lambda:{"free_gb":.6})
  self.assertIs(cache.status(True)["groups"],query.return_value);query.assert_called_once()
if __name__=="__main__":unittest.main(verbosity=2)
