# T4 — Paginación, filtros y conservación del caso abierto

Fecha: 7 de diciembre de 2026.
Rama: `feature/mejora-cola-etiquetado`.
Estado: **implementada; pruebas de modelo, navegador, backend y compilación aprobadas**.
Contrato: [CONTRATO_CONSULTA_CASOS.md](CONTRATO_CONSULTA_CASOS.md).

## Resultado funcional

- La lista consulta hasta diez casos por página con Anterior/Siguiente, rango de
  resultados y número de página. Los contadores de las pestañas usan el total sin
  filtros; el rango refleja las coincidencias del filtro activo.
- Buscador por caso, código de vocero o escenario. Espera 300 ms sin cambios;
  Enter busca inmediatamente. El texto se codifica en la URL y los campos vacíos
  se omiten.
- Filtros por motivo y fechas; orden por fecha, puntaje IA o código de vocero en
  ambas direcciones. Cada pestaña conserva su página, filtros, texto y orden
  mientras la vista permanece montada. Cambiar filtros reinicia página uno.
- El calendario identifica `America/Santiago`, diferencia sesión/revisión y
  rechaza localmente rangos invertidos o fechas imposibles. Lista, detalle e
  historial se presentan en esa misma zona. Se ajustó la serialización UTC del
  endpoint de detalle, igual que la de la lista, para no interpretar fechas SQL
  sin sufijo como hora local del navegador.
- La respuesta del servidor conserva su orden; el navegador ya no vuelve a
  ordenar por fecha. La firma anterior `list(status, signal)` sigue disponible;
  las opciones se agregan como tercer argumento.
- Carga, error y espera del buscador ocultan las tarjetas de resultados
  anteriores. Las solicitudes antiguas se abortan y se ignoran sus respuestas.
- Actualizar conserva filtros y página. Si una página desaparece, se consulta
  una vez la última válida; cero resultados vuelve a página uno. Una cola que
  siga moviéndose muestra un error recuperable y no genera un bucle de consultas.

## Protección de la revisión

El caso seleccionado es un estado independiente de la página. Paginar, filtrar,
ordenar, cambiar de pestaña o actualizar no desmonta su formulario ni libera su
reserva. Si queda fuera de los resultados, el detalle lo indica.

Al pulsar otra tarjeta con cambios sin guardar se usa una confirmación nativa:
Aceptar descarta y abre el nuevo caso; Cancelar conserva la edición. El estado
modificado compara comentario, valores y justificaciones con el formulario
inicial/confirmado, sin contar la clave de idempotencia. Deshacer los cambios
elimina la necesidad de confirmación.

Durante el guardado se bloquean campos y selección de otro caso. Se permite
navegar por la lista sin perder el formulario; al terminar se actualizan ambos
contadores incluso si el experto cambió de pestaña durante la solicitud. El caso
confirmado permanece abierto en lectura. No se guarda automáticamente.

También se libera una adquisición de reserva que finalice después de haber
desmontado su caso, usando el token y generación de esa adquisición. Los errores
de apertura de detalle tienen un botón de reintento en lugar de una carga infinita.

Los accesos desde paneles de calidad consultan directamente el detalle por ID;
no buscan el caso recorriendo páginas y no reemplazan una selección manual que
el experto haya realizado mientras se completaba esa apertura.

El borrador vive en la vista montada: esta tarea no implementa persistencia de
borradores al cerrar/recargar la aplicación ni un bloqueo de navegación global.

## Archivos y dependencias

- `LabelingQueueView.tsx` y su módulo CSS: controles, consultas, contadores y
  selección independiente. La ampliación mínima del lateral acomoda los filtros;
  el rediseño final de tarjetas/distribución sigue en T5/T6.
- `LabelingCaseWorkspace.tsx`: estado de edición, confirmación de cambios,
  formulario bloqueado durante envío, caso confirmado y limpieza de reserva tardía.
- `labelingQueueModel.ts`: parámetros de consulta, calendario, rangos y recuperación.
- `labelingService.ts`, `labelingModel.ts`, `labelingReviewModel.ts`, `types/api.ts`:
  metadatos, opciones y detección de modificaciones sin reordenar resultados.
- `backend/labeling_api.py`: fechas UTC explícitas en detalle; prueba HTTP añadida.
- Dependencias solo de desarrollo: `@playwright/test` 1.65.2 y `esbuild` 0.28.2
  para un servidor de fixtures que renderiza los componentes reales. El lockfile
  conserva las versiones y entradas de los paquetes anteriores.

El fixture no crea una ruta de producción, no usa credenciales reales, no inicia
el backend ni consulta Azure. El servidor solo responde en loopback; las rutas API
del navegador usan respuestas sintéticas y se bloquean destinos externos.

## Verificación

| Comprobación | Resultado |
|---|---|
| `npm run test:labeling` | 24 aprobadas, sin omisiones. |
| `npm run test:labeling:browser` con `PLAYWRIGHT_CHANNEL=msedge` | 10 aprobadas en Edge sin ventana, con React StrictMode y API sintética. |
| `npx tsc --noEmit --incremental false` | Aprobado. |
| ESLint sobre componentes, modelos, servicio, tipos y pruebas afectados | Sin errores ni advertencias. |
| `npm run build` | Compilación, TypeScript y generación de páginas estáticas aprobadas. |
| Backend: store, consulta, contratos y API de etiquetado | 102 aprobadas, sin omisiones, en el entorno Python 3.11 de T3. |
| `git diff --check` | Sin errores. |

Las diez comprobaciones de navegador cubren:

1. Borrador y reserva conservados al paginar, cambiar de pestaña, buscar y actualizar.
2. Cancelar/aceptar el cambio de caso y deshacer una edición.
3. Orden del servidor, fechas inválidas/válidas, filtros por pestaña y limpieza.
4. Una búsqueda lenta no sustituye el resultado más reciente.
5. Recuperar la última página válida después de reducirse el total.
6. Error de consulta y ausencia de coincidencias sin mostrar tarjetas anteriores.
7. Guardado en curso, campos bloqueados y contadores actualizados al cambiar de pestaña.
8. Apertura directa desde calidad de un caso fuera de la primera página.
9. Liberación de una reserva que llega tarde para el caso anterior.
10. Reintento de apertura de un detalle tras un error.

Ejecutar desde `frontend` con Chromium instalado para Playwright, o indicar un
canal disponible. En esta máquina se usó Edge, porque Chrome no estaba instalado:

```powershell
$env:PLAYWRIGHT_CHANNEL='msedge'
npm run test:labeling:browser
```

Las pruebas usan el servidor local en el puerto 4317 y generan artefactos de
fallo en `frontend/test-results`, excluido de Git. Los modelos usan el runner
de Node existente; no se agregan dependencias de producción.

## Límites y siguiente tarea

La ejecución T-SQL real, equivalencia del hash/colaciones con el controlador y
concurrencia SQL siguen pendientes en T8, como se documentó en T3. Las pruebas de
interacción prueban los componentes y el servicio reales con respuestas API
sintéticas; no acreditan un despliegue ni la aceptación con datos de Azure.

La grabación del fixture está marcada no disponible. Esta comprobación no valida
la reproducción ni el recorte de sus controles; ese arreglo corresponde a T7.
Tampoco constituye la aceptación visual final de tarjetas y distribución.

No se creó commit, push ni despliegue. La siguiente tarea es **T5: renovar las
tarjetas**, seguida por distribución adaptable (T6), reproductor (T7) e integración (T8).

## Guías consultadas

- ECC: `frontend-patterns`, aplicado a estado por pestaña, formulario controlado,
  separación de selección y consultas y estados de carga/error.
- Guía local de Next.js: `node_modules/next/dist/docs/01-app/01-getting-started/05-server-and-client-components.md`.
- Context7: React (documentación actual, sin índice específico para 19.2.8) sobre
  [limpieza de efectos](https://react.dev/learn/synchronizing-with-effects) y
  [notificaciones desde eventos](https://react.dev/learn/you-might-not-need-an-effect).
- Context7: [Playwright](https://playwright.dev/docs/mock) para respuestas
  sintéticas y [esbuild](https://esbuild.github.io/api/) para el fixture de navegador.
