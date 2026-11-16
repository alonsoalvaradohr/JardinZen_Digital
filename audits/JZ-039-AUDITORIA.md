# AUDITORÍA BRÚJULA — JZ-039 (Cierre Definitivo de JZ-017)

**Fecha:** 2026-11-15  
**Ticket:** `JZ-039` (Cierra formalmente `JZ-017`)  
**Tipo:** Cierre arquitectónico JZ-017 / Tubería clasificadora multi-señal / Gobernanza  
**Estado:** `VERIFICADO Y COMPLETADO`  
**Protocolo:** BRÚJULA (Búsqueda local, Razonamiento con evidencia, Uso gobernado, Justificación, Validación, Localidad y Auditoría)

---

## 1. Resumen Ejecutivo (5 Líneas BRÚJULA)

- **OBJETIVO:** Unificar `propuestas.py` con las 5 estaciones y la cascada multi-señal de 5 niveles de `JZ-017`, calculando SHA-256, extracción de contenido y consenso completo de carpetas en modo `proposal_only`, cerrando formalmente `JZ-017` y `JZ-039`.
- **PUNTO:** `propuestas.py` sólo realizaba coincidencia ingenua de tokens de nombre con nota fija `"No se leyó contenido ni se calculó hash"`, sin consultar grafo simbólico, búsqueda híbrida ni resolver desacuerdos en carpetas.
- **VISTO:** Esquema de `propuestas.sqlite3` migrado con éxito (`sha256`, `extractor_state`, `signal_tier`, `confidence`, `group_container`, `group_state`, `conflict_detail`); suite `tests/test_jz039_close_jz017_pipeline.py` aprobada con 10/10 pruebas OK en 1.1s; lote real en modo `proposal_only` enriquecido con hashes SHA-256, estado de extracción y procedencia explícita (`FACT` vs `CANDIDATE`).
- **CAUSA:** Brecha histórica entre la especificación fundacional de `JZ-017` y la implementación simplificada de metadatos de `propuestas.py`, que dejaba abierto `JZ-017` como P0 pendiente en el backlog.
- **SIGUIENTE:** Con `JZ-017` y `JZ-039` formalmente completados y cerrados, el sistema cuenta con tubería de propuestas multi-señal lista para dar paso a los siguientes hitos de consolidación (JZ-040 y JZ-041).

---

## 2. Evidencia de Ejecución y Validación

### A. Respaldo previo verificado de la base de datos
- **Ubicación origen:** `%LOCALAPPDATA%\JardinZen\propuestas.sqlite3`
- **Ubicación respaldo:** `%LOCALAPPDATA%\JardinZen\backups\propuestas.sqlite3.bak_jz039`
- **SHA-256 verificado pre-migración:** `6bd517d50600e4fe3532487f6bc9c01ca9196a08a9cb98d7a6e01f2fc5ade151`

### B. Cobertura de los 10 Escenarios de Aceptación (`tests/test_jz039_close_jz017_pipeline.py`)
1. **Caso 1 (Mediciones térmicas / Labot):** Ruta destino hacia `I:\My Drive...` marcada estrictamente como `REVIEW_BLOCKED_EXTERNAL_ROOT`.
2. **Caso 2 (Duplicados exactos):** Detección por coincidencia SHA-256 en Second Brain (`same_content_as`) con procedencia `FACT` y tier `4_BRAIN_HYBRID_EVIDENCE`.
3. **Caso 3 (Extensión engañosa):** Cálculo de hash y extracción segura sin fallos catastróficos.
4. **Caso 4 (PDF escaneado sin texto):** Manejo como ficha estructural (`STRUCTURAL`) sin inventar texto.
5. **Caso 5 (Archivo sensible):** Detección de claves/secretos (.env) resultando en `REVIEW_SENSITIVE` y destino nulo.
6. **Caso 6 (Identidad estructural Git / Worktree):** Asignación al árbol con procedencia `FACT` y tier `2_STRUCTURAL_GIT_MANIFEST`.
7. **Caso 7 (Parser fallido o archivo ausente):** Registro de `MISSING_ON_DISK` y retención limpia en `REVIEW`.
8. **Caso 8 (Conflicto de miembros de carpeta):** Detección de desacuerdo y marcado explícito `REVIEW_CONFLICT`.
9. **Caso 9 (Prevención de colisión de nombres):** Nombres secuenciales no destructivos (`AAAAMMDD/Nombre_descriptivo_01.ext`).
10. **Caso 10 (Persistencia y migración idempotente):** Verificación de integridad del esquema SQLite en `propuestas.sqlite3`.

Resultado de la suite:
```text
Ran 10 tests in 1.129s
OK
```

### C. Prueba en Modo Real `proposal_only`
- **Lote procesado:** 30 elementos sobre `%LOCALAPPDATA%\JardinZen\propuestas.sqlite3`.
- **Resultado:** 420 propuestas totales registradas; las nuevas filas incorporan hash SHA-256 real, texto extraído, tier de señal (`5_LOCAL_FALLBACK` / `4_BRAIN_HYBRID` / etc.), estado de grupo y `proposal_only` (cero archivos físicos alterados o movidos en disco).

### D. Interfaz del Visor
- `visor.py` y `visor.html` actualizados para mostrar el resumen de bloqueos por raíz externa (`REVIEW_BLOCKED_EXTERNAL_ROOT`), conflictos (`REVIEW_CONFLICT`), nivel de señal (`signal_tier`) y estado de consenso de contenedor (`group_state`).

---

## 3. Estado de Higiene del Repositorio (`JZ-030`)

- `python brujula_hygiene.py --check`:
```text
[BRÚJULA Higiene JZ-030] modo=full estado=OK | archivos=138 | sin_clasificar=0 | duplicados=0 | links_rotos=0 | md_gobierno=0 | prohibidos=0 | secretos=0 | errores_sintaxis=0 | contratos_rotos=0
```
