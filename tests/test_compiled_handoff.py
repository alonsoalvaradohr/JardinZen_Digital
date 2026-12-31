import hashlib
from pathlib import Path
import tempfile
import unittest

import brujula_state as state


class CompiledHandoff(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.file = self.root / "evidence.txt"
        self.file.write_bytes(b"verified")
        self.sha = hashlib.sha256(b"verified").hexdigest()
        db = self.root / "state.db"
        self.run_id = state.create_run("JZ", str(self.root), db_path=db)["run_id"]
        self.save = lambda refs: state.save_governed_pause_and_handoff(
            self.run_id, from_provider="A", to_provider="B", reason="quota",
            status="HANDOFF_REASSIGNED", completed_effects=["done"],
            shared_context_refs={"verified_files": refs}, db_path=db)
        self.read = lambda: state.read_compiled_handoff(self.run_id, db)
        self.pause = lambda: state.save_governed_pause_and_handoff(
            self.run_id, reason="quota", from_provider="B", db_path=db)
        self.page = self.root / "docs/wiki/handoffs" / (self.run_id + ".md")

    def test_provider_change_and_one_step_resume(self):
        self.save({self.file.name: self.sha})
        data = self.read()
        self.assertEqual((data["from_provider"], data["to_provider"]), ("A", "B"))
        self.assertEqual(data["completed_effects"], ["done"])
        text = self.page.read_text()
        self.assertLessEqual(len(text.splitlines()), 30)
        self.assertIn("DATOS DE CONTEXTO", text)
        self.assertIn(self.sha, text)
        self.assertIn(self.page.name, self.page.with_name("index.md").read_text())
        self.file.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            self.read()

    def test_invalid_provenance(self):
        for refs in ({"missing": self.sha}, {self.file.name: "0" * 64}, {"../outside": self.sha}):
            with self.assertRaises(ValueError):
                self.save(refs)
            self.assertFalse(self.page.exists())

    def test_modified_context(self):
        self.save({})
        self.page.write_bytes(b"forged")
        with self.assertRaises(ValueError):
            self.read()

    def test_quota_pause_preserves_completed_effects(self):
        self.save({self.file.name: self.sha})
        self.pause()
        data = self.read()
        self.assertEqual(data["state"], "WAIT_QUOTA")
        self.assertEqual(data["from_provider"], "B")
        self.assertIsNone(data["to_provider"])
        self.assertEqual(data["completed_effects"], ["done"])
        self.assertEqual(data["verified_files"], {self.file.name: self.sha})
        self.assertEqual(self.page.with_name("index.md").read_text().count(self.page.name), 1)
