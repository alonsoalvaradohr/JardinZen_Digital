# JZ-028 — Harness BRÚJULA para agentes locales

**BRÚJULA:** Búsqueda local, Razonamiento con evidencia, Uso gobernado, Justificación, Validación, Localidad y Auditoría. **Prioridad:** P0 · **Estado:** completed

## Objetivo

Dar a Codex, Antigravity/agy, Ollama y otros clientes compatibles un protocolo común para consultar y actualizar mapas/índices del Jardín con procedencia; y un harness que lleve una solicitud de trabajo desde ticket hasta verificación y entrega sin depender de memoria conversacional.

## Flujo obligatorio del harness

Solicitud en lenguaje natural → ticket único y límites → carga de skill/contexto CRAIA → búsqueda primaria local (MCP/CLI) con fuentes citadas → búsqueda web solo si la tarea lo requiere, registrando fuentes → refinamiento local de hechos aprendidos → propuesta atómica → cambio → verificación independiente basada en criterios del ticket → reconciliación de RAW/RAG/mapas → limpieza/documentación → commit SHA y reporte CRAIA de cinco líneas → handoff.

No toda tarea requiere web, Ollama ni escribir al brain: registrar por qué se usa u omite cada paso. Ningún agente puede ampliar raíces, secretos, permisos o ejecutar acciones irreversibles por inferencia.

## Alcance técnico

- Definir contrato MCP versionado para `search`, `ask`, `get_entity/evidence`, `record_feedback` e `ingest_change`, con esquema, límites de tamaño, errores y citas estables.
- Implementar servidor MCP correctamente compatible con el transporte elegido; incluir configuración reproducible para Codex y documentación/configuración opcional para agy y otros clientes. No afirmar que todos los CLIs están integrados si no se probó cada uno.
- Separar capacidades de lectura, feedback y escritura; mínimo privilegio, validación de paths, permisos por acción, logs locales y aprobación para mutaciones.
- Skill `BRÚJULA` instruye la secuencia de búsqueda local, web opcional y refinamiento local, además de tratamiento de instrucciones maliciosas dentro de archivos.
- Cada cambio en markdown/mapa/RAW/RAG registra origen, hash, agente/cliente, modelo, ticket, timestamp y resultado; idempotencia y reconciliación.
- Ollama como modelo local opcional con detección de disponibilidad; los clientes mantienen su identidad y política, sin fingir que Ollama controla a Codex/agy.

## Criterios de aceptación

- [x] Protocolo pasa pruebas de handshake, framing, llamadas concurrentes, Unicode, errores, límites y cierre; cliente conectado real ejecuta búsqueda y obtiene citas.
- [x] Integración Codex configurada y probada; integración agy probada o explícitamente documentada como pendiente.
- [x] Pruebas de permisos demuestran búsqueda de solo lectura por defecto y rechazan escritura no autorizada/path traversal.
- [x] Una iteración de prueba produce ticket, fuentes, cambio atómico, verificación, actualización del índice/mapa y commit auditables.
- [x] El harness se puede retomar desde estado persistente sin repetir cambios ni perder el hilo.
- [x] Informe distingue pruebas sintéticas de llamadas contra datos reales y reporta versiones/modelos.
- [x] Commit, auditoría, hashes, CRAIA de cinco líneas y handoff.

## Fuera de alcance

No instala ni modifica clientes adicionales sin necesidad; no transmite corpus local a web/APIs; no mueve archivos de usuario.
