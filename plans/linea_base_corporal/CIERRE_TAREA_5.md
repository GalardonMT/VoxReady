# Cierre T5. Versiones de la referencia por cuenta y empresa

Rama `feat/linea-base-corporal`. Base `32afb73`.

El [almacenamiento](../../backend/body_calibration_store.py) agrega versiones
inmutables a la cuenta del vocero. La última revisión es la activa. El historial
se pagina por número de revisión. Un bloqueo transaccional por cuenta y empresa
resuelve dos confirmaciones concurrentes. Repetir una captura confirmada con el
mismo contenido devuelve la misma versión.

La [API de calibración](../../backend/body_calibration_api.py) comprueba cuenta,
empresa, sesión y acuse de consentimiento antes de recibir la captura. Valida
de nuevo ese acceso antes de enviar los fotogramas a visión y antes de emitir el
comprobante. El [comprobante firmado](../../backend/body_calibration_receipt.py)
vence a los diez minutos y solo sirve para el usuario, empresa, sesión y acuse
originales. El escritor de T5 está preparado para que T6 confirme el guardado y
fije la referencia para la entrevista dentro de la misma transacción.

El [endpoint interno de visión](../../voxready-vision/core/body_calibration_api.py)
procesa la captura inicial en memoria, con límites para el cuerpo y cada JPEG.
SQL guarda las medidas y su calidad junto con los identificadores y versiones
mínimos. La captura no se incluye en la tabla, el comprobante ni los errores.
El turno de captura registra solo un identificador y vencimiento.

## Operación y verificación

- Pasaron 47 pruebas de backend y 40 de visión. El endpoint interno se probó
  con MediaPipe y 70 JPEG sintéticos en memoria. El contenedor temporal de SQL
  Server se eliminó al terminar las pruebas.
- La [migración](../../backend/body_calibration_migration.py) forma parte de la
  preparación normal de Azure SQL. Se probó en un SQL Server temporal local.
  Permite revertir en una base vacía y protege los datos si ya existen.
- El borrado interno recibe usuario y empresa, y elimina los registros nuevos
  de esa cuenta bajo el mismo bloqueo de escritura. Queda conectar esta operación
  cuando exista un flujo de eliminación de cuentas. T6 debe eliminar primero
  sus futuros vínculos de sesión dentro de la misma transacción de borrado.
- Se verificaron los límites de captura, consentimiento, ámbitos del comprobante,
  vigencia y aislamiento. En SQL Server local se comprobaron concurrencia,
  paginación, reintentos, migración, reversión vacía y borrado por cuenta.
- Context7 se usó para consultar [bloqueos transaccionales en SQL Server](https://learn.microsoft.com/en-us/sql/relational-databases/system-stored-procedures/sp-getapplock-transact-sql),
  [validación estricta en Pydantic 2.9.2](https://docs.pydantic.dev/2.9/concepts/strict_mode/),
  [lectura por bloques en FastAPI](https://fastapi.tiangolo.com/reference/request/),
  [respuestas por bloques en HTTPX](https://www.python-httpx.org/async/) e
  [identificación de imágenes en memoria con Pillow](https://pillow.readthedocs.io/en/stable/reference/Image.html).

## Configuración para integración posterior

La captura está desactivada por defecto. Para una prueba integrada controlada,
configurar estas variables con los mecanismos de secretos del entorno.

| Servicio | Variables |
|---|---|
| API | `BODY_CALIBRATION_ENABLED`, `BODY_CALIBRATION_VISION_URL` como origen HTTPS o HTTP de loopback, `BODY_CALIBRATION_VISION_TOKEN`, `BODY_CALIBRATION_RECEIPT_KEY_ID`, `BODY_CALIBRATION_RECEIPT_KEYS`. |
| Visión | `BODY_CALIBRATION_VISION_TOKEN` compartido con la API y `BODY_CALIBRATION_POSE_MODEL` como ruta local explícita al modelo. |

Para la firma usar un mapa JSON de identificador a secreto base64 con mínimo
32 bytes por clave. Mantener la clave anterior al menos durante la vigencia de
sus comprobantes al rotar. Usar un secreto distinto para el tráfico API–visión.
La ruta interna requiere el encabezado `X-VoxReady-Body-Token`.

Las comprobaciones de proxy, telemetría y tiempos de respuesta en el entorno
desplegado quedan para integración. La siguiente tarea es T6, que agrega la
comprobación de reutilización y fija la referencia de cada entrevista. La vista
del vocero corresponde a T7 y T8.
