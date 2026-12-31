import os
import unittest
import tempfile
from pathlib import Path
from unittest import mock
import ollama_lifecycle as lc
from ollama_lifecycle import OllamaLifecycle

class Process:
 def __init__(self,pid=8123):self.pid=pid;self.returncode=None
 def poll(self):return self.returncode

class LifecycleTests(unittest.TestCase):
 def setUp(self):
  self.snap={"owner":"S-1-TEST","processes":[],"connections":[]}
  self.online=False;self.models=[];self.free=True;self.quiesced=True
  self.exe="C:/example/ollama.exe";self.proc=Process()
  self.launch=mock.Mock(side_effect=self.fake_launch);self.stop=mock.Mock(side_effect=self.fake_stop)
  self.controller=OllamaLifecycle(inspect=lambda:self.snap,api=self.api,exe=lambda:self.exe,
                                  launch=self.launch,stop=self.stop,port_free=lambda:self.free)
 def api(self,path):
  if not self.online:return None
  return {"models":self.models} if path=="/api/ps" else {"models":[]}
 def fake_launch(self,exe):
  self.snap["processes"]=[{"pid":self.proc.pid,"parent":os.getpid(),"name":"ollama.exe","exe":exe,"created":"T1","owner":self.snap["owner"]}]
  self.snap["connections"]=[{"state":"Listen","local":"127.0.0.1","pid":self.proc.pid}]
  self.online=True;self.free=False
  return self.proc
 def fake_stop(self,process,identity):
  self.assertIs(process,self.proc);self.assertEqual(identity["created"],"T1")
  self.proc.returncode=0;self.snap["processes"]=[];self.snap["connections"]=[];self.online=False;self.free=True
  return True
 def action(self,action):
  token=self.controller.status(quiesced=self.quiesced,authorize=True)["operator_nonce"]
  return self.controller.control(action,token,lambda:self.quiesced)
 def test_tray_never_adopted(self):
  self.snap["processes"]=[{"name":"ollama app.exe","pid":3},{"name":"ollama.exe","pid":9}]
  self.snap["connections"]=[{"state":"Listen","local":"127.0.0.1","pid":9}]
  self.online=True;self.free=False
  state=self.controller.status(True);self.assertFalse(state["owned"]);self.assertFalse(state["can_start"]);self.assertFalse(state["can_stop"])
  self.assertEqual(self.action("stop")["status"],"blocked");self.stop.assert_not_called()
 def test_own_start_and_graceful_stop(self):
  self.assertEqual(self.action("start")["action"],"started")
  self.assertTrue(self.controller.status(True)["owned"])
  self.assertEqual(self.action("stop")["action"],"stopped")
  self.assertFalse(self.controller.status(True)["online"])
 def test_busy_or_unpaused_blocks_stop(self):
  self.action("start");self.models=[{"name":"m"}]
  self.assertEqual(self.action("stop")["status"],"blocked")
  self.models=[];self.quiesced=False
  self.assertEqual(self.action("stop")["status"],"blocked");self.stop.assert_not_called()
 def test_established_connection_blocks_stop(self):
  self.action("start");self.snap["connections"].append({"state":"Established","local":"127.0.0.1","pid":self.proc.pid})
  self.assertEqual(self.action("stop")["status"],"blocked");self.stop.assert_not_called()
 def test_alias_reused_pid_denied(self):
  self.action("start");self.snap["processes"][0]=dict(self.snap["processes"][0],created="DIFFERENT")
  self.assertEqual(self.action("stop")["status"],"blocked");self.stop.assert_not_called()
 def test_port_busy_blocks_start(self):
  self.free=False
  self.assertEqual(self.action("start")["status"],"blocked");self.launch.assert_not_called()
 def test_nonce_one_time_and_action_allowlist(self):
  token=self.controller.status(True,True)["operator_nonce"]
  with self.assertRaises(PermissionError):self.controller.control("kill-any",token,lambda:True)
  with self.assertRaises(PermissionError):self.controller.control("start",token,lambda:True)
  self.launch.assert_not_called()
 def test_unknown_state_fails_closed(self):
  self.controller.inspect=mock.Mock(side_effect=RuntimeError())
  d=self.controller.status(True);self.assertFalse(d["can_start"]);self.assertFalse(d["can_stop"])
 def test_no_forced_stop_fallback(self):
  self.action("start");self.stop.side_effect=None;self.stop.return_value=False
  self.assertEqual(self.action("stop")["status"],"blocked")
  self.assertTrue(self.controller.status(True)["owned"])
 def test_delayed_launch_reconciles_own_handle_no_duplicate(self):
  self.launch.side_effect=lambda exe:self.proc
  pending=self.action("start")
  self.assertEqual(pending["status"],"pending")
  self.assertFalse(self.controller.status(True)["can_start"])
  self.assertEqual(self.action("start")["status"],"blocked")
  self.assertEqual(self.launch.call_count,1)
  self.fake_launch(self.exe) # delayed OS listener/identity observation, same Popen
  self.assertTrue(self.controller.status(True)["owned"])
  self.assertEqual(self.action("stop")["action"],"stopped")
 def test_unconfirmed_deadline_no_second_launch(self):
  self.launch.side_effect=lambda exe:self.proc
  self.assertEqual(self.action("start")["status"],"pending")
  self.controller.launched_at-=40
  d=self.controller.status(True)
  self.assertEqual(d["startup_state"],"UNCONFIRMED");self.assertFalse(d["can_start"])
  self.assertEqual(self.action("start")["status"],"blocked");self.assertEqual(self.launch.call_count,1)
 def test_process_exit_explicit_retry_only_and_restart_unmanaged(self):
  self.launch.side_effect=lambda exe:self.proc
  self.assertEqual(self.action("start")["status"],"pending")
  self.proc.returncode=1
  self.assertTrue(self.controller.status(True)["can_start"])
  self.assertEqual(self.launch.call_count,1)
  self.proc=Process();self.fake_launch(self.exe)
  new=OllamaLifecycle(inspect=lambda:self.snap,api=self.api,exe=lambda:self.exe,launch=self.launch,stop=self.stop,port_free=lambda:self.free)
  self.assertFalse(new.status(True)["owned"]);self.assertFalse(new.status(True)["can_stop"])
 def test_persistent_boot_off_default_and_explicit_on_once(self):
  with tempfile.TemporaryDirectory() as root:
   path=Path(root)/"desired.json";self.controller.state_path=path
   self.assertFalse(self.controller.status(True)["requested"])
   self.assertEqual(self.controller.restore_on_boot(lambda:True,lambda:True)["reason"],"requested_off")
   self.launch.assert_not_called()
   self.controller._save(True)
   new=OllamaLifecycle(inspect=lambda:self.snap,api=self.api,exe=lambda:self.exe,launch=self.launch,stop=self.stop,port_free=lambda:self.free,state_path=path)
   self.assertTrue(new.status(True)["requested"])
   self.assertEqual(new.restore_on_boot(lambda:True,lambda:True)["action"],"started")
   self.assertEqual(new.restore_on_boot(lambda:True,lambda:True)["reason"],"boot_already_checked")
   self.assertEqual(self.launch.call_count,1)
   token=new.status(True,True)["operator_nonce"]
   self.assertEqual(new.control("stop",token,lambda:True)["action"],"stopped")
   self.assertFalse(new.requested())
 def test_boot_on_deferred_without_resources(self):
  self.controller._save(True)
  result=self.controller.restore_on_boot(lambda:False,lambda:True)
  self.assertEqual(result["status"],"blocked");self.assertTrue(self.controller.requested());self.launch.assert_not_called()
 def test_invalid_request_fails_closed_and_off_never_adopts(self):
  with tempfile.TemporaryDirectory() as root:
   self.controller.state_path=Path(root)/"desired.json";self.controller.state_path.write_text('{"schema":1,"requested":"yes"}')
   self.assertFalse(self.controller.requested())
   self.assertEqual(self.controller.restore_on_boot(lambda:True,lambda:True)["reason"],"requested_off")
   self.launch.assert_not_called()
 def test_explicit_stop_request_persists_when_busy_without_forcing(self):
  self.action("start");self.models=[{"name":"m"}]
  self.assertEqual(self.action("stop")["status"],"blocked")
  self.assertFalse(self.controller.requested());self.assertTrue(self.controller.status(True)["online"]);self.stop.assert_not_called()
class PersistentLifecycleTests(unittest.TestCase):
 api=LifecycleTests.api
 action=LifecycleTests.action
 fake_stop=LifecycleTests.fake_stop
 def setUp(self):
  LifecycleTests.setUp(self);self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
  self.journal=Path(self.temp.name)/"journal.json";self.host={"pid":os.getpid(),"created":"host-time","session":3,"owner":self.snap["owner"],"boot":"boot-one"}
  self.other=dict(self.host,pid=987654,created="new-host");self.opened=mock.Mock(side_effect=lambda pid:self.proc);self.recovery_stop=mock.Mock(side_effect=self.fake_stop)
  self.proc.close=mock.Mock();self.digest="a"*64
  self.controller=self.make()
 def make(self,host=None,gone=lambda pid:True,hash_value=None):
  host=self.host if host is None else host
  return OllamaLifecycle(inspect=lambda:self.snap,api=self.api,exe=lambda:self.exe,launch=self.launch,stop=self.stop,port_free=lambda:self.free,journal_path=self.journal,host_identity=lambda:host,pid_gone=gone,hash_exe=lambda p:self.digest if hash_value is None else hash_value,open_process=self.opened,stop_recovered=self.recovery_stop)
 def fake_launch(self,exe):
  p=LifecycleTests.fake_launch(self,exe);self.snap["processes"][0].update(session=3,serve=True);return p
 # Keep the inherited compatibility suite separate; the journal adds exact host prerequisites.
 def test_persisted_exact_reconnect_no_duplicate(self):
  self.assertEqual(self.action("start")["action"],"started");j=lc._journal_read(self.journal);self.assertEqual(j["phase"],"SEALED")
  new=self.make(self.other);new._save(True);self.assertEqual(new.restore_on_boot(lambda:True,lambda:True)["action"],"reconciled")
  self.assertTrue(new.status(True)["owned"]);self.assertEqual(self.launch.call_count,1);self.assertEqual(lc._journal_read(self.journal)["controller"],self.other)
  nonce=new.status(True,True)["operator_nonce"];self.assertEqual(new.control("stop",nonce,lambda:True)["action"],"stopped");self.recovery_stop.assert_called_once();self.assertEqual(lc._journal_read(self.journal)["phase"],"RETIRED")
 def test_journal_missing_unsealed_or_foreign_process_not_adopted(self):
  self.fake_launch(self.exe);new=self.make(self.other);self.assertFalse(new.status(True)["owned"]);self.opened.assert_not_called()
  self.snap["processes"]=[];self.snap["connections"]=[];self.online=False;self.free=True
  self.launch.side_effect=lambda exe:self.proc;self.assertEqual(self.action("start")["status"],"pending");self.fake_launch(self.exe)
  new=self.make(self.other);self.assertFalse(new.status(True)["owned"]);self.opened.assert_not_called()
 def test_journal_fresh_identity_hash_and_old_controller_must_match(self):
  self.action("start")
  for changed in ({"created":"reused"},{"session":4},{"serve":False},{"owner":"other"}):
   original=dict(self.snap["processes"][0]);self.snap["processes"][0].update(changed)
   self.assertFalse(self.make(self.other).status(True)["owned"]);self.snap["processes"][0]=original
  self.assertFalse(self.make(self.other,gone=lambda pid:False).status(True)["owned"])
  self.assertFalse(self.make(self.other,hash_value="b"*64).status(True)["owned"])
  self.assertFalse(self.make(dict(self.other,boot="boot-two")).status(True)["owned"]);self.opened.assert_not_called()
 def test_journal_tampered_and_controller_live_denied(self):
  self.action("start");j=lc._journal_read(self.journal);j["controller"]["pid"]=123;self.journal.write_text(__import__("json").dumps(j))
  new=self.make(self.other);self.assertFalse(new.status(True)["owned"]);self.assertFalse(new.status(True)["can_start"]);self.opened.assert_not_called()
 def test_restart_on_new_boot_empty_port_start_once(self):
  self.action("start");self.proc.returncode=0;self.snap["processes"]=[];self.snap["connections"]=[];self.online=False;self.free=True
  # New boot may have PID recycled; no existing listener/process is mandatory.
  self.host=dict(self.host,boot="boot-two",created="new-boot-host");self.proc=Process(9876);self.proc.close=mock.Mock();new=self.make();new._save(True)
  self.assertEqual(new.restore_on_boot(lambda:True,lambda:True)["action"],"started");self.assertEqual(self.launch.call_count,2)
if __name__=="__main__":unittest.main(verbosity=2)
