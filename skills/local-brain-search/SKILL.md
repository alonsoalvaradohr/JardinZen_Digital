---
name: local-brain-search
description: Protocolo de recuperación de evidencia en el equipo local antes de consultar la web. Usa el motor híbrido de JardinZen sobre los discos locales C:, D: y E: para responder con archivos del usuario y mantener privacidad estricta.
---

# Local Brain Search (JardinZen Digital AI OS)

Esta skill define el flujo de recuperación de información para agentes de codificación e investigación (Codex, Antigravity, Claude, ChatGPT).

## Principio fundamental: Local-First y Privacidad Estricta

1. **Buscar siempre primero en el equipo local:**
   - Todo proyecto, archivo de configuración, código fuente histórico, factura, acta, guía de laboratorio o especificación de hardware del usuario ya está inventariado en `%LOCALAPPDATA%\JardinZen\inventario.sqlite3` (3,415,257 entradas) e indexado en `%LOCALAPPDATA%\JardinZen\brain.sqlite3` (2,918,993 archivos elegibles en C:, D:, E: y 1,158,386 pasajes vectorizados).
   - El contenido de los archivos locales **NUNCA** se envía a APIs externas, nubes públicas ni servicios de búsqueda remota.

2. **Orden de ejecución (Local → Web opcional → Refinamiento local):**
   - **Paso 1 (Recuperación Local):** Ejecutar búsqueda híbrida mediante la herramienta local:
     - Vía CLI: `py -3 jardinero.py search --runtime "%LOCALAPPDATA%\JardinZen\runtime.json" --config config.json --query "<termino o concepto>" --format json`
     - Vía script helper: `.\BUSCAR.cmd "<termino>"`
     - Vía API del visor local: `GET http://127.0.0.1:8765/api/brain/search?q=<termino>&mode=hybrid`
     - Vía servidor MCP stdio (`jardinzen_brujula`): llamada a `search_local_brain`, `ask_local_brain`, `get_entity` o `get_evidence`.
   - **Paso 2 (Evaluación de Suficiencia):**
     - Si la evidencia local es concluyente (confianza >= 0.85 o citas exactas encontradas), responder utilizando exclusivamente las citas locales `[n]` y rutas absolutas verificadas.
     - Si la consulta requiere información de actualidad externa, documentación de bibliotecas de terceros no presentes en el equipo o estándares públicos ausentes, consultar la web **solo si el usuario lo solicita explícitamente o la evidencia local es demostrablemente insuficiente**.
     - **Regla de privacidad:** La consulta a la web debe contener únicamente términos genéricos abstractos. Nunca incluir nombres reales de personas, rutas privadas de disco ni contenidos confidenciales locales.
   - **Paso 3 (Refinamiento y Cierre Local):**
     - Con el concepto general aprendido de la web, volver a contrastar contra el cerebro local para ubicar cómo se aplica a los proyectos y código existentes del equipo.

## Herramientas disponibles y clientes soportados

- **CLI Nativo:** Funciona en cualquier terminal de Windows (CMD, PowerShell, Bash).
  ```bash
  python jardinero.py search --runtime "%LOCALAPPDATA%\JardinZen\runtime.json" --config config.json --query "DM556 micropasos" --format json
  ```
- **MCP Server (`mcp_server.py`):** Configurable bajo el nombre canónico `jardinzen_brujula`:
  - En Antigravity (`~/.gemini/config/mcp_config.json`) o Claude Desktop (`claude_desktop_config.json`):
    ```json
    {
      "mcpServers": {
        "jardinzen_brujula": {
          "command": "python",
          "args": ["E:\\alons\\Downloads\\JardinZen_Digital\\mcp_server.py"]
        }
      }
    }
    ```
  - En OpenAI Codex (`~/.codex/config.toml`):
    ```toml
    [mcp_servers.jardinzen_brujula]
    command = "python"
    args = ["E:\\alons\\Downloads\\JardinZen_Digital\\mcp_server.py"]
    startup_timeout_sec = 60
    ```
- **Limitación de integración:** Esta herramienta opera local-first sobre el equipo donde corre JardinZen; no se propaga mágicamente a entornos remotos sin desplegar el entorno local de Python y SQLite.
