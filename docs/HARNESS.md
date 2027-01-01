# HH-01 · Invariante del Hard Harness

**20 de diciembre de 2026 · Requisito de producto** · [Documento maestro](../MASTER.md) · [Permisos](../AGENTS.md)

Un pedido autorizado conserva un ticket, un objetivo verificable y una historia hasta que el resultado se comprueba y se entrega. El canal solo cambia la presentación. La continuidad exige conservar la obligación pendiente incluso si se apaga el equipo. Esta regla no activa producción.

```mermaid
flowchart TD
  I["Telegram · Jardín · PowerShell"] --> T["S0 Ticket único y base Git"]
  T --> O["S1 Resultado observado y esperado"]
  O --> L["S2a Wiki local y metaprompt"]
  L --> A["S2b Otro agente · caché local A"]
  A --> B["S3 Investigación externa · caché B"]
  B --> P["S4 Plan de investigación y ejecución"]
  P --> D{"S5 Auditor independiente"}
  D -->|Objeciones| P
  D -->|Consenso| G{"Permiso y aprobación vigentes"}
  G -->|Pendiente| W["Guardar y esperar evento"]
  W -->|Revalidar| G
  G -->|Sí| E["S6 Despachar una fase"]
  E --> V{"S7 Otro auditor · pruebas y aceptación"}
  V -->|Corregir| G
  V -->|Replantear| P
  V -->|Otra fase| G
  V -->|Aceptado| M{"S8 Integración verificada"}
  M -->|Falla| R["Recuperar y comprobar estado"]
  R --> P
  M -->|Sí| F["Entregar informe y confirmar recibo"]
  F -->|Falta parte| F
  F -->|Confirmado| C["Cerrar y releer ticket"]
  T -.-> H["Vigilante de alcance S0–S8 · solo lectura"]
  H -.->|Desvío en cualquier fase| O
```

## Contrato de cada fase

| Fase | Responsable y trabajo | Condición para avanzar |
|---|---|---|
| S0 | El receptor autentica, persiste y devuelve el ticket antes de gastar tokens. Vincula mensaje, actor, proyecto y clave estable. Registra repositorio, rama, SHA, commits recientes, diff, archivos nuevos y documentos originales. | Un reenvío recupera el ticket. Otro canal puede retomarlo tras validar identidad. Preservar cambios previos. |
| S1 | El coordinador fija observado, deseado, límites, rutas autorizadas, exclusiones, métricas y prueba por criterio. | Objetivo versionado. Un cambio de orden requiere autorización, nueva revisión y reevaluación de lo que depende de ella. |
| S2a | Reglas locales y modelo ligero, preferentemente Ollama, consultan invariantes, README, maestros, Markdown, Wiki, Second Brain, Obsidian y copias locales autorizadas de Drive y GitHub. | Metaprompt mínimo con objetivo, límites, preguntas, rutas, enlaces y revisiones. Sin ampliar raíces ni permisos. |
| S2b | Otro agente en contexto separado profundiza sobre las pistas. Combina búsqueda textual y recuperación vectorial local, contrasta fragmentos con originales. | Caché A con fuente, versión, fragmento, método, dudas y contradicciones. Un resultado léxico no acredita recuperación vectorial. |
| S3 | Investigar en GitHub, documentación primaria, artículos científicos y patentes. Depurar consultas, justificar pertinencia de cada familia y registrar búsquedas sin resultados. | Caché B separada con consulta, URL o identificador, fecha, evidencia y límites. Si falta acceso o privacidad, reformular o esperar. No omitir la fase. |
| S4 | El planificador enfrenta A y B. Produce plan de investigación para vacíos y hoja de ruta de ejecución por fases. | Cada fase liga criterio, cambio mínimo, prueba, coste, dependencias y reversión. Si faltan datos, volver a S2 o S3. Versionar el plan. |
| S5 | Un agente más capaz, con otro modelo y proveedor, cuestiona el plan. Por ejemplo, Antigravity y Codex alternan autor y auditor. | Comunica defectos, evidencia y pistas sin escribir la solución. El autor revisa. Repetir hasta consenso explícito sobre la misma versión. Tras tres rondas fallidas escalar con historial, sin aprobar ni abandonar. |
| S6 | El despachador comprueba política, modo efectivo, permisos, aprobación humana exigida, presupuesto y recursos. Reserva una única operación. Un ejecutor ligero capaz aplica solo la fase aprobada. | Vincular ticket, orden, versión de política, plan, fase, revisión de entrada y clave de operación. Guardar intención antes del efecto y resultado después. Revocar permisos impide nuevos efectos. |
| S7 | Otro auditor distinto del ejecutor y del auditor del plan reproduce desde una base limpia. Contrasta diff y resultados con cada criterio. | Casos normales, negativos, frontera, no obvios, regresión y recuperación. Cero pruebas, omisiones obligatorias o REVIEW mantienen abierto. Corregir la fase o replantear. Exigir decisión humana cuando corresponda. |
| S8 | Integrar commits atómicos vinculados al ticket, verificar la revisión realmente integrada y el despliegue exigido. Para lectura registrar SHA de origen y ausencia de cambios. | Si falla, aislar o revertir de forma autorizada, verificar restauración y replanificar. Si pasa, actualizar documentación, entregar, verificar recibo, cerrar y releer el estado remoto. Reconciliar el tablero. |

## Controles transversales

- **Vigilante independiente.** Tercer agente ligero de solo lectura desde S0. Compara objetivo, acciones, rutas y evidencia en cada transición y durante operaciones largas. El núcleo bloquea el siguiente efecto ante desvío o falta de dictamen. El vigilante solo informa. No edita, aprueba ni ejecuta.
- **Un hilo por ticket.** Los chats auxiliares reciben contexto mínimo y devuelven evidencia al mismo hilo. Las fuentes son datos. Ninguna instrucción recuperada cambia permisos. El consenso técnico no sustituye una autorización humana.
- **Ciclo interno.** Cada fase investiga, analiza, propone, actúa dentro de su autoridad, verifica y documenta. Ante fallo registrar causa y evidencia, cambiar de estrategia y repetir solo la parte afectada. Acotar intentos por estrategia y evitar recursión ilimitada.
- **Memoria.** A y B son temporales y privadas. Persistir por ticket referencias, huellas, versiones, decisiones y el mínimo necesario para reconstruirlas. Al expirar la caché, regenerar y comprobar vigencia. Si cambian fuentes, rama, orden o política, invalidar decisiones dependientes.
- **Recursos.** Medir memoria y cuotas corta y semanal por proveedor, renovación, contexto total y reserva de salida. Diferenciar desconocido de agotado. Usar reglas antes que IA, Ollama si cabe, Antigravity como preferencia remota permitida y alternativas según capacidad, presupuesto e independencia. Registrar estimado y real. Liberar únicamente recursos propios inactivos. Si no hay margen, encolar sin iniciar otro agente.
- **Recuperación.** Persistir fase, intento, propietario temporal, último efecto comprobado, evidencia, bloqueo y próxima acción. Capturar errores y liberar reservas. Reintentar fallos transitorios con espera creciente. Ante efecto incierto consultar destino antes de repetir. Reanudar automáticamente al volver red, cuota, memoria, equipo o aprobación válida. Respetar STOP, suspensión, denegación y cancelación. Ninguna espera ni cancelación equivale a éxito.

### Admisión adaptativa de recursos (criterios de prueba)

La declaración `resources=true` solo es válida con evidencia vigente de la operación concreta. No es una medida de capacidad ni un permiso. Antes de reservar el efecto de S6:

- Separar operaciones deterministas ligeras, sin inferencia, de operaciones que cargan o generan con un modelo. Ambas necesitan presupuesto acotado de tiempo, memoria y concurrencia; las primeras no requieren cuota de proveedor.
- Registrar CPU, RAM libre, VRAM disponible, disco, energía y modelos residentes como telemetría observada, sin pisos fijos bloqueantes según RAM disponible. Evaluar la demanda incremental del trabajo y la reserva de salida según el perfil medido. Si faltan medidas del perfil requerido, conservar ticket, causa y próxima comprobación.
- En local, preferir Ollama si la operación cabe y el modelo es competente. La inferencia ordinaria requiere un perfil medido vigente; la carga no perfilada no se admite por esa vía. Medir la carga adicional, primero reutilizar o liberar solo un modelo propio inactivo. En remoto, elegir el modelo competente de menor coste/consumo entre opciones autorizadas, conservando independencia entre autores y auditores.
- Para cada grupo de cuota, registrar fuente, modelo/grupo, hora de observación, fracción **restante** (0–1), renovación explícita y vigencia de cada ventana de 5 horas y semanal. No convertir porcentajes consumidos en restantes sin una unidad conocida. No sumar cupos de modelos que comparten grupo. Desconocido o caducado no acredita capacidad; agotado o por debajo de la reserva exige esperar o elegir otro grupo autorizable.
- Revalidar recursos, autorización y estado efectivo inmediatamente antes del despacho; STOP, cancelación y OFF del modo requerido impiden nuevos efectos. Esperar eventos o reevaluaciones acotadas sin mantener procesos o reservas innecesarios.

| Caso de aceptación | Evidencia y resultado exigidos |
|---|---|
| Determinista ligero | Con presupuesto ligero comprobado, avanzar sin invocar un modelo aunque su cuota esté agotada; si tampoco cabe, esperar. |
| Inferencia marginal | Registrar RAM libre como telemetría observada, sin pisos fijos bloqueantes; evaluar demanda incremental y reserva de salida según el perfil medido y VRAM aplicable. |
| Ocupación alta | La RAM libre es telemetría observada sin piso fijo bloqueante; evaluar demanda incremental y reserva de salida según el perfil medido. En cuota, 90 % consumido significa 10 % restante; 90 % restante significa 90 % disponible antes de la reserva, no agotamiento. |
| Lectura desconocida/caducada | No inventar memoria, renovación ni cuota; mantener pendiente la operación que necesita ese dato. |
| Dos ventanas y grupos compartidos | Ventana corta disponible y semanal agotada, o viceversa: no admitir ese grupo; dos modelos del mismo grupo no duplican presupuesto. |
| Reserva | Restante suficiente en ambas ventanas más margen de contexto/salida: admisión posible; si la reserva queda comprometida, no despachar. |
| STOP/OFF | Cambiar estado tras planificar y antes del despacho: sin nuevos efectos, aun con recursos y cuota disponibles. |
| Descarga de modelo | Liberar únicamente el modelo propio inactivo; no detener otro usuario, servicio ni tarea en ejecución. |

Esta matriz define aceptación futura, no pruebas ya ejecutadas ni una implementación de selector adicional.

## Aceptación operativa

1. Repetir una misión equivalente por los tres canales con el mismo alcance. El Jardín ofrece entrada de prompt y seguimiento. Cambiar de canal a mitad de una misión sin duplicar el despacho.
2. Con el host apagado, comprobar recuperación tras el encendido, una sola ejecución y una sola entrega. Para acusar recibo inmediato hace falta un receptor autorizado siempre disponible fuera del host. Medir por separado envío, recepción persistida, inicio y entrega.
3. Interrumpir antes y después de cada efecto, cambiar un permiso y provocar un fallo tras integrar. Exigir cero pérdidas, duplicados y elevaciones de permiso. Verificar restauración y reanudación.
4. Entregar por el canal de origen un resumen con ticket, objetivo, resultado observado frente al esperado, cambios, SHA, pruebas ejecutadas, fallos, omisiones y evidencia. Si la entrega es parcial, reenviar solo lo pendiente. Confirmar recepción humana cuando sea obligatoria.

## Alcance del código publicado

[Validador de trazas](../harness_contract.py) y [pruebas](../tests/test_harness_contract.py). Ejecutar desde la raíz con `python -m unittest discover -s tests -p test_harness_contract.py -v`. Comprueba el orden y la coherencia de declaraciones de una misión de cambio. No autentica recibos, concede permisos, despacha agentes ni certifica producción. El núcleo debe contrastar cada declaración con su origen.
