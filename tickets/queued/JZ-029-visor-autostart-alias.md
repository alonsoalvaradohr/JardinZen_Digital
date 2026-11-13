# JZ-029 — JardinZen disponible al iniciar sesión con alias local

**Prioridad:** P1 · **Estado:** queued · **Relacionado con:** JZ-025 (implementación previa, activación no verificada)

## Objetivo

Dejar el visor accesible de forma confiable tras iniciar sesión y desde una dirección corta que funcione en el explorador del equipo. Distinguir código preparado de configuración realmente instalada; mostrar estado verificable y rollback.

## Alcance

- Auditar tarea `JardinZen_Visor`, usuario, trigger, acción, working directory, logs, proceso, PID, health, binding y reinicio tras logon/reinicio; preservar `JardinZen_Jardinero` sin alteración.
- Elegir alias según resolución real de Windows. Preferir mecanismo estable y soportado en este equipo; considerar hosts/alias `jardin-zen.test` con elevación explícita y rollback. No afirmar que `.test` o `.local` resuelven hasta probarlo desde navegador/resolvedor.
- Activar la configuración requerida si está autorizada en este ticket; conservar backup verificable de `hosts`, eliminar conflictos y dejar desinstalador idempotente.
- Visor y health deben separar `alias configurado`, `alias resuelto`, `servidor saludable` y `tarea registrada`; sin presentar metadatos estáticos como prueba de DNS.
- Mantener loopback solamente, sin abrir el servicio a LAN ni lanzar navegador automáticamente.

## Criterios de aceptación

- [ ] Tarea del visor arranca tras logon/reinicio bajo usuario esperado, logs sanos y una instancia; proceso y endpoint concuerdan.
- [ ] Jardinero sigue con nombre, frecuencia, acción y estado de configuración intactos.
- [ ] Alias abre la página por URL en navegador y resuelve a loopback; validar reinicio de DNS/navegador y registrar salida.
- [ ] Si requiere elevación, el procedimiento está documentado; estado muestra claramente no configurado mientras falte elevar.
- [ ] Desinstalación restaura solo la línea propia y conserva entradas preexistentes; prueba de rollback en copia de hosts y validación operacional.
- [ ] No confundir `Ready` (tarea registrada) con proceso `Running` o health saludable.
- [ ] Commit local, auditoría, SHA-256, informe CRAIA de cinco líneas y handoff; no tocar tickets de implementación en este chat.

## Fuera de alcance

Cambiar la clasificación del macetero, escanear archivos o ampliar accesos de red.
