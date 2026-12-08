# T3 — Consulta paginada de casos en servidor

Fecha: 7 de diciembre de 2026.
Rama: `feature/mejora-cola-etiquetado`.
Estado: **implementada; pruebas aisladas aprobadas; integración SQL real pendiente**.
Contrato: [CONTRATO_CONSULTA_CASOS.md](CONTRATO_CONSULTA_CASOS.md).

## Resultado

La API conserva sus rutas canónica y `/v1`, autorización y llamadas anteriores.
Admite ahora `page`, `q`, `queueReason`, `from`, `to` y `sort`, además de `status`
y `limit`. Agrega `page`, `totalPages` y `unfilteredTotal` al contenedor de lista.

Se implementaron:

- Páginas desde uno, hasta diez casos; páginas fuera de rango con lista vacía y
  totales vigentes. Los consumidores anteriores mantienen `limit=1..10`.
- Búsqueda por número de caso, código de vocero y título de escenario; filtros
  combinados sobre toda la población, con parámetros SQL y búsqueda literal de
  `%`, `_`, `[` y comillas.
- Fechas de calendario en `America/Santiago`: inicio incluido, fin exclusivo
  del día siguiente; días con 23/25 horas. Pendientes usa fin de sesión y Revisadas
  usa la revisión más reciente. La respuesta de lista serializa los instantes en UTC.
- Seis opciones de orden, desempates definidos y nulos al final. El puntaje es
  el original de IA en ambos estados.
- Validación y errores `application/problem+json`, campos de error y OpenAPI.
- Misma población de joins y visibilidad para dashboard/lista. No se reclasifican
  casos ni se cambian reservas, revisiones o configuraciones publicadas al listar.

## Lectura coherente y códigos de vocero

Cada consulta copia las filas elegibles, incluyendo sus valores de respuesta,
a una tabla local temporal con nombre generado internamente. Conteos, validación
de revisados y selección de página se ejecutan sobre esa misma copia. La tabla
se elimina en `finally`; si falla la consulta, un fallo de limpieza no reemplaza
su error original y el contexto propietario revierte/cierra la conexión.

No se mantiene un snapshot entre peticiones ni se cambian opciones globales de
aislamiento. Esta estrategia utiliza tempdb para la población del estado pedido;
no descarga todos los casos al navegador. El volumen/rendimiento real debe
evaluarse junto con la integración SQL.

El hash de vocero mantiene el algoritmo existente. La consulta comprueba primero
la representación de un UUID sintético en el controlador y elige mayúsculas o
minúsculas para la entrada ASCII del hash SQL. Cada código devuelto se compara
además con `_pseudonym` antes de emitir la respuesta. No se expone el identificador
privado ni se cambia el código público para normalizarlo.

Esta precaución contempla la conversión GUID a texto o UUID nativo del
[controlador pyodbc 5.1.0](https://github.com/mkleehammer/pyodbc/blob/5.1.0/src/getdata.cpp).
La equivalencia ejecutada de `HASHBYTES` con el controlador SQL real sigue pendiente.

## Archivos funcionales

- `backend/labeling_store.py`: validación, fechas, consulta y limpieza temporal;
  comparte los joins de conteo y listado.
- `backend/labeling_api.py`: parámetros públicos, documentación y fechas UTC.
- `backend/schemas/labeling.py`: opciones de orden/motivo y metadatos de lista.
- `backend/requirements.txt`: `tzdata` para asegurar disponibilidad de las reglas
  IANA también en runtimes que no tienen una base de zonas del sistema.

## Verificación realizada

Entorno aislado: Python **3.11.16**, FastAPI **0.115.0**, Pydantic **2.9.2**,
Starlette **0.38.6**, HTTPX **0.27.2** y pytest **8.4.2**. Python 3.11 coincide
con la familia usada por el Dockerfile del backend; no se modificó el Python
global del usuario. Las pruebas HTTP se ejecutaron fuera del bloqueo de sockets
de la sandbox y no se conectaron a Azure.

```powershell
python -m pytest backend/tests/test_labeling_store.py backend/tests/test_labeling_query.py backend/tests/test_labeling_contracts.py backend/tests/test_labeling_api.py -q -p no:cacheprovider
```

Resultado: **101 aprobadas, cero omitidas**. Incluye las ocho pruebas HTTP y la
prueba de CORS que habían quedado sin verificar en T1. Se observó un aviso de
deprecación de Starlette/AnyIO, sin fallo de pruebas.

`test_labeling_query.py` ejecuta el SELECT de filtros, ranking y totales del
store sobre una población sintética congelada en SQLite. Adapta `COUNT_BIG` al
conteo de 64 bits de SQLite y proporciona funciones/colaciones de prueba. La
materialización inicial y el hash SQL son dobles de prueba; no se presenta esto
como ejecución de SQL Server.

Cobertura observada:

| Criterio | Evidencia aislada | Pendiente |
|---|---|---|
| AC-01 | 23 casos en ambos estados, 10/10/3 elementos, página fuera de rango y límites históricos menores de diez. | Navegación de interfaz en T4. |
| AC-02 | Búsqueda de caso antiguo, código completo/parcial, tildes/mayúsculas, filtros AND, vacíos y caracteres literales. | Hash y colaciones en SQL real; controles T4. |
| AC-03 | Límites UTC, días de 23/24/25 horas, rangos abiertos/invertidos y errores de calendario/zona. | Presentación coherente del calendario en T4. |
| AC-04 | Seis órdenes; nulos y empate por fecha entre códigos iguales; prueba de variantes de texto GUID. | Orden específico de UUID/hash en SQL real; preservar orden en frontend T4. |
| AC-05 | Alias, opciones predeterminadas, serialización desde el store, roles, errores y OpenAPI. Conteo del dashboard independiente de página. | Verificación integrada del dashboard/despliegue en T8. |
| AC-06 | No corresponde al servidor de esta tarea. | Estado de solicitudes y protección del formulario en T4/T8. |
| AC-07 | Cambiar la población fuente tras materializar no altera conteos/filas; se comprueban limpieza y propagación del error original. | Materialización y concurrencia real en SQL Server. |

Regresión frontend, sin cambios en la interfaz:

```powershell
cd frontend
npm run test:labeling
```

Resultado: **17 aprobadas**. Los nuevos metadatos de la respuesta no requieren
que los consumidores anteriores cambien de inmediato. La selección de un orden
distinto desde la pantalla y sus tipos/opciones quedan para T4.

## Límites y siguiente tarea

Docker no estaba iniciado y el Python habitual carecía del controlador SQL.
No se ejecutaron estas consultas contra Azure ni se aplicó DDL persistente.
La lectura temporal, `HASHBYTES`, colaciones y concurrencia necesitan evidencia
SQL real antes de considerar completada la aceptación integrada de T8. No hay
evidencia de rendimiento con el volumen real de la cola.

No se desplegó, publicó ni creó un commit de estos cambios. La pantalla todavía
no muestra los controles nuevos: la siguiente tarea es **T4**, conectar servicio,
tipos, paginación y filtros manteniendo la edición abierta.

## Documentación consultada

- ECC: `api-design` para la consulta y compatibilidad; criterios de T2.
- Context7: [SELECT INTO](https://learn.microsoft.com/en-us/sql/t-sql/queries/select-into-clause-transact-sql),
  [HASHBYTES](https://learn.microsoft.com/en-us/sql/t-sql/functions/hashbytes-transact-sql)
  y colaciones de SQL Server. La página se ordena mediante `ROW_NUMBER` sobre la
  copia temporal; no se modifica el dialecto ni la estructura persistente.
- La consulta a Context7 sobre detalles de GUID en pyodbc no encontró un
  resultado; se inspeccionó el código fuente de la versión declarada, enlazado
  junto a la explicación del controlador.
