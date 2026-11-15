# Protocolo Canónico de Resumen de 5 Líneas BRÚJULA

El Resumen de 5 Líneas es el **único artefacto de estado** que se transfiere de un chat finalizado al siguiente chat nuevo dentro del ecosistema BRÚJULA.
Permite reanudación instantánea (L1/L2 Cache de contexto) sin arrastrar cientos de miles de tokens de conversaciones pasadas.

---

## 1. Los 5 Campos Obligatorios

| Campo | Contenido Estricto | Límite por línea |
|---|---|---|
| **OBJETIVO** | Qué se quería lograr y cómo se ve terminado en la práctica. | $\le 280$ caracteres |
| **PUNTO** | Ubicación exacta: `rama @ commit_sha`; firmware/estado que quedó en el equipo. | $\le 280$ caracteres |
| **VISTO** | Qué vio el operador o qué arrojó la prueba automatizada, con números exactos. | $\le 280$ caracteres |
| **CAUSA** | Causa raíz confirmada (o sospecha fundada con archivo:línea). | $\le 280$ caracteres |
| **SIGUIENTE** | Una sola acción atómica a ejecutar en el siguiente ticket/chat. | $\le 280$ caracteres |

---

## 2. Invocación desde MCP

Al cerrar el ticket, el agente debe invocar la herramienta MCP:

```json
{
  "name": "save_ticket_handoff",
  "arguments": {
    "ticket": "JZ-037",
    "project": "JardinZen_Digital",
    "objetivo": "Kernel de memoria paginada, handoffs en SQLite y primitivas ACI en MCP v3.0.",
    "punto": "main @ <commit_sha>; repositorio limpio y esquemas sincronizados.",
    "visto": "Pruebas unitarias test_jz037 PASS (100%), visor expone handoffs y brujula_hygiene OK.",
    "causa": "Confirmada: falta de primitivas ACI obligaba a lecturas de archivos gigantes.",
    "siguiente": "Ticket JZ-038: Automatización de ingestion y progressive skill loading.",
    "quota_open_pct": 22.5,
    "quota_close_pct": 28.0,
    "hardware_trips": 0,
    "load_minutes": 18.5,
    "commit_sha": "<commit_sha>",
    "agent_id": "antigravity-01",
    "model": "Gemini 3.8 Flash (Low)"
  }
}
```

---

## 3. Ejemplo Canónico de Texto Inyectado al Siguiente Chat

```text
OBJETIVO:  Tras apagar y encender, SightOS muestra CALIBRATED_Z sin recalibrar.
PUNTO:     kinetix/isolated-v5-clean @ a4f189c; firmware en robot: a4f189c (Mega cargado).
VISTO:     Prueba en PC PASS (12/12). En robot: 2 de 2 reinicios con calibración recuperada.
CAUSA:     Confirmada: src/mega/main.cpp:142 no leía registro EEPROM al iniciar bootloader.
SIGUIENTE: Ticket JZ-042: Optimización de RAM en Mega (quedan 28 bytes libres).
```

---

## 4. Qué NO debe incluirse jamás
- Prohibido incluir historia o transcripción del chat anterior.
- Prohibido incluir listas de archivos leídos o no modificados.
- Prohibido lenguaje adulador ("todo está perfectamente completado", "un placer ayudarte").
- Prohibidas recomendaciones genéricas o placeholders ("TODO", "pendiente de revisar").
