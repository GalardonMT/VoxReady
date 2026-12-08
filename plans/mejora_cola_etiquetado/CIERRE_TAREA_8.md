# T8 — Validación integrada local

Fecha: 8 de diciembre de 2026.
Rama: `feature/mejora-cola-etiquetado`.
Estado: **completada para el alcance local acordado**.
El usuario eligió cerrar la validación local y dejar Azure pendiente.

## Resultado y corrección encontrada

La validación en SQL Server real reprodujo un error que no aparecía con los
dobles de SQL: ODBC prepara la consulta parametrizada en un ámbito interno;
la tabla temporal creada allí deja de existir cuando se intenta leer la página.
El resultado anterior era SQLSTATE `42S02`, error SQL Server 208:
`Invalid object name '#labeling_queue_…'`.

`backend/labeling_store.py` ahora crea la estructura vacía con un lote sin
parámetros (`SELECT TOP (0) … INTO #…`) y la llena con `INSERT … SELECT`
parametrizado. Los conteos y la selección siguen leyendo la misma copia, que
se elimina en `finally`. El nombre se genera internamente; texto, estado,
motivo y fechas siguen ligados como parámetros. No se cambia el esquema de la
aplicación ni se actualizan casos al listar.

La prueba nueva reprodujo el error antes de la corrección y pasó después.
También se adaptó el doble de SQL de `test_labeling_query.py` para comprobar
que la creación no recibe parámetros y que la población usa `INSERT`.

## Resultados de las comprobaciones

| Comprobación | Resultado y alcance |
|---|---|
| Backend + integración SQL | **122 aprobadas**, sin omisiones: 114 regresiones y 8 escenarios con SQL Server real. |
| Backend en Python compatible de Windows | **114 aprobadas**, sin omisiones, después de la corrección. |
| `npm run test:labeling` | **24 aprobadas**. |
| `npm run test:labeling:browser` con Edge | **28 aprobadas**, sin omisiones. |
| `npm run build` | Compilación, TypeScript y generación estática aprobados. |
| Lint de todos los archivos frontend modificados/nuevos | Sin errores ni advertencias. |
| Lint global | **No aprobado:** 32 errores y 8 advertencias existentes; detalle debajo. |
| Pruebas ampliadas del dashboard | **No aprobadas:** tres fallos existentes de su fixture; detalle debajo. |
| Revisión de diff y `git diff --check` | Sin errores de espacios ni cambios ajenos a la mejora. |
| Búsqueda de marcadores de claves y `console.log` en código cambiado/nuevo | Sin coincidencias para los marcadores revisados; no equivale a una auditoría de seguridad completa. |

Se observaron avisos de deprecación de Starlette/AnyIO y python-multipart, y un
aviso de configuración futura de pytest-asyncio. No produjeron fallos.
No se midió un porcentaje de cobertura.

### SQL real

`backend/tests/test_labeling_sql_integration.py` se ejecuta solo cuando se
configura `LABELING_TEST_SQL_CONNECTION`. Rechaza servidores externos,
redirecciones por DSN y una base preseleccionada. Crea una base de nombre
aleatorio, comprueba el nombre de la conexión y elimina únicamente esa base
al terminar. La prueba emplea un esquema mínimo para los joins y DTO de lectura;
no reproduce todas las restricciones ni migraciones del esquema de producción.

Los ocho escenarios verifican:

1. Ambos estados con 23 casos: páginas 10/10/3, cuarta página vacía, totales,
   códigos de vocero compatibles con el controlador y límites históricos menores.
2. Ambos estados: tildes/mayúsculas, caracteres de búsqueda literales, seis
   órdenes, fechas de sesión frente a revisión, motivo combinado y puntajes nulos.
3. Otra conexión confirma cambios entre la materialización y la lectura de
   página; los conteos y valores de esa respuesta conservan la copia inicial.
4. Cuatro lectores simultáneos; API real de FastAPI sobre SQL, alias `/v1`,
   serialización UTC y paridad del código entre listado y detalle.
5. Conexión transaccional sin autocommit; error por revisión ausente y limpieza
   de la tabla temporal al fallar.
6. Visibilidad común con el conteo usado por dashboard, fuentes ambiguas,
   evidencia incompleta, sesiones eliminadas y fechas nulas al final.

Los dos escenarios de estados duplican las primeras dos comprobaciones y
completan los ocho casos parametrizados. La prueba de concurrencia acredita
ese intercalado y lectores locales; no es una prueba de carga ni demuestra
rendimiento con la población real.

Entorno registrado:

- SQL Server 2022, RTM-CU27-GDR, **16.0.4315.2**, Linux x64.
- Imagen oficial: `mcr.microsoft.com/mssql/server`, digest
  `sha256:11927f5edc5122658e90b3a80ee36e8aef779310bf771415c1d89271859c73fd`.
- Imagen local del backend: `voxready-api:latest`, ID
  `sha256:f1f0796104bd1896fcdd630801582dfe1887cd483f05ccafda65c2690bc1624c`.
- Python 3.11.18, pyodbc 5.1.0, ODBC Driver 18 for SQL Server,
  FastAPI 0.115.0, Pydantic 2.9.2, Starlette 0.38.6, HTTPX 0.28.1, pytest 9.2.0.
- Contenedor SQL sin red externa ni puertos publicados; el ejecutor de pruebas
  comparte únicamente su espacio de red. Sin montajes de `.env` ni credenciales
  de Azure. La clave de SQL se genera temporalmente y no se escribe al repositorio.
- Montaje de código de solo lectura. Datos sintéticos, 23 casos por estado.

Para repetir con un SQL local ya preparado y pyodbc/ODBC instalados, definir la
variable de conexión con servidor explícito `127.0.0.1` o `localhost`, sin
`DATABASE`/DSN, y ejecutar:

```powershell
python -m pytest backend/tests/test_labeling_sql_integration.py -q -p no:cacheprovider
```

En esta ejecución se utilizó el Python de la imagen local del backend mediante
`docker run --rm`, con la variable heredada y el repositorio montado de solo
lectura. Las credenciales se pasaron por entorno, sin incluirlas en el informe.

### Interfaz y video

Las 24 pruebas anteriores siguen aprobadas. Se añaden cuatro escenarios:

- Editar puntaje, exigir justificación, navegar y buscar sin perder borrador ni
  posición del video, guardar la corrección y encontrar el caso en Revisadas.
- Error 409: conservar puntaje, justificación y comentario ante pérdida de reserva.
- Error 503: conservar la edición cuando falla el guardado.
- Renovar el acceso tras un error de reproducción simulado, restaurando posición
  y borrador sin liberar la reserva.

El doble de API devuelve ahora la corrección de rúbrica efectivamente enviada,
para comprobar el valor confirmado después de guardar. La tarjeta del caso que
sigue seleccionado mantiene la marca «Abierto», también en Revisadas.

Las pruebas de navegador usan componentes/servicios reales del frontend, API
interceptada y un WebM sintético local. La prueba HTTP con SQL usa la API/store
reales y una identidad de prueba inyectada. **No son una única sesión de navegador
con Entra, guardado SQL y Blob reales de extremo a extremo.**

Se inspeccionaron las capturas actuales de comparación en escritorio y móvil;
las pruebas cubren además notebook, 320 px y pantalla completa. Se conservaron
cinco capturas en el área de visualizaciones de este chat, carpeta `t8`.

### Hallazgos previos del repositorio

El lint global devuelve 32 errores y 8 advertencias. Los archivos con errores
son `AnalyzingView.tsx`, `CoachReportView.tsx`, `InterviewerAvatar.tsx`,
`LiveSessionView.tsx`, `sessionService.ts` y `clientSpokespersonsView.test.mjs`.
Se comprobó que ninguno tiene diferencias respecto de HEAD. No se modifican
para ampliar el alcance de esta mejora.

Las tres pruebas de `masterDashboardView.test.mjs` fallan porque su doble de
`masterDashboardModel` no incluye `dashboardQualityHasSmallSample`, que el
componente ya usa. Prueba, modelo y componente están sin cambios respecto de HEAD.
No se presenta el conjunto global del repositorio como aprobado.

## Criterios de aceptación y límites

| Criterio | Aceptación local |
|---|---|
| AC-01: páginas y conteos | Aprobada en modelo, navegador y SQL real. |
| AC-02: búsqueda y filtros | Aprobada en pruebas aisladas y SQL real; controles en navegador. |
| AC-03: calendario por estado y zona | Aprobada: límites/DST aislados, fechas por estado en SQL y controles de calendario. |
| AC-04: seis órdenes y códigos | Aprobada en SQL; frontend conserva el orden recibido. |
| AC-05: compatibilidad/roles/dashboard | Alias, contratos y roles de prueba aprobados; población de conteo compartida aprobada. Fixture de vista del dashboard con fallos previos. |
| AC-06: solicitudes y borrador | Aprobada en navegador, incluidos conflictos y fallo de guardado. |
| AC-07: coherencia concurrente | Aprobada para el intercalado y lectores SQL locales ensayados. |

**Aceptación Azure: NO REALIZADA, pendiente por decisión del usuario.**
Antes de un despliegue faltan las comprobaciones en un entorno de pruebas
autorizado: esquema/colación/permisos y volumen reales, autenticación Entra,
guardado y reservas, Blob sellado/SAS con grabación real y apertura de los
modales de informes del vocero. También queda pendiente una prueba táctil física.

No se accedió a Azure, no se migró una base existente y no se hicieron commits,
push, PR ni despliegues. El contenedor SQL de esta tarea se elimina al terminar.

## Referencias consultadas

- ECC `verification-loop`: compilación, tipos, lint, pruebas, diff y separación
  de aceptación local frente al entorno de destino.
- Guía local de Next.js sobre componentes de cliente.
- Context7, documentación oficial de SQL Server: tablas temporales por sesión y
  ejecución de SQL Server 2022 en un contenedor local. Referencias:
  [tablas temporales](https://learn.microsoft.com/en-us/sql/t-sql/statements/create-table-transact-sql)
  y [contenedor SQL](https://learn.microsoft.com/en-us/sql/linux/quickstart-install-connect-docker).
  El comportamiento concreto de ODBC se reprodujo con las versiones registradas.
