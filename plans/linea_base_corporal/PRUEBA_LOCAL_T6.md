# Prueba local de T6

Esta aplicación permite preparar la postura con webcam y continuar al paso de
inicio del escenario. Usa los servicios reales de calibración y guardado.
La entrevista completa se conecta en la integración del escenario.

## Recorrido para revisar

1. Abrir la dirección local proporcionada al iniciar la aplicación.
2. Leer y aceptar el aviso de procesamiento de imágenes.
3. Activar la cámara, sentarse cómodamente y dejar visibles rostro y hombros.
4. Pulsar **Registrar postura · 35 s**. Mantener la pestaña visible durante
   los 10 s cómodos y los 25 s hablando con naturalidad.
5. Al terminar aparece **Comenzar escenario**. Pulsarlo guarda la selección y
   avanza cuando el servidor confirma correctamente.
6. Para otra preparación, pulsar **Volver a la preparación**. Si ya existe
   una referencia personal, la acción principal será **Comprobar postura · 25 s**:
   10 segundos en postura cómoda y 15 segundos hablando con el texto de prueba.
   El contador se reinicia en cada etapa. Al finalizar la evaluación aparece
   **Comenzar escenario**. La comprobación conserva la referencia personal.
   Si cambió la disposición, usar **Volver a registrar mi postura**.

Texto de prueba centrado, precedido por «Lee o explica el siguiente texto a tu ritmo»:

«Para organizar una tarea en equipo, propongo tres pasos: primero, escuchar
las ideas de todos; después, elegir una solución clara; y finalmente, revisar
juntos el resultado para aprender y mejorar en el siguiente intento».

La fase hablada dura 15 segundos. El texto está pensado para unos 15 segundos
de lectura; no se exige terminarlo ni seguir una velocidad determinada.
Los gestos son opcionales y la indicación también queda centrada.

El protocolo `capture-seated-recheck-v3` comprueba cobertura de imagen en ambas
etapas y compara el encuadre durante la postura cómoda. No penaliza los gestos
del habla ni sustituye la referencia inicial de 35 segundos. Los comprobantes
anteriores conservan su versión y duración de 5 o 15 segundos.

Validación del ajuste: 45 pruebas de referencia, comprobación y transporte de
visión y 33 de firma/API de backend aprobadas. Edge con cámara y API simuladas
verificó las dos etapas en tiempo real, el contador de habla, el texto visible,
la aparición del botón al terminar, el reintento de confirmación y la recuperación
al recargar. La revisión con webcam física queda a cargo del usuario.

El historial, las versiones y los datos de sesión se gestionan internamente.
La vista del vocero muestra cámara, una indicación por fase y la acción para
continuar. Ante un error de confirmación, el mismo botón permite reintentar.

La página guarda únicamente el identificador de sesión en `sessionStorage`
para recuperar la selección al recargar. Fotogramas y comprobantes de evaluación
se mantienen en memoria durante la operación. Se envían imágenes al servicio
local de visión. La captura funciona con la cámara y el audio permanece apagado.

Si una zona queda fuera de cuadro, podrá aparecer sin evaluar. El encuadre
sentado puede ocultar las caderas y dejar el tronco sin medición. Se puede
continuar con las zonas disponibles o ajustar y repetir. **Si prefieres excluir
una zona** permite omitir cabeza, hombros o tronco por decisión del usuario.

## Inicio del entorno

El archivo de entrada es `scripts/body_calibration_local.py`. Se ejecuta con un
Python que tenga las dependencias del backend y ODBC Driver 18. Se conecta
exclusivamente a SQL Server en `127.0.0.1` con el puerto y contraseña de pruebas
entregados en `BODY_TEST_SQL_PORT` y `BODY_TEST_SQL_PASSWORD`.

```powershell
& 'scratch\rubric-venv\Scripts\python.exe' scripts/body_calibration_local.py --port 8766
```

La configuración de API y firma utiliza `BODY_CALIBRATION_ENABLED`,
`BODY_CALIBRATION_VISION_URL`, `BODY_CALIBRATION_VISION_TOKEN`,
`BODY_CALIBRATION_RECEIPT_KEY_ID` y `BODY_CALIBRATION_RECEIPT_KEYS`.
El servicio local de visión recibe `BODY_CALIBRATION_VISION_TOKEN` y la ruta del
modelo en `BODY_CALIBRATION_POSE_MODEL`. El origen de visión debe ser un puerto
de loopback configurado por quien inicia la prueba.

Por defecto la aplicación crea una base nueva con nombre
`VoxReadyBodyDemo_<identificador>`. El nombre se muestra al iniciar. Para
retomar el mismo historial después de reiniciar, pasar ese nombre en
`BODY_LOCAL_DATABASE`. La aplicación acepta únicamente nombres con ese prefijo.
El cierre del proceso conserva la base para permitir revisar sus agregados.

El servidor se vincula a `127.0.0.1` y acepta únicamente Host y Origin locales
del puerto seleccionado. Sirve una credencial aleatoria a la página y la
requiere para operar los endpoints. Usa un único vocero sintético dentro de
una empresa sintética. El archivo evita cargar `backend/main.py` y los archivos
de entorno habituales del producto.

## Finalización

Cerrar la pestaña libera la cámara. Detener los procesos locales de prueba y
el contenedor temporal de SQL cuando termine la revisión. Antes de eliminar
una base o un contenedor, comprobar su nombre exacto contra los identificadores
de esta prueba. El historial mostrado pertenece a la base local creada para
esta revisión.

La interfaz definitiva del vocero se implementa en T7/T8. Este recorrido prueba
los servicios y las decisiones de T6. La entrevista y su informe se conectan en
las tareas posteriores.
