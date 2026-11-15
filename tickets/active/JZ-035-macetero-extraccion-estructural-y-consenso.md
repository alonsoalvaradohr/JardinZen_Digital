# JZ-035 — Resolución del Cuello de Botella en el Macetero: Extracción Estructural No-Textual (89% de `REVIEW`), Consenso de Carpetas y Consolidación de `JZ-017`

**Prioridad:** P1 · **Tipo:** Clasificación contextual / parsers estructurales / gobernanza de macetero · **Estado:** pending · **Regla CRAIA:** 1 tarea = 1 ticket = 1 chat (sin ejecutar cambios fuera de este alcance)

---

## 1. Propósito y Alineación con el Goal (`NORTHSTAR.md` / `WORLD_MODEL.md` / `JZ-017`)

El objetivo del organizador de macetas (`jardinero.py`) y de la especificación original `JZ-017` es entender **qué es cada elemento que entra en `00_MACETA`, a qué proyecto o colección pertenece y por qué**, reteniendo en `REVIEW` únicamente lo que presente ambigüedad genuina o riesgo.

Hoy el macetero sufre un **cuello de botella operativo del 89.3%**: de los 47 elementos en la bandeja `REVIEW`, **42 elementos están estancados por `no_extractable_text`** (archivos `.zip`, `.3mf`, `.gcode`, `.stl`, imágenes `.jpg`/`.png`, instaladores o PDFs sin capa de texto) porque `jardinero.extract()` devuelve una cadena vacía `""` para todos ellos y ni siquiera aprovecha su estructura interna ni su contexto de nombre/metadatos. Asimismo, las carpetas siguen evaluándose con una muestra ciega de 8 archivos (`sample_item`) y `propuestas.py` (`propuestas.sqlite3`) quedó como una isla desconectada que solo cruza palabras del nombre del archivo.

---

## 2. Diagnóstico: Qué Veo Hoy (Estado Actual) vs. Qué Quiero Ver (Resultado Esperado)

| Dimensión | Qué veo hoy (Resultado actual / Falencia) | Qué quiero ver (Resultado esperado / Criterio de éxito) |
|---|---|---|
| **1. Estancamiento del 89% en `REVIEW` por `no_extractable_text` (`jardinero.py`)** | En `jardinero.py:218-254`, `extract()` solo lee `TEXT_EXT`, `OFFICE_EXT` y `.pdf` textual. Para archivos muy comunes del usuario en ingeniería y fabricación digital (`.3mf`, `.gcode`, `.zip`, `.stl`, imágenes `.jpg/.png`, audio/video), `sample` queda vacío (`""`). En `jardinero.py:855-869`, cuando `not sample.strip()`, el sistema **aborta toda consulta al Second Brain y al clasificador**, asignando ciegamente `Otros / Pendiente_Revision` con `confidence = 0.0`. | Extractores locales seguros y deterministas de **metadatos estructurales y manifiestos internos** (sin ejecutar binarios ni macros):<br>• **`.zip` / `.7z` / `.tar`:** listado de rutas internas, extensiones contenidas y lectura de `README`/manifiestos internos.<br>• **`.3mf` (que es un contenedor ZIP OPC):** extracción de `3D/3dmodel.model` (metadatos de pieza, título, configuración de slicer Bambu/Prusa) y nombres de objetos.<br>• **`.gcode`:** extracción de bloques de comentarios de cabecera/pie generados por el slicer (impresora, filamento, perfil, tiempo, nombre de modelo).<br>• **Imágenes (`.jpg`, `.png`, `.webp`) / `.pdf` sin texto / multimedia:** síntesis de ficha de metadatos (dimensiones, EXIF de fecha/cámara/software si existe, páginas del PDF, tokens semánticos del nombre de archivo) para que **sí** puedan consultarse contra el Second Brain y recibir una propuesta contextual real (sujeta a confirmación humana si la confianza calibrada es $<0.85$). |
| **2. Muestra Ciega de 8 Archivos en Carpetas (`sample_item` en `jardinero.py`)** | `sample_item(path)` (`jardinero.py:256-270`) toma solo los primeros 8 archivos en orden alfabético. Si una carpeta en `00_MACETA` tiene 40 archivos o mezcla documentos de dos proyectos distintos, el sistema no inventaría los archivos internos, no detecta el conflicto de destinos y propone mover toda la carpeta basándose solo en los primeros 8 archivos. | Evaluación de carpetas por **manifiesto y consenso de miembros** (cumpliendo la Estación C de `JZ-017`):<br>• Construye el inventario completo de la carpeta (conteo por extensión, marcadores de proyecto/manifiestos internos, muestras estratificadas por subcarpeta/tipo).<br>• Evalúa si todos los miembros apuntan a un único proyecto dominante (consenso $\ge 80\%$) o si existe **conflicto entre múltiples proyectos**.<br>• Si hay conflicto entre miembros, lo etiqueta explícitamente como `category = 'folder_conflict'` en `decisions` mostrando el desglose de proyectos detectados por subgrupo para decisión humana en el visor. |
| **3. Isla Desconectada en `propuestas.py` (`propuestas.sqlite3`)** | `propuestas.py` solo hace intersección de tokens del nombre del archivo contra nombres de proyectos (`_match`), sin usar `jardinero.get_contextual_proposal` ni `brain.search`, generando una segunda cola paralela pobre en evidencia que confunde al usuario en el visor frente a la bandeja `REVIEW` de `index.sqlite3`. | `propuestas.py` se integra con el motor contextual unificado (o utiliza la misma resolución estructural + Second Brain en modo 100% propuesta/solo lectura sin mutar archivos), eliminando la divergencia entre lo que sugiere la tarjeta `JZ-017` y lo que evalúa la bandeja de gobernanza `JZ-023/JZ-027`. |

---

## 3. Investigación y Diseño Requerido antes de Codificar

1. **Inspección Real de los 42 Elementos `no_extractable_text` en `index.sqlite3`:**
   - Consultar en modo de solo lectura las 47 filas actuales de `decisions` en `%LOCALAPPDATA%\JardinZen\index.sqlite3` para agrupar exactamente qué extensiones componen los 42 casos de `no_extractable_text` (cuántos `.zip`, `.3mf`, `.gcode`, `.jpg`, `.png`, `.pdf`, `.mp4`, etc.).
2. **Diseño de Extractores Estructurales Seguros (Zero-Execution):**
   - Para `.zip` y `.3mf`: usar `zipfile.ZipFile` con límite estricto de entradas y protección contra *zip-bombs* (leyendo solo nombres del directorio central y hasta 32 KB de metadatos XML/texto internos).
   - Para `.gcode`: leer solo los primeros 8 KB y los últimos 8 KB del archivo buscando líneas que comiencen con `;` (comentarios de PrusaSlicer / BambuStudio / OrcaSlicer / Cura).
   - Para imágenes/binarios con nombre descriptivo: construir una "ficha de evidencia estructural" (`[METADATOS ESTRUCTURALES]` con nombre limpio, tokens técnicos, extensión, tamaño, fechas y cabecera/EXIF básico) que permita a `get_contextual_proposal()` buscar en `brain.sqlite3` y `decision_history`, de modo que la bandeja `REVIEW` muestre una **propuesta real de Dominio/Proyecto/Destino** lista para aprobar con 1 clic en vez de `Otros / Pendiente_Revision`.

---

## 4. Límites y Reglas de Seguridad (`AGENTS.md`)

- **Nunca ejecutar archivos ni descomprimir en disco:** La inspección de `.zip`/`.3mf` ocurre estrictamente en memoria sobre los metadatos del directorio ZIP y pequeños XMLs con límite de bytes.
- **Política conservadora intacta:** Los archivos binarios puros cuya única evidencia sea el nombre seguirán requiriendo confirmación humana en la bandeja `REVIEW` (su confianza calibrada máxima sin texto primario se acota a $\le 0.82$), pero ahora tendrán **una propuesta contextual inteligente y precisa** (`proposed_domain`, `proposed_project`, `proposed_destination`) en lugar de caer todos en el basurero genérico `Otros / Pendiente_Revision`.

---

## 5. Criterios de Aceptación y Cierre

- [ ] **CA-1 (Extractores Estructurales Seguros):** `jardinero.extract()` (y un helper `extract_structural_metadata()`) extrae de forma segura manifiestos y metadatos de `.zip`, `.3mf`, `.gcode`, `.stl` (ASCII/header), imágenes (`.jpg`, `.png`) y PDFs sin texto, con límites anti-zip-bomb probados unitariamente.
- [ ] **CA-2 (Reducción Drástica de `Otros / Pendiente_Revision` en los 47 Ítems Reales):** Al re-evaluar en modo propuesta no destructivo la cola actual de 47 decisiones en `index.sqlite3`, los elementos antes huérfanos en `no_extractable_text` reciben propuestas contextuales específicas vinculadas a los proyectos reales del jardín (reduciendo los casos sin propuesta útil en $>75\%$), sin mover físicamente ningún archivo sin aprobación.
- [ ] **CA-3 (Consenso y Detección de Conflictos en Carpetas):** `sample_item()` / `analyze_folder_consensus()` inspecciona el manifiesto completo de una carpeta en la maceta, calcula el consenso por archivo y, cuando una carpeta contiene archivos de múltiples proyectos en conflicto, la retiene en `REVIEW` con `category = 'folder_conflict'` y evidencia detallada por subgrupo.
- [ ] **CA-4 (Alineación de `propuestas.py` con `JZ-017`):** `propuestas.py` enriquece su evidencia con los árboles/módulos y coincidencias del cerebro local en modo `proposal_only`, cerrando la brecha señalada en `BACKLOG.md` para `JZ-017`.
- [ ] **CA-5 (Pruebas y Gobernanza CRAIA):** Suite `tests/test_jz035_macetero_estructural.py` probando `.zip`, `.3mf`, `.gcode`, PDFs vacíos, carpetas en consenso y carpetas en conflicto; actualización de `WORLD_MODEL.md`, `BACKLOG.md`, `ROADMAP.md`, `STATE.md`, `TASKS.md`, `audits/JZ-035-AUDITORIA.md`, `audits/JZ-035-SHA256.txt` y `python brujula_hygiene.py --check` con 0 errores.

---

## 6. Prompt de Arranque / Inicialización para el Agente (Copiar y pegar en un nuevo chat)

```text
Actúa bajo el protocolo y arnés BRÚJULA (`skills/brujula-local-agent/SKILL.md`) y las invariantes de `AGENTS.md` (1 tarea = 1 ticket = 1 chat). Tu única misión en esta sesión es ejecutar y cerrar el ticket `JZ-035` definido en `tickets/JZ-035-macetero-extraccion-estructural-y-consenso.md`.

Secuencia obligatoria de trabajo:
1. [B] Búsqueda y lectura local: Lee `AGENTS.md`, `NORTHSTAR.md`, `WORLD_MODEL.md`, `tickets/JZ-017-tuberia-clasificacion-contextual.md` y `tickets/JZ-035-macetero-extraccion-estructural-y-consenso.md`. Examina `jardinero.py` (líneas 218-297 y 840-925) y `propuestas.py`.
2. [R] Razonamiento con evidencia sobre la cola real:
   - Consulta en modo de solo lectura `%LOCALAPPDATA%\JardinZen\index.sqlite3` (`SELECT src, category, human_reason, evidence, proposed_domain, proposed_project FROM decisions`) para levantar el desglose exacto de los 47 elementos actuales en `REVIEW` (especialmente los 42 en `no_extractable_text`).
   - Crea un respaldo previo verificado por SHA-256 de `index.sqlite3` y `propuestas.sqlite3` en `%LOCALAPPDATA%\JardinZen\backups\`.
3. [U/J] Implementación de extractores estructurales, consenso de carpetas y enriquecimiento de propuestas:
   - Implementa en `jardinero.py` la extracción estructural segura en memoria (con límites anti-zip-bomb) para `.zip`, `.3mf` (XML de modelo y configuración de slicer), `.gcode` (comentarios de cabecera/pie), `.stl` y fichas de metadatos para imágenes/multimedia/PDFs escaneados.
   - Modifica el flujo de `jardinero.py` para que cuando un archivo no tenga texto narrativo pero sí tenga ficha estructural/metadatos, pase por `get_contextual_proposal()` (acotando su confianza máxima a <= 0.82 si solo tiene metadatos/nombre para que siempre permanezca en `REVIEW` esperando aprobación humana, pero con una propuesta de Dominio/Proyecto/Destino real en vez de `Otros / Pendiente_Revision`).
   - Implementa el análisis de consenso por carpeta en `jardinero.py`: inventario completo de miembros, muestreo estratificado y retención automática en `REVIEW` con `category='folder_conflict'` si los archivos internos apuntan a proyectos distintos.
   - Conecta `propuestas.py` para que utilice esta evidencia enriquecida en modo estrictamente `proposal_only` (sin mutar archivos).
   - Actualiza en `index.sqlite3` las propuestas de las filas existentes en `decisions` (`status='REVIEW'`) que sigan presentes en disco para que el visor muestre inmediatamente las nuevas propuestas contextuales enriquecidas, sin mover ningún archivo.
4. [V/L] Validación y pruebas:
   - Crea `tests/test_jz035_macetero_estructural.py` en directorios temporales aislados cubriendo: `.3mf`, `.gcode`, `.zip`, imagen/PDF sin texto, carpeta con consenso y carpeta con conflicto de proyectos.
   - Ejecuta `python brujula_hygiene.py --check` y verifica todas las suites de pruebas.
5. [A] Auditoría y cierre CRAIA:
   - Mueve el ticket a `tickets/active/JZ-035-macetero-extraccion-estructural-y-consenso.md`, actualiza `WORLD_MODEL.md`, `BACKLOG.md`, `ROADMAP.md`, `STATE.md` y `TASKS.md`.
   - Documenta el antes y después de la cola de 47 decisiones en `audits/JZ-035-AUDITORIA.md`, genera `audits/JZ-035-SHA256.txt`, ejecuta `python brujula_hygiene.py --sync-repo-index`, crea el commit local y entrega el informe CRAIA de 5 líneas. Prohibido hacer push o mover archivos de las macetas sin aprobación explícita.
```
