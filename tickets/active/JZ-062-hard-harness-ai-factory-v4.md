# JZ-062 — BRÚJULA v4.0: Hard-Harness AI Factory, Ruteador Frugal, Continuidad y Desfragmentación
Fecha: 2026-12-12
Prioridad: P0 · Tipo: Kernel · Estado: M4 autorizado por el propietario el 2027-01-01 (abierto, sin certificación HIL)

La reactivación se limita al controlador y los servicios. No reanudar corridas históricas. Las notas de suspensión de diciembre son antecedentes.
Regla BRÚJULA: 1 tarea = 1 ticket (Propiedad y autoría exclusiva: Alonso Alvarado Hernández)

---

## 1. ENTORNO Y RECURSOS (EN LA MESA)
- Repositorio / Raíz: `E:\alons\Downloads\JardinZen_Digital`
- Rama Git: `main` · Commit base: `1774939`
- Hardware / RAM: RTX 4060 Laptop (8 GB VRAM) · 15.19 GB RAM (~1.8–2.5 GB libres con Fusion 360 activo)
- CLIs gobernados: `agy 1.5.30`, `codex-cli 0.167.0`, `ollama 0.40.22`, `herdr 0.9.5`

## 2. OBSERVACIÓN ACTUAL (LO QUE VEO HOY, CON UN NÚMERO)
1. Secuencia BRÚJULA operaba como *soft harness* (`cryonode_pre_tool_hook.py` con `sys.exit(0)`), permitiendo saltarse etapas o mutar sin auditoría previa.
2. `mcp_server.py` respondía `Content-Length` a clientes NDJSON (`agy`/`codex`), impidiendo iniciar `jardinzen_brujula`.
3. `herdr` no cargaba por `herdr.sock` huérfano + `session.json` con `16` workspaces, `46` paneles y `40` agentes auto-reanudados en `~2.5 GB` de RAM libre.
4. `brain.sqlite3` (`15.47 GB`) contenía `48,112` documentos parásitos (`.gemini`, `.codex`, `worktrees`, `scratch`) y `~/.codex/worktrees` retenía `1,289` MDs duplicados (`12.2 MB`).

## 3. OBJETIVO OBSERVABLE (LO QUE TIENE QUE PASAR)
1. Preflight determinista (`bf preflight`), máquina `S0..S8` en `factory_state.sqlite3`, autorizaciones persistentes dentro del alcance aprobado (`persistent_scope_grants`), continuidad multi-proveedor sin chat (`provider_cooldowns` + paquetes `L1`) y bus multimodal futuro (`multimodal_bus`).
2. `brujula_gate.py` activo en `agy`, `codex`, `claude`, `mcp_server.py` y `.githooks/pre-commit`: bloquea mutaciones sin `S5=APPROVED`, protege credenciales, resiste flags `--dangerously-skip-permissions`/`-a never` e impide auto-aprobación por linaje de procesos Windows (`PPID`).
3. `jardinzen_brujula` operativo en NDJSON y `Content-Length`; `herdr status` en `running`; `0` docs parásitos en `brain.sqlite3` (`quick_check=ok`) y backup de `worktrees` verificado por SHA-256.
4. Documentos rectores compactados bajo topes duros y suite adversarial independiente al `100%` PASS.

## 4. FRONTERAS Y ALCANCE
- PUEDE TOCAR: `JardinZen_Digital` (`brujula_*.py`, `bf.*`, `mcp_server.py`, `brain.py`, `visor.py`, `brujula_telegram.py`, `.githooks/pre-commit`, docs rectores, `tickets/`, `tests/`), `%LOCALAPPDATA%\JardinZen\factory_state.sqlite3`, configs de hooks/MCP del usuario (`~/.gemini`, `~/.codex`, `~/.claude`, `%APPDATA%\herdr`).
- NO TOCAR: Repositorio `LaBot-Venue-System_canonical_workspace` ni proyectos externos.

## 5. CRITERIOS DE TERMINACIÓN Y SALIDA
- Prueba en PC: `python -m unittest discover -s tests -p "test_jz062_*.py"` y `python brujula_hygiene.py --check` en PASS (`0` errores), más validación independiente por subagente auditor.
- Cierre sujeto a validación HIL de Alonso (`bf approve JZ-062`).

## 6. SUSPENSIÓN, PRESERVACIÓN Y CONTINUIDAD OPERATIVA (2026-12-12)
- **Decision:** JZ-062 queda suspendido, abierto y sin aprobacion HIL. En el momento del snapshot, `RUN-20261212-c12c3c57` estaba en `S4_ROADMAP_PROPOSAL`, `audit_iter=0`, `hitl_approved=0`; no se ejecuto `recover` ni se creo otra corrida. Despues, con autorizacion expresa del propietario, se desactivaron unicamente los puntos de activacion indicados abajo.
- **Snapshot:** ID `JZ-062-suspension-20261212T180000Z`. Código/historial/diff/archivos no rastreados: `%USERPROFILE%\JardinZen\Snapshots\JZ-062-suspension-20261212T180000Z`. Configuraciones y copias SQLite: `%LOCALAPPDATA%\JardinZen\backups\JZ-062-suspension-20261212T180000Z`. Incluye configuración Codex vigente y los respaldos `config.toml.bak` / `hooks.json.hard-harness-20261212-131843.bak` anteriores a la suspensión. Manifiesto SHA-256: `30c289099d1e0c8ce43c50c49a7773f8f5b046882a6e4750ebed234b2cd63c1e`.
- **Integridad:** `brain.sqlite3`, `inventario.sqlite3`, `factory_state.sqlite3`, `index.sqlite3` y `propuestas.sqlite3` se respaldaron con SQLite Backup API; las cinco copias pasaron `PRAGMA quick_check=ok`. La copia de `factory_state.sqlite3` contiene la corrida indicada en S4 con `HIL=0`.

### Activación comprobada y restricciones residuales
- **Codex:** Hard Harness ausente de la configuración activa; `features.hooks=true` y hook nativo SessionStart de Herdr conservados. El respaldo anterior contiene el hook Hard previo. `codex-cli 0.177.3 --version` y `codex resume --help` funcionan con la ruta absoluta resuelta; no se reanudó una sesión ni se alteró su historial.
- **Antigravity:** se retiró solo el grupo `brujula-hard-harness`; `PreToolUse` usa el `cryonode_pre_tool_hook.py` existente, que sale con `sys.exit(0)`, y el grupo `herdr` se conservó.
- **Claude:** se retiró solo la entrada Hard de `PreToolUse`; SessionStart se conservó. El ejecutable `claude` no se encontró en PATH, por lo que la CLI no quedó validada.
- **MCP:** se retiró la llamada a `brujula_gate` de `mcp_server.py::handle_ingest_change`. Se conservaron validación de ticket/operación, anti-traversal, prohibición de mutar SQLite, backup/hash SHA-256, trasplante transaccional y auditoría `agent_mutations`. Handshake NDJSON y Content-Length pasaron.
- **Pre-commit:** conserva `brujula_hygiene.py --staged`; se retiró solo `brujula_gate.py --client pre-commit`. El hook pasó con cero archivos staged sin clasificar; no se creó un commit.
- **Cuotas/servicios:** memoria libre 5.44 GB; Codex y Ollama disponibles. `agy --version` responde `1.5.30`; `agy usage` termina con `rc=1`, cero registros tabulares y sin telemetría, así que el estado actual de cuotas AGY es indeterminado (telemetría técnica fallida, no prueba de agotamiento). Claude CLI no está instalada/encontrable; eso es una limitación técnica distinta de cuota. Herdr `config: ok`, servidor detenido. El intento en sandbox dio `Access is denied`; un arranque elevado quedó inaccesible al cliente normal y se detuvo sin activar `--allow-unelevated-clients`. La sesión guardada tenía 4 workspaces y 0 agentes.
- **Soft Harness activo, Hard Harness preservado:** no se borró `brujula_gate.py` ni otra implementación. Codex, Antigravity, Claude, MCP y pre-commit ya no activan la compuerta experimental dentro del alcance autorizado; las protecciones nativas, límites MCP y la higiene permanecen.
- **Validación posterior:** `python -m unittest discover -s tests -p "test_jz062_*.py"` pasó 6/6; `python brujula_hygiene.py --check` informó `0` sin clasificar, duplicados, links rotos, secretos, sintaxis y contratos rotos. No se hizo commit.

### Decisiones y lecciones
- Antes de la autorizacion, suspender un proveedor no equivalia a suspension global: se comprobaron por separado Antigravity, Claude, MCP y pre-commit. La autorizacion delimito archivos y cambios; se aplico sin quitar protecciones nativas ni de integridad.
- El preflight del factory ejecuta recuperación de corridas; no usarlo durante una preservación sin revisar sus efectos. Se respaldó SQLite mediante API consistente, no copia cruda de archivos activos.
- Mantener la implementación Hard intacta y separar activación de código. Recuperar el workflow Soft sin tocar los repositorios productivos ni retirar las protecciones nativas de cada proveedor.
- `AGENTS.md` conserva la regla original de Hard Harness ineludible y no fue editado; requiere decisión/autorización del propietario para alinear ese contrato con la suspensión.

### Roadmap diferido de JZ-062
1. Preservación verificable del estado y baseline — **completada** en el snapshot anterior.
2. Mecanismo independiente de mantenimiento owner-only con candidato aislado, respaldo y promoción tras validación.
3. Localización/validación/invocación de proveedores; distinguir ausencia técnica de cuota agotada.
4. Suspension controlada de compuertas Hard en proveedores, MCP y pre-commit, conservando protecciones nativas y auditoria - **aplicada en el alcance autorizado**.
5. Completar y probar S0–S8; luego recuperación reanudable, aislamiento de autorizaciones y validación integral/HIL.

### Pendiente para recuperar completamente el entorno
- Herdr quedo detenido: el sandbox denego crear socket en arranque normal; el servidor elevado no admitia conexion del cliente normal y se detuvo. Iniciar y validar `herdr server`/`herdr status server` desde terminal normal del propietario; no usar `--allow-unelevated-clients`.
- AGY no entrega telemetría de cuota (`agy usage`, rc=1) y el CLI Claude no está disponible en PATH; validar ambos desde sus instalaciones habituales. La búsqueda local Brain respondió correctamente; las cinco copias DB mantienen `quick_check=ok`.
- `AGENTS.md` del repositorio registra ahora la suspension y prohibe activar Hard mientras siga vigente. El skill personal `C:\Users\alons\.codex\skills\brujula-local-agent\SKILL.md` esta fuera de la raiz editable y aun declara Hard obligatorio; requiere mantenimiento autorizado separado.
- Validación: suite JZ-062 6/6, higiene 0 errores, handshake MCP NDJSON/Content-Length, búsqueda Brain OK y pre-commit staged OK. No se realizó un commit real; el hook de commit ya no impone S7/HIL.
- **Continuidad de esta sesion:** `& "$env:APPDATA\npm\codex.CMD" resume 01a26b8d-1e4d-76b0-a0ab-f5b3a08ac4e6`.
- **Prompt para reanudar:** `JZ-062: reanuda el trabajo desde RUN-20261212-c12c3c57 sin crear otra corrida ni cambiar su estado. Verifica el snapshot JZ-062-suspension-20261212T180000Z y su SHA-256. JZ-062 sigue suspendido: no reactives hooks, MCP gate, pre-commit gate, ni avances S4-S8. Primero resuelve la dependencia de mantenimiento owner-only del kernel y la alineacion del skill local; despues ejecuta la etapa autorizada correspondiente conforme al roadmap reordenado, preservando las protecciones nativas y solicitando mi validacion final antes de cerrar.`

## 7. PROGRESO EN CANDIDATO AISLADO (2026-12-12)
- **Paso 1 (Mantenimiento owner-only del kernel):** `brujula_maintenance.py` y `tests/test_jz062_maintenance.py` (**4/4 PASS**). Incluye re-verificación SHA-256 del candidato justo antes de `promote_candidate` y rollback automático ante fallo en promoción.
- **Paso 2 (Localización e invocación de proveedores en candidato aislado):** `C:\Users\alons\AppData\Local\JardinZen\candidates\jz062_step2\brujula_router.py` y `brujula_factory.py` integrados (`quota` y `preflight` operativos); `tests/test_jz062_step2_providers.py` (**2/2 PASS**).
- **Paso 3 (Compuertas, identidad, alcance y credenciales en candidato):** Endurecidos `brujula_gate.py`, `brujula_state.py` y `mcp_server.py` en el candidato (`send_message` en `PURE_READONLY_TOOLS`, resolución de `allowed_files` contra `repo_root`, bloqueo de `node_repl` en `S6`, bloqueo de auto-aprobación dentro de `approve_hitl`, filtro `*.pem`/credenciales y redacción `PRIVATE KEY`).
- **Paso 4, 5 y 6 (Ciclo S0–S8, continuidad y validación E2E):** Añadidos `bf verify` y `bf close` en el candidato; `tests/test_jz062_candidate_e2e.py` (**2/2 PASS**, total **8/8 PASS** en `0.838s`). Entorno productivo, Soft Harness, configs globales y `RUN-20261212-c12c3c57` intactos.
- **Validación integral real (2026-12-12):** `brujula_factory.py preflight` desde el candidato $\rightarrow$ `status: OK` (`brain`: `112,199` docs, `0` parásitos; `factory_state`: `RUN-20261212-c12c3c57` preservada; `mcp_ndjson_handshake: true`; `herdr_config_ok: true`). Llamada real MCP NDJSON `search_local_brain("AGENTS.md")` $\rightarrow$ `ok: True` (`1274` chars). `validate_candidate`: `6/6` OK.

## 8. MANUAL OPERATIVO CONSOLIDADO Y PROTOCOLO HIL DE PROMOCIÓN
- **Instalación / Promoción controlada (solo terminal humana de Alonso, sin agente padre):**
  1. Validar candidato: `python brujula_maintenance.py validate --candidate-dir "%LOCALAPPDATA%\JardinZen\candidates\jz062_step2"`
  2. Promover con respaldo SHA-256 automático: `python brujula_maintenance.py promote --candidate-dir "%LOCALAPPDATA%\JardinZen\candidates\jz062_step2" --backup-dir "%LOCALAPPDATA%\JardinZen\backups\kernel_pre_v4" --owner-confirm`
  3. Rollback inmediato si hiciera falta: `python brujula_maintenance.py rollback --backup-dir "%LOCALAPPDATA%\JardinZen\backups\kernel_pre_v4"`
- **Arranque y operación diaria:** `bf preflight` $\rightarrow$ `bf quota` $\rightarrow$ `bf start --ticket <ID> --observed "..." --desired "..." --allow <archivos> --auto-audit` $\rightarrow$ ejecución en `S6` $\rightarrow$ `bf verify <ID>` $\rightarrow$ `bf approve <ID>` (solo humano) $\rightarrow$ `bf close <ID>`.
- **Reanudación y recuperación:** `bf recover` (revoca leases expirados y lista corridas en `S4..S7`) + `bf handoff-pack <ID>` (exporta paquete L1 `< 4 KB` para continuar en otro proveedor sin historial de chat) + `bf cooldown <POOL> --msg "Resets in ..."` (failover inmediato ante cuota agotada).

## 9. AVANCE DE PREPRODUCCIÓN `v4.0.0-rc1` (P1–P5)
- **P1 (Aislamiento, alcance y anti-autoaprobación):** `100%` (unitarios + bloqueo `agy.exe` en vivo).
- **P2 (Recuperación y reanudación efectiva `bf resume`):** `100%` (reanudación desde L1 sin duplicar corridas).
- **P3 (Integración Second Brain, MCP, Herdr y proveedores):** `90%` (`brain.sqlite3` + MCP NDJSON + `herdr config: ok` + `codex`/`ollama` `AVAILABLE`; limitación técnica registrada: `claude` `MISSING_BINARY`, `agy usage` `TELEMETRY_UNAVAILABLE`).
- **P4 (Concurrencia multi-proceso WAL y recursos):** `100%` (4 subprocesos reales en `197.2 ms`, `0` errores, RAM `2.53 -> 2.46 GB`).
- **P5 (Workspace de preproducción aislado):** `100%` (`%LOCALAPPDATA%\JardinZen\preprod_workspace\.agents\hooks.json` gobernado por `v4.0.0-rc1`, `decision: deny` sin `S6`).
- **P6 (Aceptación operativa en `preprod_workspace` con cliente real):** `100%` (`RUN-20261213-fc881273` creada en `preprod_factory.sqlite3` desde `S0->S4`; `agy -p` respondió `PREPROD_AGY_OK` en modo `--plan --sandbox`; `quota` validó `free_ram_gb: 2.89` y `Ollama_Local` disponible).
- **Siguiente milestone (requiere HIL):** Promoción controlada del candidato (`brujula_maintenance.py promote --owner-confirm`) y activación gradual.
- **Avance consolidado:** `95%` (validado en preproducción; pendiente únicamente HIL humano sobre `P6-001`, promoción controlada de `v4.0.0-rc1` y primer ticket productivo).
- **Roadmap futuro incorporado:** `JZ-066` — Pestaña **«Terreno»** en Jardín Zen (observabilidad del kernel, estados, recursos, corridas y gestión autorizada de activación, suspensión y recuperación).
