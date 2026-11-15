#!/usr/bin/env python3
"""
Pruebas de regresión y validación para el Grafo Simbólico Multi-lenguaje y RepoMap (JZ-038 · F2).
BRÚJULA: Verificación determinista (Zero-LLM), cobertura de parsers estáticos,
resolución de dependencias relativas, Personalized PageRank e integración con MCP.
"""
import ast
import json
import os
import sqlite3
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import grafo_simbolico
import mcp_server


class TestSymbolicGraphParsers(unittest.TestCase):
    """Pruebas unitarias de parsers estáticos multi-lenguaje."""

    def test_python_ast_parser(self):
        code = '''
import os
from sys import path, argv
from .submodule import helper

class TestRunner:
    def __init__(self):
        pass

    async def execute_task(self, name):
        return True

def top_level_func():
    pass
'''
        symbols, imports = grafo_simbolico.parse_python_symbols_and_imports(code)
        sym_names = [s["symbol_name"] for s in symbols]
        self.assertIn("TestRunner", sym_names)
        self.assertIn("execute_task", sym_names)
        self.assertIn("top_level_func", sym_names)

        # Verificar imports
        self.assertIn("os", imports)
        self.assertIn("sys", imports)
        self.assertIn(".submodule", imports)

    def test_cpp_arduino_parser(self):
        code = '''
#include <Arduino.h>
#include "calibration_hal.h"
#include "../protocol/shared_protocol.h"

#define MAX_BUFFER_SIZE 1024
#define CALIBRATION_Z_AXIS 42

struct CalibProfile {
    int id;
};

class MotorController {
public:
    void stepMotor(int steps);
};

void setZAxisZero() {
    // zero out Z
}
'''
        symbols, includes = grafo_simbolico.parse_cpp_symbols_and_includes(code)
        sym_names = [s["symbol_name"] for s in symbols]
        self.assertIn("MAX_BUFFER_SIZE", sym_names)
        self.assertIn("CALIBRATION_Z_AXIS", sym_names)
        self.assertIn("CalibProfile", sym_names)
        self.assertIn("MotorController", sym_names)
        self.assertIn("setZAxisZero", sym_names)

        self.assertIn("Arduino.h", includes)
        self.assertIn("calibration_hal.h", includes)
        self.assertIn("../protocol/shared_protocol.h", includes)

    def test_ts_js_parser(self):
        code = '''import { useState, useEffect } from "react";
import { CalibService } from "./services/calib.service";
import config from "../config";

export interface SystemConfig {
    host: string;
}

export type AxisType = 'X' | 'Y' | 'Z';

export enum StateEnum {
    IDLE,
    RUNNING
}

export class EngineController {
    run() {}
}

export function startCalibration() {
    return true;
}

export const API_TIMEOUT = 5000;
'''
        symbols, imports = grafo_simbolico.parse_ts_js_symbols_and_imports(code)
        sym_names = [s["symbol_name"] for s in symbols]
        self.assertIn("SystemConfig", sym_names)
        self.assertIn("AxisType", sym_names)
        self.assertIn("StateEnum", sym_names)
        self.assertIn("EngineController", sym_names)
        self.assertIn("startCalibration", sym_names)
        self.assertIn("API_TIMEOUT", sym_names)

        self.assertIn("react", imports)
        self.assertIn("./services/calib.service", imports)
        self.assertIn("../config", imports)

    def test_markdown_links_parser(self):
        content = '''
# Documentación del Proyecto

Consulte la [Guía de Arquitectura](docs/architecture.md) y los [Requisitos](../spec/requirements.md).
Consulte también el enlace wiki [[design_notes]].
Ignorar enlaces web: [Google](https://google.com) y anclas [#seccion].
'''
        links = grafo_simbolico.parse_markdown_links(content)
        self.assertIn("docs/architecture.md", links)
        self.assertIn("../spec/requirements.md", links)
        self.assertIn("design_notes", links)
        self.assertNotIn("https://google.com", links)


class TestPersonalizedPageRank(unittest.TestCase):
    """Prueba del algoritmo Personalized PageRank sobre un grafo en memoria."""

    def setUp(self):
        self.con = sqlite3.connect(":memory:")
        self.con.row_factory = sqlite3.Row
        cur = self.con.cursor()
        cur.executescript('''
            CREATE TABLE documents (
                id INTEGER PRIMARY KEY,
                path TEXT,
                name TEXT,
                extension TEXT,
                state TEXT,
                project_path TEXT
            );
            CREATE TABLE edges (
                id INTEGER PRIMARY KEY,
                source TEXT,
                target TEXT,
                relation TEXT,
                weight REAL,
                state TEXT,
                method TEXT,
                metadata TEXT,
                created_at TEXT
            );
            CREATE TABLE code_symbols (
                id INTEGER PRIMARY KEY,
                doc_id INTEGER,
                project_path TEXT,
                symbol_name TEXT,
                kind TEXT,
                line_start INTEGER,
                line_end INTEGER,
                signature TEXT
            );
        ''')
        # Insertar documentos sintéticos
        cur.execute("INSERT INTO documents VALUES (1, 'C:\\repo\\main.py', 'main.py', '.py', 'EXTRACTED', 'C:\\repo')")
        cur.execute("INSERT INTO documents VALUES (2, 'C:\\repo\\calib.py', 'calib.py', '.py', 'EXTRACTED', 'C:\\repo')")
        cur.execute("INSERT INTO documents VALUES (3, 'C:\\repo\\utils.py', 'utils.py', '.py', 'EXTRACTED', 'C:\\repo')")

        # Insertar aristas (main -> calib, calib -> utils)
        cur.execute("INSERT INTO edges VALUES (1, 'doc:1', 'doc:2', 'imports', 1.0, 'FACT', 'static', '{}', '2026-11-15')")
        cur.execute("INSERT INTO edges VALUES (2, 'doc:2', 'doc:3', 'imports', 1.0, 'FACT', 'static', '{}', '2026-11-15')")

        # Insertar símbolos
        cur.execute("INSERT INTO code_symbols VALUES (1, 2, 'C:\\repo', 'calibrate_z_axis', 'function', 10, 20, 'def calibrate_z_axis()')")
        cur.execute("INSERT INTO code_symbols VALUES (2, 3, 'C:\\repo', 'helper_util', 'function', 5, 10, 'def helper_util()')")
        self.con.commit()

    def tearDown(self):
        self.con.close()

    def test_ppr_ranking_with_seed(self):
        # Al sesgar por 'calibrate', calib.py debe rankear en 1er lugar
        import unittest.mock as mock
        with mock.patch("grafo_simbolico.sqlite3.connect", return_value=self.con):
            repomap = grafo_simbolico.compute_repo_map("C:\\repo", query_terms=["calibrate", "z"], top_k=3)
            self.assertEqual(repomap["total_project_nodes"], 3)
            ranked = repomap["ranked_files"]
            self.assertTrue(len(ranked) > 0)
            self.assertEqual(ranked[0]["path"], "C:\\repo\\calib.py")
            # Verificar que incluye símbolos
            self.assertEqual(ranked[0]["key_symbols"][0]["symbol_name"], "calibrate_z_axis")


class TestMCPServerRepoMapIntegration(unittest.TestCase):
    """Prueba de integración de la herramienta get_repo_map en mcp_server.py."""

    def test_tool_declaration_exists(self):
        names = [t["name"] for t in mcp_server.TOOLS]
        self.assertIn("get_repo_map", names)
        tool = next(t for t in mcp_server.TOOLS if t["name"] == "get_repo_map")
        self.assertIn("project_path", tool["inputSchema"]["required"])

    def test_handler_error_on_empty(self):
        res = mcp_server.handle_get_repo_map({"project_path": ""})
        self.assertEqual(res["status"], "error")

    def test_handler_error_on_unauthorized_path(self):
        res = mcp_server.handle_get_repo_map({"project_path": "C:\\Windows\\System32"})
        self.assertEqual(res["status"], "error")
        self.assertIn("denegado", res["error"])


if __name__ == "__main__":
    unittest.main()
