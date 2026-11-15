# Guía Operativa del Arnés BRÚJULA (AI OS Kernel)

Esta guía define las directrices maestras de ejecución para agentes locales y desarrolladores dentro de los proyectos `JardinZen_Digital`, `KinetiX`, `LaBot` y derivados.

---

## 1. Reglas Invariantes del Arnés

1. **1 Tarea = 1 Ticket = 1 Chat:**
   Cada chat debe atender un único ticket formal. Abrir un chat nuevo para cada ticket reduce el consumo acumulado de tokens en más del 85% y elimina la amnesia por saturación de contexto.
2. **Cortacircuitos Operativo:**
   Si tras **15 minutos** de ejecución continua el agente no produce un cambio concreto validable, o si la ventana de contexto alcanza el **60%**, el agente debe detenerse, invocar `inspect_scratch_log` si hubo fallos, y solicitar el dato observable faltante.
3. **Jerarquía de Memoria Paginada (MemGPT/Letta Style):**
   - **L0 (Working Memory):** La ventana activa del chat actual (mantener $< 40\%$ de ocupación).
   - **L1 (Handoff Cache):** Tabla durable `brujula_handoffs` en `brain.sqlite3`. Recuperable en $<10\text{ ms}$ mediante `get_ticket_handoff`.
   - **L2 (Memoria Semántica y Episódica):** `brain.sqlite3` (`raw_fts`, `vec_chunks`, `project_entities`, `agent_mutations`).
   - **L3 (Almacenamiento Físico y Archivo):** Sistema de archivos NTFS indexado en `inventario.sqlite3` (3.4M+ archivos).
4. **Agent-Computer Interface (SWE-agent ACI):**
   - **Prohibido volcar archivos completos:** Usar `open_code_window(path, symbol_or_line, context_lines)` para examinar únicamente la función o tramo relevante ($\le 80$ líneas numeradas).
   - **Prohibido saturar con logs:** Redirigir salidas de tests o scripts a `scratch/` e inspeccionar con `inspect_scratch_log(log_path, tail_lines)`.

---

## 2. Ciclo de Vida de una Sesión BRÚJULA

```text
[Inicio de Chat Nuevo]
       │
       ▼
1. Lectura de Handoff previo: `get_ticket_handoff(ticket="JZ-xxx")`
       │
       ▼
2. Copiar Ficha del Ticket (`docs/plantillas_brujula/ficha-ticket.md`)
       │
       ▼
3. Seleccionar Carril (`docs/plantillas_brujula/carriles-pedidos.md`)
       ├── Carril 1: Diagnóstico Read-Only (10 min)
       ├── Carril 2: Ejecutor Atómico (30-45 min)
       └── Carril 3: Segunda Opinión / Auditor (5 min)
       │
       ▼
4. Ejecución con Primitivas ACI:
       ├── Inspección acotada: `open_code_window`
       ├── Logs en scratch: `inspect_scratch_log`
       └── Validación local: pruebas unitarias aisladas
       │
       ▼
5. Cierre y Transición:
       ├── Guardar Handoff: `save_ticket_handoff` (5 campos obligatorios)
       ├── Higiene determinista: `python brujula_hygiene.py --check`
       ├── Commit Git local verificable
       └── Cerrar chat (0 tokens arrastrados al siguiente)
```

---

## 3. Matriz de Modelos y Carriles

| Carril | Rol | Modelos Recomendados | Razonamiento | Límite Tiempo |
|---|---|---|---|---|
| **Carril 1** | Diagnóstico Read-Only | Codex (`gpt-6.1-sol`), Claude 3.7 Sonnet | Alto (High) | 10 min |
| **Carril 2** | Ejecutor Atómico | Codex (`gpt-6-sol`), Antigravity (`Gemini 3.8 Flash`) | Medio (Medium) | 30–45 min |
| **Carril 3** | Segunda Opinión | Codex (`gpt-6.1-sol`), Claude 3.7 Sonnet | Alto (High) | 5 min |
| **Local RAG** | Consultas documentales | Ollama local (`qwen2.5:3b`, `qwen3-embedding:0.6b`) | Local-First | Inmediato |
