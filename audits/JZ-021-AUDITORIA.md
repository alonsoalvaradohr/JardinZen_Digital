# Auditoría JZ-021 — Recuperación y rendimiento RAW/RAG

**Fecha:** 2026-11-11 (hora local del equipo, UTC−06:00)  
**Repositorio:** `E:\alons\Downloads\JardinZen_Digital`  
**Servicio:** `http://127.0.0.1:8765`  
**Estado:** reparación desplegada; job 1 continúa en segundo plano. No se declara terminación del corpus.

## Hallazgo y preservación

La base original contenía job 1 en `error` con 1,825,292/2,918,993 filas escaneadas y `OperationalError: disk I/O error`, y job 2 iniciado desde cero. Antes de recuperar se generó un backup mediante la API de backup online de SQLite, sin copiar los archivos activos de base/WAL por separado:

- Archivo: `%LOCALAPPDATA%\JardinZen\backups\brain-JZ021-pre-recovery-20261111-070335.sqlite3`
- Tamaño: 5,486,292,992 bytes.
- `PRAGMA integrity_check`: `ok`.
- SHA-256: `D3819DDF59AA1246E796C52D543B9E37D20C86D1BE43A4B8EB86313B596F4B20`.
- Snapshot: se conservaron ambos jobs y los documentos/chunks/vector existentes.

Job 2 fue detenido limpiamente, marcado `superseded` y enlazado a job 1; no se borraron sus datos. No se creó job 3. La recuperación de job 1 partió del cursor durable de Outlook y se ejecuta ahora desde su cursor actual.

## Correcciones desplegadas

- Arranque recupera el job con mayor progreso; un error ya no origina silenciosamente un nuevo recorrido. Hay acción explícita de reanudar por ID.
- El lanzador identifica procesos por ruta normalizada, valida el dueño del puerto y elimina instancias duplicadas de este visor. El servidor reserva el puerto antes de reanudar trabajo, así un arranque que no consigue enlazar no abre otro escáner.
- El visor muestra historial, job canónico, estado, fase, cursor/archivo actual, errores, reintentos, cola pendiente y estado Ollama.
- Escaneo y embeddings se ejecutan en hilos separados. Se amplió el lote de embeddings a 128, se conservan checkpoints, commits transitorios se reintentan, la lectura de archivo tiene tres intentos y los errores de archivo se anotan sin abortar toda la corrida.
- El job marca `complete` solo tras terminar el inventario y vaciar la cola vectorial. La fase `draining_embeddings` distingue ambas etapas.
- Subárbol generado de PlatformIO `.tooling\pio-core-*` se cuenta como escaneado/omitido consultando el índice de inventario, en lugar de extraer SDK/vendor. `desktop.ini` se omite como metadato de Explorer.
- Se reclasificaron 3,680 filas históricas `ValueError: binary_content` a `UNSUPPORTED_BINARY`; se conservaron ruta y fila y se agregó evento de auditoría. Se redujo en igual cantidad el contador de errores y se aumentó el de omitidos.

## Estado vivo en el último snapshot documentado

- Job: **1**, estado `running`, fase `scan`.
- Escaneo: **2,225,947 / 2,918,993** (76.2%). Cursor reportado bajo `C:\Users\alons\Labot-Recovery\...\.agents\challenger_2\handoff.md`.
- Documentos: 75,840; contenidos extraídos: 71,341.
- Chunks: 589,801; embebidos: 424,927; pendientes: 164,874.
- Omitidos: 2,153,775; errores restantes: 19; reintentos: 0.
- GPU: Ollama `/api/ps` muestra `qwen3-embedding:0.6b` en VRAM (`size_vram=1,228,857,671` bytes). La RTX 4060 Laptop registró entre 73–75% de utilización y ~2.4 GiB ocupados durante embeddings. No se atribuye uso a la iGPU AMD Radeon 780M.
- Prueba API local: 48 vectores en 3.16 s; 128 en 5.32 s; 256 en 10.06 s. Medición sostenida del pipeline en una ventana de 15 s: 92 filas/s de escaneo, 17 embeddings/s, con la cola creciendo 4,161 chunks durante esa ventana. Por eso el cuello restante es la tasa de embeddings; no se presenta la cola como terminada ni se promete una ETA lineal. El proceso sigue drenando mientras escanea y después continuará hasta vaciar pendientes.

## Investigación del `disk I/O error`

La copia consistente pasó `integrity_check`. En la revisión anterior había aproximadamente 430–439 GB libres en C: y no aparecieron eventos Disk/NTFS correlacionados con la hora registrada; las unidades SSD examinadas reportaban salud `Healthy/OK`. La causa específica del error histórico no queda demostrada: pudo ser transitoria, concurrencia de escritores u otra condición de SQLite/almacenamiento. El nuevo worker registra código SQLite, fase y cursor/ruta, y reintenta commits. No se afirma una causa no observada.

## Reanudación tras apagado · 2026-11-11

El job 1 llegó al final del escaneo y quedó con `status=draining_embeddings`, `phase=embed_drain`, 21,011 vectores pendientes. El servidor, iniciado después del apagado, solo auto-reanudaba `running`/`interrupted`; el visor deshabilita Iniciar/Reanudar cuando el estado persistido es `draining_embeddings`. Ollama permanecía idle. Se reanudó el mismo job por `/api/brain/resume`, sin reiniciar cursor ni crear job nuevo. Después, se modificó `resume_if_active()` para incluir `draining_embeddings` tras futuros reinicios y para poner en cuarentena estados duplicados activos. Se pausó el trabajo para conservar checkpoints, se reinició el visor y se comprobó el autoarranque: el mismo job 1 volvió a procesar embeddings, la cola bajó a 20,755, sin crear job nuevo.

En este equipo Ollama identifica AMD Radeon 780M integrada, pero su log advierte que el driver es antiguo y descarta la iGPU. El runner observado es CPU/RAM (`100% CPU`, `size_vram=0`). Los embeddings progresan, pero la cola restante usará CPU hasta actualizar controladores/configuración fuera del alcance de esta recuperación.

## Verificación

- `python -m py_compile brain.py visor.py tests/test_brain_recovery.py`: pasó.
- `python -m unittest tests.test_brain_recovery -v`: 6 pruebas pasaron (selección job/cursor, cuarentena de otro job al reiniciar, retry de commit, binario, `desktop.ini` y subárbol PlatformIO).
- `git diff --check`: limpio (solo avisos normales de conversión LF/CRLF en Windows).
- Reinicio real: un único proceso del visor en el puerto 8765; el mismo job 1 volvió a `running`, sin job 3.
- Verificaciones de cierre pendientes: completar 2,918,993 filas, cola pending=0, comprobar el job en `complete`, revisar los 19 errores restantes y calcular integridad/conteos finales. Mantener JZ-021 abierto hasta entonces.

## Archivos de trazabilidad

El manifiesto `audits/JZ-021-SHA256.txt` registra hashes de archivos fuente y documentación de este ticket. El commit local queda indicado en el historial Git del repositorio; no se publicó.
