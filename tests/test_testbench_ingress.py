import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from testbench_ingress import BenchmarkIngress, FIXTURE_ID

class IngressTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.ingress=BenchmarkIngress(Path(temp.name)/"JardinZen_Digital")
        self.ingress._run=Mock(return_value=({"status":"ok"},200))

    def test_bad_shape_and_missing_capability(self):
        self.assertEqual(self.ingress.submit({"fixture_id":"other","path":"C:/"},"x")[1],400)
        self.assertEqual(self.ingress.submit({"fixture_id":FIXTURE_ID},None)[1],403)
        self.ingress._run.assert_not_called()

    def test_once_only_capability(self):
        data,code=self.ingress.issue();self.assertEqual(code,200)
        token=data["capability"]
        self.assertEqual(self.ingress.submit({"fixture_id":FIXTURE_ID},"wrong")[1],403)
        self.assertEqual(self.ingress.submit({"fixture_id":FIXTURE_ID},token)[1],200)
        self.assertEqual(self.ingress.submit({"fixture_id":FIXTURE_ID},token)[1],403)
        self.ingress._run.assert_called_once_with()

    def test_expired_and_busy(self):
        data,_=self.ingress.issue();self.ingress._expires=0
        self.assertEqual(self.ingress.submit({"fixture_id":FIXTURE_ID},data["capability"])[1],403)
        self.ingress._running=True
        self.assertEqual(self.ingress.issue()[1],409)
        self.ingress._run.assert_not_called()

    def test_invalid_hash_prevents_subprocess(self):
        self.ingress._run=BenchmarkIngress._run.__get__(self.ingress)
        self.ingress.root.mkdir(parents=True)
        (self.ingress.root/"testbench.py").write_text("unsafe")
        (self.ingress.root/"fixture_manifest.json").write_text("{}")
        data,_=self.ingress.issue()
        with patch("testbench_ingress.subprocess.run") as run:
            self.assertEqual(self.ingress.submit({"fixture_id":FIXTURE_ID},data["capability"])[1],503)
            run.assert_not_called()
