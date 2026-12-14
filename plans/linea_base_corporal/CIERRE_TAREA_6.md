# Cierre T6. Referencia fijada por entrevista y prueba local

Rama `feat/linea-base-corporal`. Base `32afb73`.

La confirmación guarda la referencia y su vínculo con la sesión en una
transacción. Permite registrar una nueva, reutilizar una ya comprobada o
continuar sin medición corporal. Cada entrevista conserva la versión elegida.
La selección vuelve a estar disponible al recargar o recuperar una petición
cuya respuesta se perdió. Los reintentos con la misma clave y contenido
recuperan el resultado confirmado incluso si el comprobante venció después.

La comprobación de reutilización captura cinco segundos y verifica cobertura,
versiones y encuadre. Usa las medidas de la referencia guardada del propietario.
Evalúa la escala y posición de la imagen con las tolerancias provisionales
acordadas. Las exclusiones adicionales se guardan en la entrevista sin modificar
la referencia anterior.

Las sesiones nuevas habilitadas reciben la versión de contrato al crearse.
Antes de iniciar turnos, emitir la URL de carga o finalizar, el servidor exige
una selección corporal confirmada. El marcador nullable conserva la ruta de
sesiones anteriores. Los vínculos se eliminan primero en el borrado por cuenta.

## Verificación

- 62 pruebas de backend aprobadas, incluyendo SQL Server local, firma,
  lectura y confirmación por API, escenario e inicio de turnos.
- 50 casos del servicio de visión, con nuevos casos para la comprobación de
  cinco segundos, encuadre, exclusiones y compatibilidad.
- Recorrido HTTP entre página local, API, visión real y SQL Server. Se usó una
  ilustración de la guía repetida para comprobar formatos y transacciones.
  Crear, repetir confirmación, reutilizar y continuar sin medición funcionaron.
- En Edge se comprobó confirmación sin medición, repetición y recuperación al
  recargar. Se revisó la página a 1440 px y 390 px, con la cámara apagada.
- Los datos sintéticos del recorrido se retiraron de la base de demostración
  antes de dejar disponible la prueba del usuario.

La prueba con la webcam del vocero queda disponible para revisión manual.
El análisis con grabaciones completas e informes se integra en T9 y T10.
Los parámetros instrumentales y de puntuación continúan provisionales.

## Prueba local disponible

La aplicación de demostración está en `http://127.0.0.1:8766`. Usa una cuenta
sintética y una base `VoxReadyBodyDemo_*` en SQL Server local. La cámara se activa
al solicitarla en la página. Conserva los agregados, la calidad y las versiones.

El recorrido presenta cámara grande, captura de 10 +25 s, comprobación de 5 s,
historial y selección fija por sesión. La pantalla integrada del vocero se
trabaja en T7 y T8. Véase [la guía de prueba local](PRUEBA_LOCAL_T6.md).

Los servicios locales permanecen en ejecución para esa prueba. Sus identificadores
y configuración de demostración se registran fuera del repositorio, en la
carpeta de artefactos de esta conversación. La base de producción no se usó.
