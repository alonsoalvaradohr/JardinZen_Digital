"""Regresión: sintaxis JS del visor debe compilar antes de que navegador lo sirva."""
from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class DashboardScriptSyntaxTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node.js requerido para validar JavaScript inline")
    def test_all_inline_scripts_parse(self):
        html = (ROOT / "visor.html").read_text(encoding="utf-8")
        scripts = re.findall(r"<script>(.*?)</script>", html, flags=re.DOTALL)
        self.assertTrue(scripts, "visor.html debe incluir sus scripts inline")
        with tempfile.TemporaryDirectory(prefix="jz031-js-") as folder:
            for index, source in enumerate(scripts):
                script = Path(folder) / f"inline-{index}.js"
                script.write_text(source, encoding="utf-8")
                result = subprocess.run(
                    ["node", "--check", str(script)], capture_output=True, text=True, check=False
                )
                self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
