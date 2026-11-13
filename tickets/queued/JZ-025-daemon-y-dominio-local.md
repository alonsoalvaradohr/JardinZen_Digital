# JZ-025 — Arranque automático del visor y dominio local

**Estado:** en cola; ejecutar en un chat propio. **Prioridad:** P1. **Depende de:** JZ-022; mantener separado del programador de macetas. **Siguiente:** handoff al usuario para definir el ticket 5.

## Objetivo

Arrancar el visor local automáticamente y darle una dirección breve, estable y fácil de recordar, sin exponerlo a la red y sin confundirlo con la tarea recurrente que procesa `00_MACETA`.

## Investigación y diseño

- Confirmar la diferencia entre `JardinZen_Jardinero` (organizador, cada 60 minutos) y el nuevo proceso del visor. No reutilizar ni alterar la tarea existente.
- Comparar tarea del Programador de Windows al iniciar sesión con servicio Windows. Preferir un task separado bajo el usuario actual, oculto, una sola instancia, logs, chequeo de salud y recuperación acotada; no abrir navegador automáticamente ni disparar lotes de maceta.
- Mantener listener en `127.0.0.1` y Ollama local. No habilitar LAN/Internet.
- No usar `*.local` sin mDNS deliberado: `.local` es especial para mDNS. Verificar en Windows un nombre de loopback y un alias local reservado; la inspección previa encontró que el resolver del equipo no resolvió `jardin-zen.localhost`. Evaluar `jardin-zen.test` con hosts local (TLD reservado para pruebas) y mantener el puerto 8765 salvo que un proxy probado aporte valor.
- Si se propone acceso desde otros dispositivos, dejarlo como diseño separado con DNS `home.arpa`, IP, firewall y autorización específica; no implementarlo en este ticket.

Referencias primarias: [RFC 6762 (.local/mDNS)](https://www.rfc-editor.org/rfc/rfc6762), [RFC 6761 (.localhost)](https://www.rfc-editor.org/rfc/rfc6761), [RFC 2606 (.test)](https://www.rfc-editor.org/rfc/rfc2606), [RFC 8375 (home.arpa)](https://www.rfc-editor.org/rfc/rfc8375).

## Criterios de aceptación

- Reinicio y login probados: un único visor, health endpoint correcto, logs útiles y sin iniciar un barrido nuevo.
- URL elegida funciona en el navegador Windows y solo resuelve al propio equipo; procedimiento de reversión documentado.
- Tarea del macetero continúa separada y sin cambios de frecuencia/política.
- Commit local JZ-025, auditoría SHA-256 e informe CRAIA de cinco líneas.

Plantilla obligatoria al cerrar el ticket:

```text
Resultado: …
Evidencia: …
Cambios y límites: …
Pruebas y commit: …
Handoff: usuario; esperar alcance del ticket 5.
```

## Handoff

Al cerrar JZ-025, entregar cuatro commits, métricas y estado final; detenerse y pedir al usuario el alcance del ticket 5. No inventar ni iniciar el siguiente objetivo.
