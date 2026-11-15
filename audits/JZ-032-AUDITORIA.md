# Auditoría de Cierre — JZ-032
**Fecha:** 2026-11-15T11:58:00-06:00
**Ticket:** JZ-032 (P0) — Cimentación Ontológica de Árboles Reales, Contratos MCP BRÚJULA e Invariantes Inter-Base
**Protocolo:** BRÚJULA (`skills/brujula-local-agent/SKILL.md`) & Gobernanza CRAIA

---

## 1. Alcance y Diagnóstico Previo vs. Resultado Alcanzado

| Dimensión | Falencia Previa (Diagnóstico) | Resultado Verificado JZ-032 |
|---|---|---|
| **1. Clasificación Contextual (`jardinero.py`)** | `get_contextual_proposal` solo leía `index.sqlite3` (`docs`), ignorando los 14 árboles Git y 61 módulos de `inventario.sqlite3` y penalizando su confianza a $\le 0.80$. | Conexión ontológica de solo lectura (`mode=ro`) a `projects`, `project_modules` y `project_candidates` de `inventario.sqlite3`. Detección de coincidencia de árbol (`has_tree_match`) sin penalización artificial. |
| **2. Contrato MCP `transplant_maceta` (`mcp_server.py`)** | Invocaba `jardinero.load_runtime`, `load_config` y `approve_decision` que no existían en `jardinero.py` (rotura con `AttributeError`). | Contrato formalizado en `jardinero.py` (`load_runtime`, `load_config`, `approve_decision`), delegando limpiamente al pipeline transaccional de `update_decision_action(..., action='approve')`. |
| **3. Contrato MCP `get_entity` (`mcp_server.py`)** | Ignoraba árboles Git, módulos y arbustos salvo aristas en `edges`, y `brain.project_entities` estaba vacía (0 filas). | `handle_get_entity` resuelve entidades `tree:`, `module:`, `shrub:` y `doc:` por ID canónico o por ruta física, integrando metadatos de `inventario.sqlite3` y poblando 111 entidades en `brain.project_entities`. |
| **4. Integridad Post-Trasplante (`approve`)** | `update_decision_action` ignoraba destino personalizado y no sincronizaba `inventario.sqlite3` ni `brain.sqlite3`. | Destino validado con `child_of(..., garden_root)`, activación de embeddings si el modelo está disponible, y sincronización incremental post-movimiento y post-undo (`sync_post_move`) en `inventario` y `brain`. |
| **5. Higiene Determinista de Contratos (`brujula_hygiene.py`)** | Solo verificaba sintaxis (`compile`) sin inspección de contratos inter-módulo. | Incorporada regla AST determinista `check_python_contracts` que audita llamadas cruzadas e imports entre módulos, detectando 0 contratos rotos en el repo. |

---

## 2. Evidencia de Pruebas Unitarias y de Contrato

- **Suite Aislada Creada:** `tests/test_jz032_contracts.py` (ejecutada sobre temporales `tempfile.mkdtemp()`, sin tocar producción):
  - `test_a_contextual_proposal_with_inventario_trees`: PASS (catálogo de proyectos y módulos leído en `mode=ro`, árbol reconocido).
  - `test_b_transplant_maceta_end_to_end_and_undo`: PASS (trasplante atómico, validación SHA-256 pre/post y reversión íntegra con `undo`).
  - `test_c_get_entity_resolution_and_project_entities`: PASS (111 entidades sincronizadas, resolución de árbol, módulo, arbusto y documento por ID y por ruta).
  - `test_d_ast_contract_checker_in_brujula_hygiene`: PASS (detección estática de métodos o funciones inexistentes entre módulos Python).
- **Ejecución de Suites:**
  - `python -m unittest tests/test_jz032_contracts.py`: 4 tests, OK (10.87s).
  - `python -m unittest tests.test_jz028_brujula tests.test_jz027_macetero tests.test_governance`: 14 tests, OK (39.29s).
  - `python brujula_hygiene.py --check`: OK (0 sin clasificar, 0 duplicados, 0 links rotos, 0 errores sintaxis, 0 contratos rotos).

---

## 3. Seguridad e Invariantes CRAIA / AGENTS.md

- **Snapshot de Seguridad:** Creado respaldo preventivo de `index.sqlite3`, `propuestas.sqlite3` y `brain.sqlite3` en `%LOCALAPPDATA%\JardinZen\backups\jz032_pre_20261115_114020`.
- **Privacidad Local:** Cero llamadas remotas; Ollama opera estrictamente en `127.0.0.1:11434`.
- **Determinismo Estático:** Sin invocación de LLMs en ganchos ni en el validador de higiene.
