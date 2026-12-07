# Detalle de escenario del vocero

El catálogo muestra título, categoría, dificultad, duración estimada y cantidad de preguntas. «Ver escenario» abre una pantalla con el contexto, público interno, enfoque de comunicación, mensajes clave y líneas rojas. Las preguntas se revelan durante la entrevista.

«Empezar escenario» prepara la sesión y continúa al consentimiento y la comprobación de dispositivos. Revisar el detalle no crea sesiones ni solicita cámara o micrófono. El regreso al catálogo conserva búsqueda, filtro, página, desplazamiento y foco.

Las entradas desde microlecciones, Mi Progreso y «Practicar de nuevo» del inicio usan el mismo detalle. Una práctica agendada conserva su vínculo con la cita y permite reanudar su sesión existente.

## Contrato y seguridad

- `GET /v1/scenarios` incluye `questionCount`. `GET /v1/scenarios/{id}` agrega `optics`, `keyMessages` y `redLines`. Se mantienen los alias sin `/v1`.
- Las respuestas usan esquemas explícitos y `Cache-Control: private, no-store`. El detalle no entrega texto ni identificadores de preguntas.
- La visibilidad se resuelve en el servidor con la identidad y empresa autenticadas, y exige escenario y tema disponibles.
- `POST /v1/me/schedule/{id}/start` acepta opcionalmente `scenarioId`. Devuelve conflicto si la cita cambió de escenario después de revisarlo; el cuerpo anterior sigue siendo compatible.
- La preparación conserva la clave de idempotencia ante fallos, recupera la sesión antes de repetir su creación y evita envíos simultáneos. Las respuestas de una vista abandonada no cambian la navegación.
- El consentimiento sigue siendo obligatorio. Cancelar un envío pendiente impide que su respuesta tardía abra la entrevista. Un cambio de política exige renovar las confirmaciones.

No se agregan dependencias, variables de entorno ni migraciones.

## Validación local del 7 de diciembre de 2026

La rama incorpora `main` hasta `ae0d818`. La compilación de producción y TypeScript pasaron, junto con ESLint de los archivos modificados.

- Frontend: 50 pruebas de flujo, consentimiento, navegación, medios, progreso, microlecciones y modelo del inicio.
- Backend: 68 pruebas de escenarios, agenda, rutas y datos del inicio. Se ejecutaron con conexiones ODBC externas bloqueadas; las consultas de lectura se verificaron con una base de prueba en memoria.
- Navegador: 18 casos del flujo integrado, con API interceptada y medios sintéticos. Incluyen respuesta perdida, doble clic, reintentos, escenario retirado, cita modificada, consentimiento fallido, política renovada, cancelación pendiente, dispositivos denegados y acceso vencido.
- Presentación y accesibilidad: 18 comprobaciones adicionales. Catálogo y detalle sin desbordamiento a 320, 390, 768 y 1440 px; controles principales de 44/48 px; teclado, foco, referencias ARIA y movimiento reducido comprobados. El consentimiento recibe foco en su encabezado y permite continuar hacia los selectores con Tab.
- Contraste de texto medido en las vistas nuevas una vez terminadas las transiciones: catálogo, mínimo 5,67:1 en claro y 7,61:1 en oscuro; detalle, 6,24:1 y 7,61:1. No equivale a una certificación de accesibilidad de toda la plataforma.

Las pruebas de navegador bloquearon solicitudes externas y usaron la tipografía alternativa del sistema al bloquear Google Fonts. No se usaron cámara, micrófono ni servicios Azure reales. Tres pruebas heredadas de autenticación de `test_flow_regression.py` tenían fallos comprobados en la base anterior y quedan fuera de esta selección; no se afirma que la suite completa pase.

## Comprobación antes de producción

1. Con dos empresas de prueba, comprobar que cada vocero solo puede listar y abrir sus escenarios asignados, incluidos accesos directos por identificador.
2. Recorrer catálogo, detalle, consentimiento y entrevista con datos reales de prueba. Verificar que el texto de las preguntas no aparezca antes de la entrevista.
3. Repetir desde una microlección, una cita y una práctica reciente. Reintentar una cita iniciada y comprobar que conserva su sesión.
4. Cambiar o cancelar una cita después de abrir su detalle y confirmar que no se inicia el escenario anterior.
5. Verificar cámara, micrófono, permisos denegados, cancelación y política de retención en el entorno de destino.

Estas comprobaciones contra Azure y dispositivos físicos están pendientes. La validación local no demuestra un despliegue ni una prueba integral de infraestructura.
