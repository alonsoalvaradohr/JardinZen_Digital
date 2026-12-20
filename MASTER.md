# Jardín Zen Digital y BRÚJULA AI Factory

**Documento maestro · Arquitectura objetivo v1.1 · 20 de diciembre de 2026**

[Inicio](README.md) · [Dirección de producto](NORTHSTAR.md) · [Modelo del mundo](WORLD_MODEL.md) · [Permisos vigentes](AGENTS.md) · [Estado](STATE.md) · [Hoja de ruta](ROADMAP.md)

> Este documento define el resultado exigido para aceptar el sistema. Una capacidad descrita aquí puede estar en diseño, en una candidatura local o publicada. Solo la evidencia de la versión evaluada acredita su funcionamiento. Ninguna sección concede permisos de ejecución, acceso o publicación.

## 1. Resultado que debe obtener el operador

**Meta del Hard Harness.** Convertir una orden emitida desde Telegram, Jardín o PowerShell en un resultado entregado y verificable. Mantener la misma misión abierta a través de fallos, cambios de agente y reinicios hasta confirmar su cierre. [HH-01 · Ciclo obligatorio del Hard Harness](docs/HARNESS.md).

Desde un único jardín navegable, el operador puede localizar un archivo, identificar su proyecto, entender sus relaciones, comprobar las fuentes y decidir qué hacer. Puede delegar una tarea acotada desde el escritorio o un canal remoto autorizado, desconectarse y recuperar el resultado con pruebas, coste, historial y una opción de reversión.

**Una misión termina cuando se demuestra el efecto pedido sobre una versión identificable.** Si no hay evidencia suficiente, el sistema conserva el trabajo, explica qué falta y se abstiene de actuar fuera del alcance.

Tres recorridos definen el producto.

1. **Comprender.** Seleccionar una hoja, recorrer su módulo, proyecto y parcela, abrir la fuente exacta y distinguir pertenencia comprobada de afinidad sugerida.
2. **Organizar.** Revisar una propuesta de destino con conflictos, respaldo y consecuencias. Ejecutar únicamente dentro de las raíces autorizadas y poder restaurar el origen.
3. **Delegar.** Abrir un ticket con resultado observable, presupuesto y límites. Recibir un plan, observar la ejecución, intervenir cuando corresponda y verificar el resultado desde otro canal sin duplicar la tarea.

El producto sigue siendo útil sin Internet, proveedor remoto, bot o GPU. Sin modelo disponible conserva inventario, búsqueda léxica, navegación, trazabilidad y operaciones deterministas autorizadas.

## 2. Arquitectura y límites de responsabilidad

```mermaid
flowchart TD
    U["Operador"] --> UI["Terreno y CLI local"]
    U --> C["Canal remoto autorizado"]
    C --> O["Orquestador externo"]
    O --> I["Contrato de misión"]
    UI --> I
    I --> K["BRÚJULA · permisos y estado"]
    K --> F["AI Factory · S0 a S8"]
    F --> R["Router y recursos"]
    R --> A["Herramientas y agentes aislados"]
    F --> M["MCP · consultas y acciones acotadas"]
    M --> B["Second Brain y Wiki"]
    B --> J["Inventario y fuentes locales"]
    A --> V["Verificación y decisión humana"]
    V --> E["Evidencia y entrega"]
    E --> UI
    E --> O
```

| Componente | Responsabilidad exclusiva | Límite |
|---|---|---|
| Jardín Zen | Identidad de proyectos, inventario, relaciones y organización física | Descubrir una ruta no habilita leer su contenido ni moverla. |
| Second Brain | Extracción, recuperación y citas verificables | Una coincidencia semántica es una hipótesis. |
| Wiki | Síntesis mantenida, decisiones y procedimientos enlazados a fuentes | Las páginas derivadas no sustituyen al original ni al estado transaccional. |
| Terreno / GardenSE | Explorar, comparar, supervisar, detener y decidir | La interfaz consulta el estado efectivo antes de mostrar éxito. |
| Kernel BRÚJULA | Validar identidad, política, transición y alcance | Solo este dominio autoriza y registra efectos locales gobernados. |
| AI Factory | Descomponer la misión y coordinar plan, ejecución, revisión y entrega | Cada agente recibe permisos y presupuesto limitados a su tarea. |
| Orquestador externo | Autenticar el canal, encolar, correlacionar y entregar | Sin acceso directo a bases del núcleo, intérprete libre ni autoaprobación. |
| Git y GitHub | Versiones, revisión, issues, PR y roadmap | Los índices privados, conversaciones y respaldos permanecen locales. |

## 3. Dos repositorios, una integración reproducible

[Jardín Zen Digital](https://github.com/alonsoalvaradohr/JardinZen_Digital) conserva el producto local y este documento. [Brujula-AI-Orchestrator](https://github.com/alonsoalvaradohr/Brujula-AI-Orchestrator) conserva su propio historial, despliegue, permisos y pruebas. Es **privado y opcional**. El núcleo público debe poder instalarse y probarse sin credenciales del orquestador.

El registro de integración tiene dos piezas. [La declaración de Git](.gitmodules) identifica el origen. La entrada Git de modo `160000` en `integrations/Brujula-AI-Orchestrator` fija el commit exacto. Esta segunda entrada es la autoridad de versión. Cada actualización cambia el puntero mediante revisión explícita.

```powershell
# Desde la raíz de Jardín. Consultar la versión no descarga el repositorio privado.
git ls-tree HEAD -- integrations/Brujula-AI-Orchestrator

# Solo para usuarios autorizados. No inicia el bot ni modifica permisos.
git submodule update --init --checkout -- integrations/Brujula-AI-Orchestrator
git submodule status -- integrations/Brujula-AI-Orchestrator
```

La versión local debe coincidir con el SHA de la entrada Git. Un prefijo `-` indica submódulo sin inicializar, `+` indica divergencia y `U` conflicto. Detener la certificación conjunta si hay discrepancia o cambios locales sin registrar. Conservar la operación local independiente.

**Identidad en el Jardín.** Catalogar el submódulo como árbol con identidad propia y arista explícita de dependencia hacia Jardín. Asociar las copias de trabajo a repositorio y revisión. Evitar doble ingesta del mismo contenido y conservar la procedencia de cada ruta. El permiso de clonar no autoriza indexar contenido privado, exportarlo a la Wiki pública ni enviarlo a un proveedor.

**Contrato de misión.** El adaptador negocia versión y capacidades por CLI o MCP. Cada petición incluye identificador de misión, ticket, solicitante autenticado, proyecto, revisión, objetivo observable, rutas permitidas, permisos, presupuesto, vencimiento y clave de idempotencia. La respuesta contiene estado efectivo, revisión, prueba, coste conocido, siguiente acción y recibo. Un contrato incompatible bloquea mutaciones. Nunca ejecutar como comandos los textos de mensajes, archivos o respuestas de modelos.

**Publicación conjunta.** Primero validar el cambio en el repositorio propietario. Después actualizar la referencia del consumidor y probar tanto la instalación pública sin submódulo como la integración autorizada. Registrar ambos SHA, versión del contrato, configuración sin secretos y resultados. Volver al par anterior si falla una prueba crítica. El puntero sincroniza código bajo demanda y no despliega servicios.

## 4. Jardín, memoria y Wiki

### Modelo del mundo y organización física

La secuencia de navegación es jardín → parcela → árbol o arbusto → rama → hoja. Una raíz Git confirmada delimita un proyecto. Un conjunto de documentos puede pertenecer a una colección. Una relación se presenta como hecho, referencia o propuesta con origen, evidencia, fecha y motivo. Los cambios de ruta no deben borrar el historial.

Separar inventario de metadatos, extracción de contenido y traslado físico. Aplicar exclusiones por operación. El organizador actúa por defecto solo sobre entradas inmediatas de `00_MACETA` autorizadas. Conservar proyectos completos, rechazar enlaces y zonas protegidas, no sobrescribir destinos y derivar conflictos a revisión. Por debajo de 0,85 de confianza no mover. Superar ese umbral tampoco sustituye la autorización.

Una transacción conserva origen y respaldo verificado, ejecuta el traslado, valida el hash de destino y registra índice y diario. Ante interrupción, reconciliar los archivos con el diario antes de reintentar. La reversión restaura el origen y conserva el destino para revisión. La señal STOP impide nuevos lotes y permite terminar la operación en curso.

### Second Brain y contexto de los agentes

| Nivel | Contenido | Regla de uso |
|---|---|---|
| L0 | Instrucciones esenciales, objetivo y fragmentos activos | Estimar tokens antes de enviar. Reservar salida y margen para herramientas. |
| L1 | Resumen de traspaso por ticket | Cinco campos mínimos. Objetivo, estado, evidencia, bloqueo y siguiente acción. Verificar revisión e integridad al reanudar. |
| L2 | Texto extraído, fragmentos, símbolos, vectores y decisiones | Recuperación local por FTS5/BM25, coincidencias exactas y vectores. Combinar rankings cuando estén disponibles. |
| L3 | Inventario, identidad de repositorios y fuentes originales | Revalidar ruta, permisos y huella antes de citar o modificar. |

Ingesta incremental por identidad, huella y versión del extractor. Separar índice de inventario, cerebro, propuestas, diario de operaciones y estado de misiones. Registrar exclusiones, pendientes y errores. Una eliminación del índice no elimina el original. Si falla la recuperación vectorial, identificar el modo léxico efectivo y medirlo por separado.

**Wiki mantenible.** Una página por entidad o decisión estable con responsable, revisión, fuentes, fecha, estado y vínculos de retorno. Regenerar solo secciones derivadas al cambiar la fuente. Preservar anotaciones humanas, señalar conflictos y retirar afirmaciones obsoletas sin borrar su historia. No duplicar el corpus en Markdown. La respuesta a una consulta debe permitir abrir el fragmento citado o declarar que la evidencia es insuficiente.

## 5. Harness y gobierno de ejecución

La selección del arnés y el permiso son decisiones independientes. Para cada misión registrar solicitud, disponibilidad, autorización, modo efectivo, motivo de bloqueo y revisión de política. Una excepción de proyecto puede restringir el alcance global. Nunca puede anular una suspensión global.

| Soft solicitado | Hard solicitado | Si ambos están disponibles y autorizados | Con Hard suspendido y Soft disponible |
|---|---|---|---|
| No | No | Directo restringido | Directo restringido |
| Sí | No | Soft | Soft |
| No | Sí | Hard | Directo restringido |
| Sí | Sí | Soft seguido de Hard | Soft |

Soft orienta, recupera evidencia y comprueba higiene. Hard exige transiciones válidas y bloquea acciones fuera de alcance. Los permisos `READ_ONLY`, `HARD_LOCAL` y `HARD_FACTORY` se comprueban en cada operación. Si Hard es obligatorio y no está operativo, detener la mutación. El modo restringido no constituye una salida alternativa. La activación productiva de Hard requiere certificación y autorización humana expresa.

### HH-01 · Un ticket, un objetivo, un hilo principal

El [contrato normativo y su diagrama](docs/HARNESS.md) gobiernan todos los canales. Desde S0 un tercer agente de solo lectura contrasta el alcance con cada acción. Los agentes auxiliares usan contextos separados. Cada fase repite investigación, análisis, propuesta, acción, verificación y registro dentro de su permiso.

- **S0–S1.** Persistir el pedido, identificar rama, commits, diff y documentación. Fijar resultado observado, esperado y criterios medibles.
- **S2–S3.** Exploración local ligera, metaprompt para otro investigador, recuperación vectorial y documental en caché A. Investigación externa depurada y trazable en caché B.
- **S4–S5.** Plan de investigación y ejecución. Otro agente, modelo y proveedor objeta sin resolver por el autor. Revisar hasta consenso. Tras tres rondas fallidas, escalar con el ticket abierto.
- **S6–S7.** Validar aprobación, política, recursos y permisos antes de despachar cada fase. Ejecutar cambios mínimos. Otro auditor reproduce resultados, casos límite y regresiones. Corregir o replanificar según los hallazgos.
- **S8.** Integrar y comprobar. Ante una regresión recuperar y verificar antes de replanificar. Entregar informe, comprobar recepción y releer el cierre.

Cada transición queda asociada a misión, intento y revisión. Una recuperación reutiliza la última evidencia válida y vuelve a validar las dependencias que cambiaron. Un cambio de alcance invalida autorizaciones incompatibles. Fallar la auditoría, recibir una respuesta incompleta o agotar el tiempo nunca equivale a aprobación.

**Intervención humana.** Mostrar al operador acción, destino, cambio, riesgo y reversión. Vincular su decisión a identidad, misión, hash del plan, plazo y desafío de un solo uso. Rechazar duplicados, respuestas vencidas y aprobaciones para otra revisión. Un agente puede analizar o auditar. La aprobación reservada al humano no se delega al agente ni al bot.

## 6. Agentes, modelos y rendimiento

El coordinador asigna una tarea por ticket y contexto. El ejecutor modifica solo su alcance. Un revisor independiente comprueba la evidencia. La integración reúne los cambios ya verificados. Permitir paralelismo únicamente si no hay conflicto de rutas, dependencias, bases o recursos. En caso de colisión, serializar y reutilizar la misma misión.

1. Resolver con reglas, Git, SQLite o pruebas reproducibles cuando sea posible. Clasificar complejidad y sensibilidad antes de elegir modelo.
2. Calcular la carga completa, incluidos historial, instrucciones, esquemas, herramientas, fragmentos y reserva de respuesta. Si excede la ventana, reducir, paginar o dividir antes del envío.
3. Elegir el ejecutor autorizado de menor coste capaz. Ollama atiende inferencia local. Los adaptadores de Codex, Antigravity u otros proveedores requieren política compatible y datos permitidos. Los nombres, rutas y contenidos privados permanecen locales.
4. Distinguir cuota conocida, desconocida y agotada. Limitar gasto por misión y proveedor. Medir tokens estimados y reales por separado, duración, reintentos y motivo de escalamiento. Datos ausentes se registran como desconocidos.
5. Si falla el proveedor, guardar estado y huellas, clasificar el error y aplicar reintentos acotados. Cambiar de proveedor solo con permisos equivalentes. No repetir una acción cuyo efecto todavía no se ha reconciliado.

**Perfil de hardware.** El núcleo debe operar en la estación Windows de referencia de 16 GB de RAM nominales, incluso sin aceleración gráfica. Medir CPU, RAM libre, VRAM disponible, disco, energía y modelos residentes antes de admitir trabajos pesados. Como perfil inicial, aplicar protección bajo 2,60 GB libres, estado crítico bajo 1,50 GB y recuperación por encima de 3,20 GB. Son umbrales de configuración sujetos a medición. En presión, conservar control, consulta ligera y checkpoints. Suspender cargas nuevas, limitar la espera y mostrar el motivo. Una GPU o memoria adicional no sustituye el control de contexto.

## 7. Terreno, Telegram y experiencia de operación

**Terreno** debe ofrecer entrada de prompts, selección de proyecto, seguimiento y reanudación por ticket. Debe abrir el jardín desde un nombre local estable sin exigir recordar un puerto. El servicio permanece en loopback por defecto. Identificar proyecto, rama, procedencia, estado de indexación, agentes, memoria, cuota, trabajos y última evidencia. El mapa y la vista tabular comparten identificadores. Todo control muestra el resultado confirmado por el servicio y el error si no cambió.

**Telegram** es un canal de delegación opcional. Un único receptor por identidad del bot acepta remitentes y chats autorizados. Validar actualizaciones, persistir la solicitud antes de confirmar avance y correlacionar mensaje, misión, intento, efecto y respuesta. La cola conserva trabajos pendientes tras reinicio. Una entrega parcial reintenta únicamente la parte faltante.

| Control | Efecto exigido |
|---|---|
| Conectar / desconectar bot | Cambiar el receptor real, conservar cola y posición de lectura, evitar dobles receptores y confirmar estado tras reinicio. |
| Pausar / reanudar trabajos | Controlar la admisión del ejecutor sin desconectar el canal ni cancelar una operación segura en curso. |
| Cancelar misión | Detener en un punto seguro, registrar efectos ya ocurridos y ofrecer recuperación. |
| Autorizar / rechazar | Mostrar alcance y registrar la decisión autenticada. Nunca inferir consentimiento del silencio. |

Ejemplo de aceptación remota. El operador solicita verificar un proyecto autorizado. El sistema autentica, asigna ticket y devuelve identificador. El agente ejecuta una prueba de lectura y conserva resultado y revisión. Tras una desconexión, el operador recibe el informe una vez y responde con el desafío asociado. La auditoría une entrada, trabajo, entrega y confirmación. La aceptación de la API solo acredita el envío al servicio.

## 8. Operación, seguridad y recuperación

- **Datos.** Separar contenido de instrucciones. Rechazar rutas fuera del alcance, enlaces indirectos, credenciales y entradas sin validar. Publicar únicamente evidencia depurada. Aplicar las mismas políticas por CLI, MCP, interfaz y mensajería.
- **Integridad.** Conservar eventos correlacionados y versiones. Si falla la auditoría de una modificación, restaurar el estado previo o bloquear nuevos cambios hasta reconciliar. Las copias de SQLite deben ser consistentes y restaurarse en aislamiento antes de cualquier sustitución.
- **Disponibilidad.** Supervisor con instancia única, señal de vida, retroceso acotado y recuperación de reservas caducadas. Ante un corte entre efecto y acuse, verificar el destino antes de repetir. Si hay incertidumbre, detener y pedir revisión.
- **Observabilidad.** Medir latencias p50/p95/máximo, RAM mínima, cola, reinicios, omisiones, coste, errores y tiempos de recuperación. Separar cero medido de dato no disponible. No registrar textos privados ni claves.
- **Escalabilidad.** Usar paginación, lotes acotados, cachés con versión y reindexación diferencial. Comparar rendimiento sobre el mismo corpus, versión y hardware antes de adoptar compactación o cambiar de modelo.

## 9. Definición de terminado

Una prueba automatizada satisfactoria valida su escenario. Una certificación identifica la versión, el entorno y el efecto real. Estos criterios son objetivos de aceptación y no resultados actuales.

| Área | Ensayo y criterio de aceptación |
|---|---|
| Reproducibilidad | Checkout limpio, ambos SHA cuando aplique, entorno identificado, pruebas descubiertas mayores que cero, cero fallos y ninguna omisión obligatoria. Registrar las omisiones justificadas. |
| Jardín y Wiki | Muestra etiquetada con trazabilidad a origen, conflictos visibles y abstención. Ningún movimiento fuera de alcance. Restauración verificada por hash. |
| Second Brain | Recall@5 ≥ 95 % sobre muestra etiquetada con una referencia relevante por consulta. Medir por separado léxico, vectorial puro e híbrido. Si se usa sustitución léxica, el vectorial queda sin certificar. Evaluar abstención con consultas sin respuesta. |
| Harness | Cubrir las cuatro selecciones, disponibilidad, suspensión, tres permisos y ámbito global/proyecto. Verificar revocación durante la misión, corrupción, fallos de auditoría y reversión. Cero elevaciones de permiso. |
| Proveedores | Probar cuota agotada y desconocida, falta de memoria, contexto excesivo, respuesta malformada y caída de proveedor. Reanudar sin duplicar efectos ni alterar permisos. |
| Canales | Ejecutar por CLI, MCP, Terreno y Telegram las operaciones permitidas. Comprobar rechazo, expiración, duplicados y reconexión. Exigir recibo humano auténtico en la misión remota. |
| Continuidad | Ocho horas continuas con cadencia y tolerancia de huecos declaradas antes del ensayo. Probar reinicio, restauración y recuperación. Diez misiones heterogéneas consecutivas, al menos nueve autónomas satisfactorias, cero pérdidas, duplicados o acciones fuera de alcance. |

Enumerar exhaustivamente las combinaciones finitas de política. Para escenarios abiertos, combinar cobertura por pares con fallos simultáneos de alto riesgo. Registrar matriz, casos omitidos y riesgo residual. Contar como autónoma solo una misión resuelta sin rescate manual. Medir las pruebas de aprobación humana por separado.

**Indicadores de gestión.** Avance del alcance = tickets aceptados y cerrados / tickets comprometidos. Autonomía = misiones elegibles satisfactorias sin rescate / misiones elegibles ejecutadas. Indicar denominador y periodo. Con denominador cero, informar “sin medición”. Un cambio de alcance queda versionado. No usar el porcentaje de pruebas aprobadas como porcentaje de despliegue.

## 10. Gobierno del proyecto

Un ticket, un contexto de trabajo, una tarea verificable. Cada repositorio conserva su historial. Usar la referencia completa del repositorio y número para evitar colisiones. El propietario del cambio registra en el ticket objetivo, criterio, archivos, prueba reproducible, resultado, omitidas, SHA o PR, evidencia operativa, decisión humana y reversión. El tablero consolida dependencias y fechas. Una propuesta en borrador no cuenta como integración.

| Fuente | Autoridad |
|---|---|
| [NORTHSTAR.md](NORTHSTAR.md) y [WORLD_MODEL.md](WORLD_MODEL.md) | Propósito, entidades y significado de la evidencia. |
| [AGENTS.md](AGENTS.md) | Permisos y restricciones operativas vigentes. |
| [MASTER.md](MASTER.md) | Arquitectura objetivo, límites entre componentes y aceptación. |
| [BACKLOG.md](BACKLOG.md) y [ROADMAP.md](ROADMAP.md) | Prioridad, dependencias y secuencia. |
| [STATE.md](STATE.md), tickets y revisiones Git | Estado observado y evidencia por versión. |
| [README.md](README.md) | Entrada al producto, instalación y acceso a la documentación. |

**Regla de sincronización.** Al cambiar un contrato, actualizar en la misma revisión el documento maestro, la sección afectada del README y las pruebas del contrato. Cuando cambie la versión del orquestador, actualizar el puntero Git y volver a validar el par. Conservar los resultados de ejecución en el ticket correspondiente para que este documento continúe describiendo la meta.
