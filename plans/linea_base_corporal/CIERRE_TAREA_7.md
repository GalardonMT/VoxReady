# Cierre T7. Pantalla en el flujo real y referencia disponible para el worker

Rama `feat/linea-base-corporal`. Implementación local; sin commit, push ni despliegue.

## Flujo del vocero

La página real `/spokesperson` incorpora `BodyCalibrationView` después de
`TechConsentView` y antes de montar `LiveSessionView`. Las sesiones habilitadas
por el backend pasan por esta preparación. Las sesiones históricas mantienen
su recorrido; una sesión que requiere calibración no puede omitirla porque se
desactive la función después de crearla.

La pantalla conserva cámara grande, instrucciones breves, exclusiones visibles
bajo «Si prefieres excluir una zona» y botones secundarios de menor contraste.
El registro inicial conserva 10 s cómodos + 25 s hablando. La comprobación de
reutilización usa 10 s cómodos + 15 s hablando, con contador por fase y el texto
aprobado centrado, precedido por «Lee o explica el siguiente texto a tu ritmo».
Los gestos son opcionales. No se muestran historiales ni versiones al vocero.

Una evaluación válida o parcial habilita «Comenzar escenario». Esa acción
confirma la selección en el servidor antes de iniciar la entrevista. Reutiliza
la misma clave en reintentos de resultado incierto y recupera un vínculo ya
confirmado. También permite registrar de nuevo, detener o continuar sin
evaluación corporal con ausencia explícita.

La cámara seleccionada en el paso técnico se usa sin pedir audio. La captura
envía JPEG transitorios a la API autenticada: no usa MediaRecorder, Blob Storage,
archivos, caché persistente ni transcripción. Al terminar, detener, navegar o
desmontar se liberan los tracks. Un permiso concedido después de salir también
libera el stream. La grabación de entrevista se inicia en su vista posterior.

## Persistencia y entrega al worker

El componente usa los endpoints reales de consentimiento, evaluación y
confirmación desarrollados en T5/T6. El servidor calcula las medidas y su calidad,
emite el comprobante y guarda los agregados en `body_baseline` y el vínculo
inmutable en `session_body_reference` al confirmar. La continuación sin evaluación
guarda el motivo, sin inventar medidas.

`DatabaseService.get_session_context(session_id, job_id)`, utilizado por el
pipeline real del worker, ahora incluye `body_reference`. Contiene las medidas
y calidad de la versión fijada, revisión, versiones de contrato/scoring,
comprobación y exclusiones de esa entrevista. La consulta exige la misma sesión,
vocero y empresa, y enlaza el consentimiento y la referencia por sus IDs exactos.
Crear una referencia posterior no modifica esa lectura.

Los trabajos por HTTP y por cola usan esta lectura desde SQL; los mensajes de
cola siguen identificando sesión/job y no duplican agregados ni transportan
imágenes de calibración. Una selección obligatoria ausente, referencia ajena,
JSON inválido, medios o versión incompatible detiene el trabajo en lugar de
elegir otra referencia. Una ausencia explícita se conserva como `unavailable`.

**T9 sigue pendiente:** conectar estos datos con la extracción y comparación del
video completo, sustituyendo los cálculos corporales generales y sus respaldos.
**T10 sigue pendiente:** mostrar puntuación, ausencias y explicación en informes.
La lectura del worker de T7 no significa que la puntuación personalizada ya se
esté aplicando. Mantener el despliegue general deshabilitado hasta completar
estas dependencias y las comprobaciones de entrega.

## Verificación

- Build de producción: `npm run build -- --webpack`, aprobado.
- TypeScript y ESLint de los archivos frontend modificados: aprobados.
- Frontend: 35 pruebas de captura, transición de la página real, consentimiento
  y catálogo aprobadas. Incluyen 35 s iniciales y comprobación de 25 s, huecos,
  cancelación, sesión histórica y conservación del escenario elegido.
- Backend: 37 pruebas de firma/API/SQL local y 44 de flujo/escenarios aprobadas.
  La prueba SQL comprueba que el worker lee la revisión 1 después de crear la
  revisión 2 y rechaza otro propietario. Las fixtures de regresión de identidad
  y sesiones históricas se aislaron de SQL; no se cambió la autenticación.
- Worker: 25 pruebas de lectura/contexto y persistencia de progreso aprobadas.
- Edge con componente React, cliente API y cámara simulada: comprobación de
  25 s en tiempo real, texto centrado, aparición del botón al evaluar, fallo de
  confirmación/reintento con la misma clave, recuperación de vínculo fijo,
  detención sin envío, permiso tardío sin tracks huérfanos y diseño a 390 px.
- `git diff --check`: aprobado.

La prueba de navegador intercepta las respuestas de API y sustituye el destino
de entrevista por un indicador. Las pruebas de composición verifican el paso
real a `LiveSessionView`; las de SQL verifican persistencia y lectura del worker.
No se ha ejecutado una entrevista completa con cámara física ni análisis IA de
extremo a extremo. No hay verificación de Azure/Vercel ni despliegue en esta tarea.

## Siguiente tarea

T8 revisa los recorridos de reutilización y resolución de problemas en producto:
cambios de cámara, encuadre, políticas y calidad parcial. La pantalla ya incluye
las acciones básicas necesarias para conservar la experiencia aprobada.
