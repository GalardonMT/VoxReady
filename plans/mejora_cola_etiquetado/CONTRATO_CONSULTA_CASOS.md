# T2 — Contrato de consulta de casos

Revisión: 2, 7 de diciembre de 2026.
Estado: **implementado en T3 y conectado a la interfaz en T4; validación SQL real
pendiente**. Evidencia y límites: [CIERRE_TAREA_3.md](CIERRE_TAREA_3.md) y
[CIERRE_TAREA_4.md](CIERRE_TAREA_4.md).
Seguimiento: [PLAN.md](PLAN.md).

Esta extensión actualiza únicamente la consulta de listas del
[contrato histórico](../cola_etiquetado/CONTRATOS_Y_MATRIZ.md). Mantiene los DTO
de caso, detalle, reservas, revisiones y grabaciones.

## 1. Superficie y compatibilidad

- Endpoint: `GET /api/master/labeling-cases`.
- Alias existente: `GET /v1/api/master/labeling-cases`, con el mismo comportamiento.
- Se conserva la autorización existente de `master_config` y las reglas actuales
  de visibilidad/evidencia. Los filtros no amplían los permisos del solicitante.
- Una consulta de lista es de solo lectura: no adquiere ni renueva reservas.
- La consulta existente `?status=pending&limit=10` conserva sus resultados y orden
  predeterminados; el cambio de respuesta agrega metadatos.
- Los parámetros nuevos son opcionales. No se exige una nueva URL/version de API.

## 2. Parámetros

Todos son escalares y se codifican como parámetros de URL. Los controles sin
valor se omiten; la interfaz no envía `from=`, `to=` ni `queueReason=` vacíos.

| Parámetro | Tipo y valores | Predeterminado | Regla |
|---|---|---|---|
| `status` | `pending` o `reviewed` | `pending` | Población de la pestaña consultada. |
| `page` | Entero entre 1 y 2147483647 | `1` | Página numerada desde uno; una página fuera del total no es un error de validación. |
| `limit` | Entero entre 1 y 10 | `10` | Se conserva `1..10` por compatibilidad. La nueva interfaz usa siempre 10. |
| `q` | Texto de hasta 120 caracteres, medidos tras decodificar la URL y antes de recortar espacios | Ausente | Buscador descrito en la sección 3. Vacío o solo espacios equivale a no buscar. |
| `queueReason` | `critical`, `borderline`, `disparity` o `routine` | Ausente | Igualdad con el motivo persistido del caso; una opción a la vez. |
| `from` | Fecha calendario válida en formato estricto `YYYY-MM-DD` | Ausente | Inicio del día local, incluido. |
| `to` | Fecha calendario válida en formato estricto `YYYY-MM-DD` | Ausente | Día final local completo, incluido en la selección. |
| `sort` | `date_desc`, `date_asc`, `score_asc`, `score_desc`, `speaker_asc`, `speaker_desc` | `date_desc` | Criterios definidos en la sección 5. |

Se rechaza el carácter nulo U+0000 en `q` con `422 VALIDATION_ERROR`, porque no
es una entrada admitida por la función de búsqueda SQL. Los demás caracteres
especiales descritos en la sección 3 se tratan literalmente.

No se incorpora un selector por nombre real de vocero, ni nuevos filtros por
empresa, experto o área crítica. El motivo se toma de `queueReason`, sin
reclasificar el caso a partir de los umbrales actuales.

## 3. Búsqueda y composición de filtros

1. Se recortan los espacios exteriores de `q`; los interiores se conservan.
2. La búsqueda coincide si se cumple **alguna** de estas condiciones:
   - `caseNumber` coincide exactamente con el número buscado, si `q` contiene
     únicamente dígitos o `#` seguido de dígitos. `22`, `#22` y `00022` identifican
     el mismo número. Los números fuera del rango del identificador no generan
     una conversión SQL inválida: esa rama simplemente no coincide.
   - `speakerCode` contiene el texto, sin distinguir mayúsculas/minúsculas.
   - `scenario.title` contiene el texto completo, sin distinguir mayúsculas ni
     tildes; por ejemplo, `conferencia` y `calibracion` encuentran sus variantes.
3. Código de vocero: se busca el código que entrega la API, completo o parcial.
   No se aceptan nombres, correos o UUID privados como un filtro de identidad.
   Un texto que solo coincide con esos campos no obtiene resultados por ellos.
4. `%`, `_`, `[` y los demás caracteres de `q` se buscan literalmente; no son
   comodines ni sintaxis SQL. La comparación se parametriza.
5. La búsqueda no analiza transcripciones, comentarios ni narrativas del informe.
6. `status`, `q`, `queueReason` y el rango de fechas se combinan con **AND**.
   La disyunción de las tres ramas del buscador queda dentro de ese AND.
7. Los filtros se aplican a toda la población autorizada **antes** de contar,
   ordenar y paginar; no se filtran únicamente los diez elementos recibidos.

El código actual se calcula con `_pseudonym("VOC", speaker_id)` en el store.
T3 debe resolver su búsqueda/orden en servidor y demostrar que coincide con el
código de la respuesta, incluso en conversiones de UUID y codificación de texto.
No se cambia el algoritmo ni se expone `speaker_id`. No se permite resolverlo
descargando todos los casos al navegador o filtrando después de paginar.

## 4. Fechas y zona horaria

La zona del calendario de esta cola es **`America/Santiago`** y debe ser visible
junto al filtro de fechas. La presentación de las fechas de los casos en esta
pantalla usa la misma zona, independientemente de la zona del navegador.

| Pestaña | Fecha utilizada para filtrar y ordenar por fecha |
|---|---|
| Pendientes | `session.finishedAt`, almacenada como `lc.session_finished_at`. |
| Revisadas | `latestReview.submittedAt`, correspondiente a la revisión más reciente por `review_no DESC, id DESC`. |

- Ambos límites son opcionales y se pueden usar por separado.
- `from` es inclusivo desde el inicio de su día local.
- `to` incluye todo el día seleccionado: el servidor usa como límite exclusivo
  el inicio del día calendario siguiente. El predicado efectivo es
  `fecha >= inicioUTC AND fecha < finExclusivoUTC`.
- Los inicios locales se convierten por separado a UTC usando la zona IANA y sus
  reglas de horario de verano; no se suma una duración fija de 24 horas en UTC.
  Si una medianoche no existe por un cambio horario, se usa el primer instante
  existente del día; si es ambigua, se usa su primera ocurrencia.
- Fechas imposibles, formatos distintos, `from > to`, o límites que no puedan
  convertirse al rango UTC/día siguiente producen `422 VALIDATION_ERROR`.
- Si falta la información de zona horaria del runtime, se informa dependencia
  no disponible con 503; no se usa silenciosamente UTC ni la zona del servidor.
- Los instantes en los DTO de respuesta mantienen ISO-8601 UTC con sufijo `Z`.
  Estos parámetros son fechas de calendario; el endpoint de agregados de calidad
  conserva su contrato independiente de límites ISO-8601.

Ejemplo: del 1 al 7 de diciembre de 2026, ambos incluidos, representa
`[2026-12-01T03:00:00Z, 2026-12-08T03:00:00Z)` en UTC.

## 5. Orden y paginación

| `sort` | Criterio primario | Desempate |
|---|---|---|
| `date_desc` | Fecha de la pestaña, descendente | Pendientes: `caseId DESC`; revisadas: `latestReview.reviewId DESC`, luego `caseId DESC`. |
| `date_asc` | Fecha de la pestaña, ascendente | Pendientes: `caseId ASC`; revisadas: `latestReview.reviewId ASC`, luego `caseId ASC`. |
| `score_asc` | `report.overallScore` IA global, numérico ascendente | Fecha descendente y desempates de `date_desc`. |
| `score_desc` | `report.overallScore` IA global, numérico descendente | Fecha descendente y desempates de `date_desc`. |
| `speaker_asc` | `speakerCode` visible, lexicográfico ascendente | Fecha descendente y desempates de `date_desc`. |
| `speaker_desc` | `speakerCode` visible, lexicográfico descendente | Fecha descendente y desempates de `date_desc`. |

- Los valores de fecha o puntaje `null` van al final en ambas direcciones.
- «Puntaje IA» se refiere al informe original en ambas pestañas. No se calcula un
  nuevo puntaje global a partir de las calibraciones expertas.
- El navegador conserva el orden de `items`: el helper actual
  `prepareLabelingCases` no debe imponer `date_desc` al integrar esta consulta.
- El desplazamiento es `(page - 1) * limit`. La página devuelta corresponde a la
  solicitada; no hay ajuste silencioso del número de página en el servidor.
- Con datos sin cambios, recorrer páginas no duplica ni omite casos.
- Es una consulta de una cola viva, sin snapshot entre solicitudes. Nuevos casos
  o revisiones de otros expertos pueden mover filas entre páginas; el botón de
  actualización consulta el estado vigente. No se promete una navegación
  inmutable durante cambios concurrentes.

## 6. Respuesta y contadores

Se conserva el DTO de cada caso. El contenedor tiene estos campos:

| Campo | Significado |
|---|---|
| `items` | Casos de la página, en el orden definitivo del servidor; longitud `0..limit`. |
| `total` | Casos que cumplen todos los filtros, antes de paginar. |
| `limit` | Tamaño solicitado y validado. |
| `page` | Página solicitada y validada. Nuevo. |
| `totalPages` | `ceil(total / limit)`; 0 cuando `total=0`. Nuevo. |
| `unfilteredTotal` | Casos visibles del mismo `status` antes de aplicar `q`, motivo o fechas. Nuevo. |

`total` y `unfilteredTotal` son enteros no negativos y `total <= unfilteredTotal`.
Sin filtros, ambos son iguales. Los metadatos y los identificadores de la página
se obtienen de una misma población de lectura coherente por respuesta; T3 debe
verificar ese mecanismo sin cambiar opciones globales de la base de datos.

El conteo/listado usa las mismas reglas de joins y visibilidad. Se mantiene el
conteo sin filtros que usa el dashboard; los filtros locales de esta pantalla no
modifican ese indicador. Un caso revisado sin la revisión que exige el DTO sigue
siendo una inconsistencia, no una fecha inventada ni un dato que se omite en silencio.

Ejemplos de contadores:

- `total=23`, `limit=10`, `page=2`: diez elementos, «11–20 de 23», tres páginas.
- `total=23`, `limit=10`, `page=3`: tres elementos, «21–23 de 23».
- Con cinco coincidencias entre 23 pendientes: cabecera «23 pendientes»,
  resultados «1–5 de 5». La interfaz puede indicar «5 de 23 casos» junto a los filtros.
- El estado de la pestaña inactiva se consulta por separado; su contador no se
  deriva del `unfilteredTotal` de la pestaña activa.

Una página fuera del rango devuelve `200`, lista vacía y metadatos vigentes:

```json
{
  "items": [],
  "total": 23,
  "limit": 10,
  "page": 4,
  "totalPages": 3,
  "unfilteredTotal": 23
}
```

Sin coincidencias, aunque existan pendientes sin esos filtros:

```json
{
  "items": [],
  "total": 0,
  "limit": 10,
  "page": 1,
  "totalPages": 0,
  "unfilteredTotal": 23
}
```

## 7. Errores y validación

- Se conserva `application/problem+json` con `type`, `title`, `status`, `detail`,
  `code`, `correlationId` y `context` opcional del contrato existente.
- Parámetros inválidos: `422`, `code=VALIDATION_ERROR`, con
  `context.fieldErrors` cuando se pueda identificar el campo (`query.page`,
  `query.limit`, `query.q`, `query.queueReason`, `query.from`, `query.to`, `query.sort`).
- Fechas invertidas señalan `query.to`; un valor desconocido de `sort` se rechaza,
  sin interpolarlo en SQL ni aplicar otro orden silenciosamente.
- Se conservan los errores de autenticación/autorización y API deshabilitada de
  las dependencias existentes, así como los errores de disponibilidad/corrupción.
- Una búsqueda válida sin resultados no produce 404 ni 422.

## 8. Reglas de integración de la pantalla (T4)

- Guardar página, búsqueda, motivo, fechas y orden de cada pestaña por separado
  mientras la vista está montada. Cambiar filtros u orden reinicia esa pestaña a
  la página 1; «Limpiar filtros» también restablece `date_desc`.
- La búsqueda de texto se aplica tras 300 ms sin cambios; Enter la aplica de
  inmediato. Las demás opciones se aplican al seleccionarlas; un rango inválido
  muestra el error sin enviar una consulta inválida.
- Abortar o ignorar solicitudes antiguas para que sus respuestas no reemplacen
  los resultados de una consulta más reciente. En carga/error, no presentar
  elementos antiguos como si pertenecieran a la página o filtros nuevos.
- Actualizar respeta los filtros, el orden y la página. Si esa página dejó de
  existir, volver a consultar la última válida; con cero resultados, usar página
  1 y el estado vacío. Evitar bucles de reconsulta si hay cambios concurrentes.
- Paginar, filtrar, ordenar, cambiar de pestaña o actualizar modifica la lista,
  no el caso abierto: conserva su formulario y su reserva. Si el caso ya no está
  entre los resultados, indicarlo junto al detalle.
- La selección inicial puede abrir el primer resultado. Abrir después otro caso
  requiere pulsar su tarjeta; si hay cambios sin guardar, ofrecer permanecer o
  descartarlos antes de reemplazar el formulario. No hay guardado automático.
- Después de guardar, actualizar los contadores/lista y conservar el detalle
  confirmado en lectura, aunque haya pasado de Pendientes a Revisadas.
- Abrir desde los paneles de calidad debe cargar el caso por su `caseId` usando
  el endpoint de detalle, aunque no esté en la primera página. No se recorren
  todas las páginas para encontrarlo ni se debilita la autorización de detalle.

## 9. Consumidores y archivos afectados en tareas posteriores

| Área actual | Cambio previsto |
|---|---|
| `backend/labeling_api.py`, `backend/schemas/labeling.py` | Parámetros validados, metadatos de respuesta y OpenAPI en T3. |
| `backend/labeling_store.py` | Población compartida, filtros, orden y paginación SQL en T3; equivalencia de códigos de vocero. |
| `backend/master_dashboard_store.py` | Verificar que mantiene el conteo completo de pendientes. |
| `frontend/src/types/api.ts`, `frontend/src/services/labelingService.ts` | Tipos y opciones de consulta en T4, conservando las llamadas actuales con `AbortSignal` como segundo argumento. |
| `frontend/src/services/labelingModel.ts` | Preservar el orden del servidor y separar selección del contenido de la página. |
| `LabelingQueueView.tsx`, `LabelingCaseWorkspace.tsx` | Controles, metadatos y protección del formulario en T4. |
| `QualityReviewPanel.tsx` | Mantener su consulta actual de las diez revisadas recientes y los agregados sin filtros de la cola; verificar apertura de casos. |

No se amplía en esta mejora la cobertura histórica de los comentarios que carga
`QualityReviewPanel`; se conserva su comportamiento y se comprueba compatibilidad.
No se agregan dependencias de paginación ni migraciones de tablas para este contrato.

## 10. Consultas de ejemplo

```http
GET /api/master/labeling-cases?status=pending&limit=10
GET /api/master/labeling-cases?status=pending&page=2&limit=10&sort=date_desc
GET /api/master/labeling-cases?status=reviewed&page=1&limit=10&q=VOC-12AB
GET /api/master/labeling-cases?status=pending&page=1&limit=10&q=%2322
GET /api/master/labeling-cases?status=pending&page=1&limit=10&queueReason=critical&from=2026-12-01&to=2026-12-07&sort=score_asc
GET /api/master/labeling-cases?status=reviewed&page=1&limit=10&sort=speaker_asc
```

Los códigos y números de estos ejemplos son sintéticos.

## 11. Criterios de aceptación por tarea

Todos son requeridos para las tareas indicadas; su definición en T2 no acredita
que hayan pasado pruebas de implementación. La evidencia obtenida en T3 y las
comprobaciones aún pendientes se registran en [CIERRE_TAREA_3.md](CIERRE_TAREA_3.md).
La validación local final, incluida la ejecución real en SQL Server, se registra
en [CIERRE_TAREA_8.md](CIERRE_TAREA_8.md). Azure queda pendiente por acuerdo con
el usuario.

| ID | Escenario y acción | Resultado observable | Verificación prevista |
|---|---|---|---|
| AC-01 | 23 casos elegibles sin cambios; consultar páginas 1, 2 y 3 en ambos estados. | 10/10/3 elementos, sin solapamientos; totales 23 y tres páginas; página 4 vacía. | T3: store/API con datos sintéticos; T4: navegación. |
| AC-02 | Combinar texto, motivo y fechas; buscar un caso que no estaba en los diez primeros. | Coincidencias de toda la cola, conteo filtrado y total de pestaña separados; comodines se tratan como texto. | T3: store/API, búsqueda de caso y código, mayúsculas/tildes y parámetros SQL. |
| AC-03 | Seleccionar un rango local, incluyendo sesiones/revisiones en sus bordes y días con cambio horario. | Fecha de la pestaña adecuada, comienzo incluido y final exclusivo del día siguiente; independiente de zona del navegador. | T3: pruebas de límites UTC y zona IANA; T4: calendario/presentación. |
| AC-04 | Ordenar por fecha, puntaje y vocero, con empates y valores nulos. | Orden de la sección 5 y desempates estables; frontend no cambia el orden; código buscado coincide con el devuelto. | T3: store, paridad del código y consulta SQL; T4: modelo y controles. |
| AC-05 | Usar consultas anteriores, alias y consumidores de calidad/dashboard; probar rol no permitido y parámetros inválidos. | Compatibilidad sin filtros, errores existentes, 422 para entradas inválidas y ninguna nueva identidad personal ni reserva por listar. | T3: contrato OpenAPI/API y regresiones de dashboard; T4: consumidores. |
| AC-06 | Cambiar rápido de filtros/página; actualizar después de reducirse el total; navegar con un formulario modificado. | Solo se aplican respuestas vigentes, página recuperable y ninguna pérdida silenciosa de edición. | T4: pruebas de comportamiento y revisión de interacción en T8. |
| AC-07 | Ejecutar conteo y selección, incluyendo página vacía, bajo cambios concurrentes. | Metadatos e identificadores coherentes dentro de la respuesta; sin prometer snapshot entre solicitudes ni cambiar opciones globales SQL. | T3: revisión del mecanismo SQL y pruebas aisladas; T8: declarar por separado evidencia real de SQL y pruebas simuladas. |

## 12. Fuentes y límites de T2

- Código propietario inspeccionado: API, esquemas, store, servicio, modelo de lista,
  paneles de calidad, dashboard y pruebas existentes citados arriba.
- ECC `api-design`: paginación por página para consultas administrativas, filtros,
  orden acotado, compatibilidad y respuestas de error.
- ECC `intent-driven-development`: alcance y criterios de aceptación observables.
- Context7 consultado para FastAPI `0.115.0`: no estaba indexada esa versión;
  se recibió documentación actual sobre validación de parámetros de consulta.
  Referencias: [validación de texto](https://fastapi.tiangolo.com/tutorial/query-params-str-validations/)
  y [parámetros](https://fastapi.tiangolo.com/reference/parameters/).
- Se comprobó localmente la conversión de los límites del ejemplo de diciembre
  con `America/Santiago`. Los bordes de horario de verano, la paridad SQL de los
  códigos y la ejecución SQL real siguen siendo verificaciones de implementación.
- T2 fue exclusivamente documental. T3 implementa la API localmente sin ejecutar
  migraciones persistentes, acceder a datos de Azure ni desplegar cambios.
