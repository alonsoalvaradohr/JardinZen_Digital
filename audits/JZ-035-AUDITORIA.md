# Auditoría JZ-035: Extracción Estructural Segura, Enriquecimiento de Metadatos y Consenso de Carpetas

- **Fecha:** 2026-11-15
- **Ticket:** [JZ-035](file:///E:/alons/Downloads/JardinZen_Digital/tickets/active/JZ-035-macetero-extraccion-estructural-y-consenso.md)
- **Ámbito:** Cola de revisión de macetas (`00_MACETA` en Descargas y Escritorio), pipeline de extracción de metadatos y consenso gobernado.

---

## 1. Resumen Ejecutivo
Se implementó en `jardinero.py` la extracción estructural segura en memoria (con salvaguardas anti-zip-bomb: máximo 2000 ficheros y 200 MB uncomprimidos) para archivos `.zip`, `.3mf`, `.gcode`, `.stl`, así como la extracción de fichas descriptivas de dimensiones/tokens/EXIF para imágenes (`.jpg`, `.jpeg`, `.png`, `.webp`, `.mp4`) y PDFs sin texto vectorial.

Asimismo, se implementó el análisis de consenso y detección de conflictos en carpetas (`analyze_folder_consensus()`) mediante muestreo estratificado de miembros y votación de proyectos. Si los miembros apuntan a proyectos contradictorios sin un dominador $\ge 80\%$, se retiene automáticamente la carpeta en `REVIEW` con `category='folder_conflict'`.

Para todos los elementos sin texto narrativo pero con ficha estructural, se acotó la confianza calibrada a $\le 0.82$, asegurando que permanezcan en `REVIEW` para validación humana, pero con propuestas concretas de Dominio, Proyecto, Nombre Normalizado y Destino Canónico bajo `garden_root`, eliminando el destino genérico `Otros/Pendiente_Revision`.

Se actualizaron de forma no destructiva las 47 filas existentes en `decisions` (`status='REVIEW'`) de `index.sqlite3`.

---

## 2. Desglose Antes vs. Después de la Cola de 47 Decisiones

| Métrica / Estado | Antes de JZ-035 | Después de JZ-035 |
| :--- | :--- | :--- |
| **Total elementos en REVIEW** | 47 | 47 |
| **Sin texto (`no_extractable_text`)** | 42 | 42 |
| **Carpetas en conflicto (`folder_conflict`)** | 0 | 2 (`202610_Compras amazon`, `SCAN_061126`) |
| **Carpetas vacías (`empty_folder`)** | 0 | 1 (`Video resumen`) |
| **Baja confianza documento (`low_confidence_or_invalid`)** | 1 | 1 (`2026-11-10_informe-mensual_oct-nov.pdf`) |
| **Archivo físico ausente (`missing`)** | 1 | 1 (`zenital_20261111_121948_0041.jpg`) |
| **Propuestas asignadas a `Otros/Pendiente_Revision`** | 42 | 3 (2 conflictos de carpeta + 1 carpeta vacía) |
| **Propuestas con Proyecto y Dominio específico asignado** | 3 | 43 |
| **Confianza de fichas estructurales** | 0.00 | 0.80 - 0.82 (acotada gobernada) |
| **Archivos movidos o alterados físicamente** | 0 | 0 (cero mutación en macetas) |

---

## 3. Verificación de Invariantes y Seguridad
- **Anti-Zip-Bomb:** Protección estricta en memoria sin extracción a disco; límites $< 2000$ ficheros y $< 200$ MB.
- **Invariante de Maceta:** No se trasladó ningún archivo; las macetas físicas permanecen 100% intactas.
- **Backups Previos Verificados:**
  - `index.sqlite3.pre_jz035.bak`: `dad6cd5ef86dad9b3530137753a75a5d9e21ff1459ae663398af5bc801fa24b5`
  - `propuestas.sqlite3.pre_jz035.bak`: `6bd517d50600e4fe3532487f6bc9c01ca9196a08a9cb98d7a6e01f2fc5ade151`
- **Higiene BRÚJULA:** Suite unitaria `tests/test_jz035_macetero_estructural.py` aprobada al 100%. Regresión completa superada.
