# Higiene, Clasificación y Gobernanza Continua del Repositorio (BRÚJULA — JZ-030)

Este documento define la ontología canónica del repositorio `JardinZen_Digital`, las reglas de ubicación y nomenclatura de archivos, los controles deterministas por commit y la política de sincronización local/remota bajo el arnés **BRÚJULA** (`AGENTS.md`, `NORTHSTAR.md`, `WORLD_MODEL.md`).

---

## 1. Principios de Seguridad e Invariantes

1. **Separación estricta entre repositorio y estado vivo (`AGENTS.md` regla 3):**
   - El repositorio (`E:\alons\Downloads\JardinZen_Digital`) contiene exclusivamente código, interfaz, herramientas, configuración base, contratos CRAIA, tickets, auditorías, pruebas y documentación.
   - El estado operativo vivo (`index.sqlite3`, `inventario.sqlite3`, `brain.sqlite3`, `propuestas.sqlite3`, `runtime.json`, `STATE.json`, `RUN.json`, `STOP`, `logs/`, `backups/`, `raw/`) reside únicamente en `%LOCALAPPDATA%\JardinZen` y jamás se versiona ni publica en GitHub.
2. **Determinismo y no destructividad en controles de commit (`JZ-030`):**
   - El validador [`brujula_hygiene.py`](../brujula_hygiene.py) y el hook [`.githooks/pre-commit`](../.githooks/pre-commit) son **100 % deterministas**.
   - **Nunca invocan un LLM** durante `pre-commit` o CI.
   - **Nunca borran, mueven ni reescriben archivos automáticamente**; ante cualquier violación, emiten un diagnóstico explícito y devuelven código de salida distinto de cero (`1`).
3. **Conservación ante incertidumbre:**
   - Si no existe evidencia verificable de que un archivo es redundante, se conserva y se documenta en la auditoría del ticket correspondiente.

---

## 2. Ontología Canónica del Repositorio

Todo archivo rastreado por Git (`git ls-files`) debe pertenecer exactamente a una de las siguientes categorías canónicas (cualquier archivo fuera de ellas se clasifica como `sin_clasificar` y bloquea el check de higiene):

| Categoría | Patrón / Ubicación | Propósito |
|---|---|---|
| `producto/codigo` | `brain.py`, `inventario.py`, `jardinero.py`, `propuestas.py`, `proyectos.py`, `visor.py`, `visor_daemon.py` | Módulos Python ejecutables del producto y motor local |
| `interfaz` | `visor.html` | Interfaz gráfica web local servida en `127.0.0.1:8765` |
| `tooling/mcp` | `mcp_server.py` | Servidor local MCP JSON-RPC sobre `stdio` para agentes |
| `tooling/higiene` | `brujula_hygiene.py`, `.githooks/*`, `.github/workflows/*` | Validador determinista de higiene, ganchos Git y CI |
| `tooling/skills` | `skills/<nombre>/SKILL.md` | Skills reutilizables para agentes locales (`brujula-local-agent`, `local-brain-search`) |
| `tooling/lanzadores` | `*.ps1`, `*.cmd` en raíz | Lanzadores manuales, de tarea programada y de dominio local (`ABRIR_JARDIN.cmd/.ps1`, `INICIAR.cmd/.ps1`, `INICIAR_VISOR.cmd/.ps1`, `INSTALAR_VISOR_AUTORUN.cmd`, `DESINSTALAR_VISOR_AUTORUN.cmd`, `DETENER.cmd`, `DETENER_JARDIN.cmd`, `REANUDAR.cmd`, `EJECUTAR.cmd`, `BUSCAR.cmd`, `PREGUNTAR.cmd`, `configurar_dominio.ps1`) |
| `configuracion` | `.gitignore`, `config.json`, `requirements-brain.txt` | Configuración declarativa, exclusiones y dependencias |
| `gobierno_craia` | `AGENTS.md`, `NORTHSTAR.md`, `WORLD_MODEL.md`, `BACKLOG.md`, `ROADMAP.md`, `STATE.md`, `TASKS.md` | Contratos rectores y estado operativo de gobernanza CRAIA |
| `gobierno_craia/tickets` | `tickets/JZ-*.md`, `tickets/queued/JZ-*.md`, `tickets/active/JZ-*.md`, `tickets/archived/JZ-*.md` | Tickets de trabajo (un ticket por chat/cambio) |
| `auditorias` | `audits/JZ-*-AUDITORIA.md`, `audits/JZ-*-SHA256.txt`, `audits/JZ-*-SHA256.json`, `audits/JZ-*-SHA256.sha256` | Evidencia de cierre y manifiestos criptográficos SHA-256 |
| `pruebas` | `tests/test_*.py`, `tests/eval_search_battery.py` | Baterías de pruebas unitarias, de contrato, de aislamiento y de evaluación |
| `datos/evaluacion` | `tests/*.json`, `tests/data/*.json` | Conjuntos curados/sintéticos y resultados de evaluación (`search_eval_results.json`) |
| `documentacion` | `README.md`, `PROMPT_DESPLIEGUE_VISOR.md`, `docs/*.md` | Documentación técnica, manuales y guías de operación (`DAEMON_Y_DOMINIO_LOCAL.md`, `HIGIENE_REPOSITORIO_BRUJULA.md`) |

---

## 3. Uso del Validador y del Hook Pre-Commit

### Ejecución manual completa
```powershell
python brujula_hygiene.py --check
```

### Salida estructurada JSON (para auditorías)
```powershell
python brujula_hygiene.py --check --json --omit-catalog
```

### Activación local del hook `pre-commit`
```powershell
python brujula_hygiene.py --install-hook
```
Esto configura `git config --local core.hooksPath .githooks`. En cada `git commit`, se ejecuta `python brujula_hygiene.py --staged`. En caso de emergencia debidamente documentada en la auditoría del ticket, puede omitirse con `git commit --no-verify`.

### Sincronización incremental del mapa del repositorio en `inventario.sqlite3`
Cuando un commit agrega o modifica archivos del repositorio, puede actualizarse su reflejo en `%LOCALAPPDATA%\JardinZen\inventario.sqlite3` (`items` y `projects`) sin reescanear los discos duros:
```powershell
python brujula_hygiene.py --sync-repo-index
```
> Nota: Para sincronizar las notas Markdown de entidades y proyectos en la bóveda Obsidian (`%USERPROFILE%\JardinZen\Brain\`), se utiliza `brain.sync_markdown()`.

---

## 4. Política de Conciliación con GitHub

1. **Rama única de integración:** `main` rastrea `origin/main` (`https://github.com/alonsoalvaradohr/JardinZen_Digital.git`).
2. **Prohibición de reescritura de historia:** Nunca usar `git reset --hard`, `git clean -fd`, `git rebase` destructivo ni `git push --force`.
3. **Escaneo previo a publicación:** Antes de cualquier `git push`, ejecutar `python brujula_hygiene.py --check` y verificar que `git log origin/main..HEAD` no contenga bases SQLite, `.env`, rutas privadas sensibles ni tokens.
4. **Autorización explícita de push (`AGENTS.md` regla 15):** Los agentes crean commits locales verificables y **no ejecutan `git push` salvo autorización explícita del usuario**.
