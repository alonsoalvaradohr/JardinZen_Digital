import ctypes,json,os,queue,signal,subprocess,sys,threading,time,unittest,tempfile
from pathlib import Path
import ollama_lifecycle as lc

CHILD='''import signal,time
done=False
def caught(*args):
 global done
 done=True
signal.signal(signal.SIGINT,caught)
print("READY",flush=True)
end=time.monotonic()+10
while not done and time.monotonic()<end:time.sleep(.05)
print("SIGNAL" if done else "SELF_TIMEOUT",flush=True)
'''
SIGNAL='''import ctypes,os,sys,json,time
pid=int(sys.argv[1]);k=ctypes.windll.kernel32
k.FreeConsole()
if not k.AttachConsole(pid):raise SystemExit(2)
try:
 a=(ctypes.c_ulong*32)();n=k.GetConsoleProcessList(a,32)
 if n!=2 or set(a[:n])!={pid,os.getpid()}:raise SystemExit(3)
 if not k.SetConsoleCtrlHandler(None,True) or not k.GenerateConsoleCtrlEvent(0,0):raise SystemExit(4)
 time.sleep(.25)
 print(json.dumps({"console_members":n,"signal":"CTRL_C"}),flush=True)
finally:k.FreeConsole()
'''

@unittest.skipUnless(os.name=="nt","Windows native console only")
class WindowsNativeLifecycleTests(unittest.TestCase):
 def test_observation_handle_and_private_console_fixture(self):
  si=subprocess.STARTUPINFO();si.dwFlags|=subprocess.STARTF_USESHOWWINDOW;si.wShowWindow=0
  p=subprocess.Popen([sys.executable,"-B","-c",CHILD],stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,creationflags=subprocess.CREATE_NEW_CONSOLE,startupinfo=si)
  handle=None
  try:
   messages=queue.Queue()
   def read():
    for line in p.stdout:messages.put(line.strip())
   threading.Thread(target=read,daemon=True).start()
   self.assertEqual(messages.get(timeout=4),"READY")
   handle=lc._ObservedProcess(p.pid);self.assertIsNone(handle.poll())
   result=subprocess.run([sys.executable,"-B","-c",SIGNAL,str(p.pid)],capture_output=True,text=True,timeout=5,creationflags=subprocess.CREATE_NO_WINDOW)
   self.assertEqual(result.returncode,0)
   self.assertEqual(json.loads(result.stdout),{"console_members":2,"signal":"CTRL_C"})
   self.assertEqual(messages.get(timeout=4),"SIGNAL")
   self.assertEqual(handle.wait(4),0);self.assertEqual(p.wait(timeout=4),0);self.assertEqual(handle.poll(),0)
  finally:
   # Fixture exits itself in <=10s if signaling fails. Never terminate a process.
   if handle is not None:handle.close()
   p.wait(timeout=12)
   p.stdout.close()

 def test_native_journal_lock_across_processes(self):
  with tempfile.TemporaryDirectory() as temp:
   path=Path(temp)/"journal.json"
   src='import pathlib,sys,ollama_lifecycle as l; p=pathlib.Path(sys.argv[1]); exec("with l._journal_lock(p): print(\\"LOCKED\\")")'
   args=[sys.executable,"-B","-c",src,str(path)]
   with lc._journal_lock(path):
    result=subprocess.run(args,capture_output=True,text=True,timeout=4,creationflags=subprocess.CREATE_NO_WINDOW)
    self.assertNotEqual(result.returncode,0);self.assertNotIn("LOCKED",result.stdout)
   result=subprocess.run(args,capture_output=True,text=True,timeout=4,creationflags=subprocess.CREATE_NO_WINDOW)
   self.assertEqual(result.returncode,0);self.assertIn("LOCKED",result.stdout)
if __name__=="__main__":unittest.main()
