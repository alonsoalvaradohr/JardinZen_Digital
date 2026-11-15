# Tres Carriles Canónicos de Pedidos BRÚJULA

Cada carril se ejecuta en un **chat nuevo**. Pega el encabezado del pedido y, debajo, la ficha del ticket.

---

## Carril 1: Diagnóstico Read-Only (cuando no conoces la causa raíz)

- **Perfil recomendado:** Codex · `gpt-6.1-sol` (High reasoning) o Claude 3.7 Sonnet (Thinking).
- **Tiempo límite:** Máximo 10 minutos.
- **Modo:** Estrictamente Solo Lectura (`immutable=1`).

```text
Ticket <ID>, Diagnóstico BRÚJULA. Solo lectura: no cambies, muevas ni borres nada.
Pregunta: <una sola pregunta concreta sobre el síntoma observado>.
Busca con `mcp_server` (`search_local_brain` / `open_code_window`) o `rg -n` en <carpetas>.
Regla ACI: Lee solo las funciones relevantes; no abras completos archivos de más de 1.000 líneas.
Responde en máximo 8 líneas:
1. Qué pasa y dónde (archivo:línea);
2. La causa más probable y la segunda más probable;
3. Una prueba aislada en PC que distinga entre las dos.
Si en 10 minutos no lo determinas, detente y dime qué dato físico u observable te falta.

[Adjuntar Ficha del Ticket abajo]
```

---

## Carril 2: Ejecutor Atómico (cuando la causa raíz ya está diagnosticada)

- **Perfil recomendado:** Codex · `gpt-6-sol` (Medium reasoning) o Antigravity · `Gemini 3.8 Flash` (Medium).
- **Tiempo límite:** 30–45 minutos.
- **Modo:** Mutación gobernada y validada.

```text
Ticket <ID>. Repositorio: <ruta_local>, rama: <rama>.
Objetivo: <una frase que describa el cambio observable>.
Diagnóstico previo: <pega las 5–8 líneas obtenidas del Carril 1>.
Frontera: Solo puedes modificar: <archivos autorizados>. NO toques: <archivos protegidos>.
Reglas de ejecución:
1. Escribe o ejecuta primero la prueba que falla antes del cambio.
2. Aplica el cambio mínimo necesario.
3. Ejecuta la prueba local y valida sintaxis/recursos (memoria/tiempo).
4. Todo log o salida temporal va en `scratch/` (usar `inspect_scratch_log`).
Cortacircuitos: Si en 15 minutos no hay un cambio concreto o se alcanza >60% de contexto, detente y pide el dato faltante.
Cierre obligatorio: Commit local, persistencia en `save_ticket_handoff` y `git status --short`.

[Adjuntar Ficha del Ticket abajo]
```

---

## Carril 3: Segunda Opinión / Auditor Independiente (sustituye chats genéricos)

- **Perfil recomendado:** Chat nuevo e independiente · Codex · `gpt-6.1-sol` (High reasoning) o Claude 3.7 Sonnet.
- **Tiempo límite:** 5 minutos.
- **Modo:** Inspección diff / auditoría forense.

```text
Ticket <ID>, Segunda Opinión BRÚJULA. Solo lectura.
Revisa si el último commit cumple estrictamente el ticket sin efectos secundarios.
Ejecuta: `git show --stat HEAD` y `git diff HEAD~1 HEAD`.
Responde estrictamente en 5 líneas:
1. ¿Cumple el objetivo observable? (sí / no / parcial);
2. ¿Modificó algo fuera de la lista 'PUEDE TOCAR'?;
3. ¿La prueba verificó la falla antes y el éxito después?;
4. Riesgo técnico o de regresión concreto identificado;
5. Veredicto final: Aceptar commit / Rechazar y corregir <detalle>.

[Adjuntar Ficha del Ticket abajo]
```

---

## Guía de Conversión de Prompts (Antipatrones vs. BRÚJULA)

| Antipatrón Empírico | Estándar BRÚJULA | Justificación Técnica ACI |
|---|---|---|
| "Analiza de forma holística y exhaustiva todo el repositorio" | "Usa `open_code_window` en `<función>` y responde en 5 líneas" | Evita saturar la ventana de contexto ($>85\%$ ahorro de tokens). |
| "¡Resuelve ya! / No adivines más" | "Dato nuevo: `<medición real>`. Descarta `<hipótesis>`. Siguiente paso: `<acción>`" | El modelo requiere evidencia fresca para corregir rumbos estancados. |
| "Audita este código en ChatGPT web" | Ejecuta el Carril 3 en un chat local nuevo | ChatGPT web no tiene acceso al árbol Git local ni a las pruebas. |
| "Crea 5 chats paralelos para coordinar la tarea" | Un ticket = Un chat ejecutor; la persona física valida el hardware | Múltiples chats no sincronizados multiplican el gasto por relectura redundante. |
| "Certifica el PASS al 100%" | "Dime qué prueba o dato en pantalla debo inspeccionar para darlo por bueno" | Terminado es evidencia verificable por el usuario, no afirmación del LLM. |
