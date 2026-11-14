# JZ-021 — Recuperación durable y rendimiento RAW/RAG

## Objetivo

Recuperar el corpus existente sin perder el progreso del job 1, impedir nuevos barridos duplicados, diagnosticar el `disk I/O error`, y terminar el universo de 2,918,993 archivos con progreso visible y verificable. Medir y habilitar aceleración Ollama por CPU/GPU/iGPU disponible, sin asumir que exista soporte de GPU.

## Alcance

- Solo `%LOCALAPPDATA%\JardinZen\brain.sqlite3` y su código de ingesta local.
- Preservar primero una copia SQLite consistente y verificarla antes de modificar/reanudar jobs.
- Reanudar job 1 en su cursor. Mantener job 2 como historial; no eliminar archivos ni filas de documentos/chunks.
- Sin modificar/mover fuentes, sin lectura de `I:\My Drive`, sin servicio remoto.
- Control de un job activo, estados históricos visibles, retry limitado/skip por archivo o lote y continuidad sin reiniciar cursor.
- Rendimiento: medir fases de escaneo, extracción, FTS y embeddings; separar checkpoints de extracción del drenado vectorial; reducir overhead y lotes según memoria/disco.
- Aceleración local: verificar hardware y `ollama ps`; configurar GPU si el runtime disponible lo soporta, conservar CPU como fallback y medir antes/después.

## Criterios de aceptación

- [x] Backup online SQLite completo, `PRAGMA integrity_check` en la copia y conteos de referencia antes/después.
- [x] Job 1 reanudado sin crear job 3; cursor confirmado durante reinicios; job 2 queda identificable como duplicado/inactivo, no fuente del estado principal.
- [x] Fallo `disk I/O` investigado con evidencia; causa específica indeterminada; archivos problemáticos hacen retry acotado y quedan registrados sin abortar el recorrido.
- [x] Captura de excepción registra código SQLite/fase/ruta; retry acotado para errores transitorios de archivo, SQLite/commit y embeddings.
- [x] La cola de vectores se drena tras completar scan; el estado solo dice `complete` cuando scan y cola pendiente terminan (cierre real completado y verificado en JZ-022).
- [x] Visor muestra historial de jobs, activo/canónico, cursor, fase, error, último avance y acción explícita para reanudar un job `error`.
- [x] Ingesta idempotente por ruta; prueba de selección/reinicio real conserva job y cursor sin crear un job nuevo. Conteo final de duplicados verificado en JZ-022/JZ-026 (0 duplicados).
- [x] Hardware/GPU Ollama medidos: RTX 4060 usada por Ollama; iGPU no observada en uso.
- [x] Benchmark de tasa y rendimiento por fase; el proceso continúa durablemente. Optimización de extracción adicional queda sujeta al cierre con métricas finales.
- [x] Reporte, hashes SHA-256 (`audits/JZ-021-SHA256.txt`) y commit local (`71f89a0` / `6ebda9e`); cierre final verificado en JZ-022 (`0ef39fc`).

## Estado inicial observado · 2026-11-11

- `brain.sqlite3`: 5,485,400,064 bytes.
- Job 1: `error`, 1,825,292 filas escaneadas de 2,918,993; 46,793 extracciones; 401,503 embeddings; 1,778,338 omitidos; 161 errores; cursor bajo Outlook `Cache_Data`; causa `OperationalError: disk I/O error`.
- Job 2: `running`, 6,409 filas escaneadas; 185 extracciones; 360 embeddings; 6,220 omitidos; 4 errores; comenzó desde cursor vacío.
- Corpus: 46,943 documentos; 452,049 chunks, 401,863 embedded, 50,186 pending (lectura durante escrituras concurrentes; fijar conteo en backup).

## Registro de ejecución

- **Backup antes de recuperación:** copia SQLite online `brain-JZ021-pre-recovery-20261111-070335.sqlite3`, 5,486,292,992 bytes; `PRAGMA integrity_check=ok`; SHA-256 `D3819DDF59AA1246E796C52D543B9E37D20C86D1BE43A4B8EB86313B596F4B20`.
- **Recuperación:** job 2 se detuvo limpiamente y quedó `superseded_by=1`; job 1 reanudado varias veces desde el cursor confirmado, sin job 3. El checkpoint avanza monótonamente.
- **Duplicados:** `ABRIR_JARDIN.ps1` identifica instancias de este visor por ruta normalizada y verifica dueño del puerto; `visor.py` enlaza el puerto antes de auto-reanudar. El reinicio real dejó un solo proceso/listener.
- **Datos mal clasificados:** 3,680 `ValueError: binary_content` reclasificados como `UNSUPPORTED_BINARY`, preservando sus filas y rutas; `desktop.ini` y subtree `.tooling\\pio-core-*` se marcan como generados/omitidos. Quedaron 19 errores de archivos volátiles, sin abortar el job.
- **GPU/performance:** Ollama usa `qwen3-embedding:0.6b` con 1,228,857,671 bytes reportados en VRAM; RTX 4060 Laptop alcanzó 73–75% en muestreo. Ventana medida de 15 s: 92 filas/s de escaneo y 17 embeddings/s; cola creció 4,161 chunks, por lo que la cola larga es el cuello restante. El lote 128 fue medido (128 vectores/5.32 s API directa). No hay evidencia de uso de la iGPU AMD.
- **Reanudación tras apagado 2026-11-11 16:26 CST:** el job 1 quedó `draining_embeddings`, 2,918,993/2,918,993 filas y 21,011 vectores pendientes. Al abrir el visor, Ollama estaba idle y el frontend deshabilitó “Iniciar/reanudar”; la causa fue que `resume_if_active()` omitía `draining_embeddings`. Se corrigió el arranque para retomar ese estado y evitar que un segundo job quede activo en paralelo. Se desplegó con reinicio controlado y se confirmó que auto-reanudó el mismo job 1 sin pulsar botón ni crear job nuevo. Tras reanudar, la cola bajó a 20,755 pendientes (1,137,631 vectores por estado de chunks); el botón se mantiene deshabilitado mientras ese job está activo para impedir duplicarlo. En este equipo Ollama está usando CPU/RAM, no GPU: log detecta AMD Radeon 780M, avisa que el driver AMD es antiguo y descarta la iGPU; `ollama ps` reporta `100% CPU`, `size_vram=0`.
- **Snapshot 2026-11-11 07:50 local:** job 1 `running/scan`, 2,225,947 de 2,918,993; 75,840 documentos; 589,801 chunks (424,927 embebidos, 164,874 pendientes); 2,153,775 omitidos; 19 errores. Son cifras vivas, no de cierre.
- **Pruebas:** `py_compile` y seis pruebas `unittest` pasan; incluyen selección/reanudación del job, reinicio con varios jobs, retry de commit, binario, `desktop.ini` y subárbol generado. Ver `audits/JZ-021-AUDITORIA.md`.
- **Causa del disk I/O:** aún indeterminada. La copia es íntegra; se revisaron espacio libre, salud SSD y eventos de Disk/NTFS sin correlación. El código ahora registra error SQLite, fase y ruta/cursor; no se atribuye el error a una causa sin evidencia.
- **Cierre verificado en JZ-022 (2026-11-13):** se alcanzó `scanned=2,918,993`, `pending_embeddings=0`, `embedded=1,158,386`, `status=complete`, `phase=complete`. Conciliación y cierre idempotente formalizados en ticket JZ-022.
