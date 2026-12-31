import ast
from pathlib import Path
import re
import unittest


RAM = re.compile(r'(?<![a-z])ram\b|(?<![a-z])ram_|free_gb|available_memory|free_memory|memory\.available|availphys|memoria_libre', re.I)
FLOOR = re.compile(r'(?<![a-z])(?:min|minimum|threshold|floor|critical|pressure|preflight|guard|limit)(?![a-z])', re.I)


def violations(source):
    tree = ast.parse(source)
    aliases = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value:
            value = node.value
            if isinstance(value, ast.Call) and value.args and isinstance(value.func, ast.Attribute) and value.func.attr == "get":
                value = value.args[0]
            if isinstance(value, (ast.Constant, ast.Subscript, ast.Attribute, ast.Name)) and RAM.search(ast.unparse(value)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                aliases.update(t.id for t in targets if isinstance(t, ast.Name))
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id.isupper() and RAM.search(node.id) and FLOOR.search(node.id):
            yield node.lineno
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and re.search(
                r'BLOQUEADO\s*\(<\s*\d|RAM\s*(?:libre\s*)?[<>]=?\s*\d', node.value, re.I):
            yield node.lineno
        if isinstance(node, ast.Compare) and any(isinstance(op, (ast.Lt, ast.LtE, ast.Gt, ast.GtE)) for op in node.ops):
            expr = ast.unparse(node)
            if RAM.search(expr) or any(isinstance(n, ast.Name) and n.id in aliases for n in ast.walk(node)):
                yield node.lineno


class NoRamFloor(unittest.TestCase):
    def test_all_production_python(self):
        root = Path(__file__).resolve().parents[1]
        files = [p for p in root.rglob('*.py') if 'tests' not in p.relative_to(root).parts]
        self.assertTrue(files)
        self.assertEqual([(str(p.relative_to(root)), line) for p in files
                          for line in violations(p.read_text(encoding='utf-8-sig'))], [])

    def test_forbidden_examples(self):
        for snippet in ('MIN_RAM_FOR_L1_OLLAMA_GB=2.6', 'PREFLIGHT_RAM_GIB=2',
                        'RAM_PRESSURE_ENTER_GB=3', 'MIN_FREE_RAM_FOR_LOCAL_LLM_GB=1',
                        '"BLOQUEADO (<2.6 GB)"', 'free=s.get("free_gb")\nif free < 1: exit()'):
            self.assertTrue(list(violations(snippet)), snippet)
