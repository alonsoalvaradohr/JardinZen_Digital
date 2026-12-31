import unittest
from unittest.mock import Mock
from codex_quota import parse_limits,query_limits
from quota_status import QuotaCache

class CodexQuotaTests(unittest.TestCase):
    def test_exact_bucket_and_windows(self):
        result={"rateLimits":{"limitId":"other"},"rateLimitsByLimitId":{"codex":{"limitId":"codex","primary":{"usedPercent":97,"windowDurationMins":300,"resetsAt":1784550000},"secondary":{"usedPercent":20,"windowDurationMins":10080,"resetsAt":1784600000}}}}
        data=parse_limits(result);self.assertAlmostEqual(data["short"]["remaining_fraction"],.03);self.assertEqual(data["weekly"]["remaining_fraction"],.8);self.assertTrue(data["short"]["reset_at"].endswith("+00:00"))
    def test_missing_week_not_synthesized(self):
        data=parse_limits({"rateLimits":{"limitId":"codex","primary":{"usedPercent":10,"windowDurationMins":300,"resetsAt":None},"secondary":None}})
        self.assertNotIn("weekly",data);self.assertIsNone(data["short"]["reset_at"])
    def test_no_non_codex_and_invalid_percentage(self):
        with self.assertRaises(ValueError):parse_limits({"rateLimits":{"limitId":"other","primary":{"usedPercent":5,"windowDurationMins":300}}})
        with self.assertRaises(ValueError):parse_limits({"rateLimits":{"limitId":"codex","primary":{"usedPercent":101,"windowDurationMins":300}}})
    def test_low_ram_before_launch(self):
        from unittest.mock import patch
        with patch("codex_quota._binary",return_value=None) as binary:
            with self.assertRaisesRegex(RuntimeError,"binary unavailable"):query_limits(memory=lambda:{"free_gb":.5})
            binary.assert_called_once()
    def test_cache_independent_no_inference(self):
        c=Mock(return_value={"short":{"remaining_fraction":.03}});a=Mock(side_effect=RuntimeError())
        cache=QuotaCache(query=a,memory=lambda:{"free_gb":1.2},codex_query=c)
        self.assertIsNone(cache.status()["codex_windows"]);out=cache.status(True);self.assertEqual(out["codex_windows"]["short"]["remaining_fraction"],.03);self.assertIsNone(out["groups"]);cache.status(True);c.assert_called_once()
if __name__=="__main__":unittest.main()
