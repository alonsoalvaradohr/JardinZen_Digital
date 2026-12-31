# JZ-FUS-003 — Inventario Exhaustivo y Árbol de Hubs de Autodesk Fusion 360 en LaTeX/PDF
Fecha: 2026-11-30  
Prioridad: P1 · Tipo: Infra / Docs / Governance · Estado: queued  
Regla BRÚJULA: 1 tarea = 1 ticket = 1 chat (sin mutaciones fuera del alcance)

---

## 1. ENTORNO Y RECURSOS (EN LA MESA)
- **Repositorio de Destino:** `I:\My Drive\Labot-Private-Records-Vault\engineering-confidential\software-repositories-legacy\03_Repositorios_Git_Produccion\LaBot-Venue-System-Documentation`
- **Rama Git:** `master` / `main` (o rama de trabajo `docs/fusion-hardware-inventory`)
- **Fuentes Canónicas de Datos (Obligatorias, Modo Solo Lectura):**
  1. `C:\Users\alons\.gemini\antigravity-cli\brain\2a0f484c-a576-4d84-8baf-ea9b60654a2f\INVENTARIO_REGULARIZACION_FUSION_JZ-FUS-002.md` (Inventario tabular y auditoría consolidada de 879 archivos).
  2. `E:\alons\Downloads\Fusion repositorio.txt` (Auditoría de 71 carpetas/254 archivos del Hub Activo y 58 carpetas/625 archivos del Hub Bryan).
  3. `C:\Users\alons\LaBot-Venue-System_canonical_workspace\hardware\docs\zero-to-hero-hardware\internal\FUSION_EVIDENCE_LEDGER.md` (Ledger de confirmación en nube y metadatos de Project ID `202605211094041206`).
  4. `E:\alons\Downloads\ArbolDaniBotNube.docx` (Árbol ontológico proyectado y nomenclatura estandarizada).
  5. `E:\alons\Downloads\ParametrosGlobales.docx` (Esqueletos maestros y variables globales paramétricas).
  6. `E:\alons\Downloads\Informe_Tecnico_Regularizacion_Fusion_Labot.pdf` (Mandato legal de regularización de licencias y propiedad intelectual).
  7. `C:\Users\alons\AppData\Local\Autodesk\Autodesk Fusion 360\YVW6P9EGJXLL\logs\AppLogFile20261129T143552.log` (Metadatos reales de autenticación del Hub personal `gmail2894721` y entitlement estudiantil).

---

## 2. OBSERVACIÓN ACTUAL (LO QUE VEO HOY, CON UN NÚMERO)
- En el repositorio `LaBot-Venue-System-Documentation`, los documentos LaTeX técnicos existentes (`docs/HRS_CryoNode/main.pdf`, `docs/HRS_Kinetix/main.pdf`, `docs/SRS_HRS_Kinetix_Vision/main.pdf`, `output/pdf/main.pdf`) se concentran en requerimientos de hardware electrónico (HRS), firmware, protocolos ISO y software, conteniendo **0 páginas** dedicadas al inventario exhaustivo, árbol jerárquico o gestión de los Hubs de Autodesk Fusion 360.
- La única mención en LaTeX se encuentra fragmentada en la presentación de diapositivas (`presentation/main.tex`, 14 diapositivas Beamer), donde solo se citan lineamientos conceptuales de gobernanza y capturas visuales, remitiendo en notas al pie al archivo `FUSION_EVIDENCE_LEDGER.md`.
- No existe un documento formal compilado en LaTeX/PDF que consolide el inventario exacto de los **dos universos en la nube (879 entradas brutas)**, discriminando las **524 piezas/ensambles nativos** frente a los **355 componentes comerciales COTS**, ni el árbol jerárquico de carpetas de los Hubs involucrados.

---

## 3. OBJETIVO OBSERVABLE (LO QUE TIENE QUE PASAR — METAS SMART)
Elaborar, estructurar y compilar un documento técnico formal en **LaTeX (`.tex`) con salida ejecutable en PDF (`.pdf`)** en el repositorio `LaBot-Venue-System-Documentation`, titulado:  
**"Catálogo e Inventario Maestro de Activos CAD en Autodesk Fusion 360: Jerarquía de Hubs, Árbol de Ensambles y Matriz de Componentes Nativos vs. COTS"**.

El documento debe satisfacer con exactitud verificable los siguientes requerimientos numéricos y estructurales:
1. **Padrón Cuantificado Exacto:**
   - Detallar exactamente las **879 entradas brutas** auditadas en Autodesk Fusion 360.
   - Desglosar el **Hub Activo (LaBot Team / Project ID `202605211094041206`):** **71 carpetas** y **254 archivos** (252 diseños CAD `.f3d` y dibujos `.f2d`, 1 `.csv`, 2 `.png`).
   - Desglosar el **Hub Histórico (Repositorio Bryan / Personal Hub):** **58 carpetas** y **625 archivos** (550 diseños `.f3d`, 52 dibujos `.f2d`, 4 `.csv`, 13 imágenes `.art`, 6 `.htm`).
2. **Discriminación Estricta COTS vs. Diseños Nativos:**
   - Matriz completa de las **524 piezas y ensambles nativos propietarios** sujetos al acuerdo de cesión de derechos patrimoniales (150 en Hub Activo + 374 en Hub Bryan).
   - Matriz separada de los **355 componentes comerciales COTS** (104 en Hub Activo + 251 en Hub Bryan) adquiridos por catálogo (perfiles Misumi, motores StepperOnline NEMA, rieles Hiwin MGN12H, poleas Gates GT2/GT3, tornillería McMaster-Carr, módulos FUYU, Crowpanel HMI, sensores ToF, electrónica comercial).
3. **Secciones Obligatorias del Documento LaTeX:**
   - **Sección 1: Arquitectura y Topología de los Hubs en la Nube:** Mapeo de cuentas, Hub personal (`gmail2894721`), Hub Bryan, Project ID `202605211094041206`, y especificación del nuevo Hub Corporativo propuesto (`[PRJ]` vs `[LIB] GLOBAL_ENGINEERING_ASSETS`).
   - **Sección 2: Árbol Jerárquico Completo de Ensamble (Diagrama TikZ / Forest / Dirtree):** Visualización vectorial del árbol maestro (desde `DANIBOT v54/v86` y `CMU_MasterAssembly_Main_ASSEMBLY v7` hasta nivel de componente).
   - **Sección 3: Inventario Tabular Exhaustivo por Módulos:**
     - Módulo 01: Floor and Base (Deck, Floorframe).
     - Módulo 02: Frame and Sides (Postes, esquineros).
     - Módulo 03: X-Axis (Gantry X, motor mounts, tensores).
     - Módulo 04: Y-Axis (Gantry Y, Omega Drive).
     - Módulo 05: Z-Axis (Eje vertical criogénico, actuador FUYU FSK30, efector final).
     - Módulo 06: Roof & Enclosure (Estructura de techo, paneles acrílicos).
     - Módulo 07: Electronics & Enclosure (Riel DIN, gabinetes, soportes Crowpanel/Mega/ESP32).
     - Módulo 08: CryoNode (Cámara de vacío, internal bag, manifolds, contenedores).
     - Módulo 09: ScanNode (Cámaras Arducam IMX519, óptica, monturas).
   - **Sección 4: Matriz de Trazabilidad, Duplicados y Colisiones:** Tabla forense de colisiones críticas (`ParametricGripper2.0`, `04_DB_Y_AXIS_ASSEMBLY`, `06_ROOF_ASEEMBLY`).
   - **Sección 5: Protocolo de Regularización de Licencias y Plan de Migración:** Matriz de cesión Bryan/Alonso $\rightarrow$ Labot y directrices de importación limpia de COTS sin enlaces fantasma.

---

## 4. FRONTERAS Y ALCANCE
- **PUEDE CREAR / MODIFICAR:**
  - Nueva carpeta o sección de documentación en `I:\My Drive\Labot-Private-Records-Vault\engineering-confidential\software-repositories-legacy\03_Repositorios_Git_Produccion\LaBot-Venue-System-Documentation\docs\CAD_Fusion_Master_Inventory\` (ej. `main.tex`, tablas de inventario en `tables/`, árboles TikZ en `figures/`, o como un apéndice/capítulo dedicado).
  - Scripts locales auxiliares de compilación o validación en `scratch/`.
- **NO TOCAR:**
  - Archivos existentes de firmware, código fuente o configuraciones CI/CD (`.github/`).
  - Documentos existentes de `docs/HRS_*` salvo inclusión de referencias cruzadas autorizadas.
  - No mover, renombrar ni alterar archivos en las carpetas de origen de Google Drive ni en Fusion 360 en la nube.

---

## 5. CRITERIOS DE TERMINACIÓN Y SALIDA
- **Prueba en PC:** Compilación limpia mediante `latexmk` o `pdflatex` / `xelatex` que genere el PDF completo sin errores críticos (`0 errors`).
- **Verificación de Cifras:** El PDF debe reflejar fielmente las cifras auditadas (879 archivos totales, 524 diseños nativos, 355 COTS, 254 en Hub Activo, 625 en Hub Bryan).
- **Handoff BRÚJULA:** Commit local en el repositorio de documentación y reporte canónico de 5 líneas (`OBJETIVO`, `PUNTO`, `VISTO`, `CAUSA`, `SIGUIENTE`).
- **Cortacircuitos:** 15 minutos sin generación de estructura o >60% de contexto consumido = detenerse y solicitar datos faltantes.
