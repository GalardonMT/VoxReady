# T12. Revisión y preparación de entrega

Rama `feat/linea-base-corporal`. Revisión local del 14 de diciembre de 2026.

## Estado de la entrega

El cambio completo de T1 a T12 está preparado para revisión en la rama. La
implementación registra una referencia personal sentada, la reutiliza por
sesión, compara solo cabeza, hombros y tronco evaluables y explica las zonas
excluidas o no observables en el informe. El recorrido y sus pruebas locales se
describen en los [cierres T10](CIERRE_TAREA_10.md) y [T11](CIERRE_TAREA_11.md).
La opción `BODY_CALIBRATION_ENABLED` sigue en `false` por defecto.

## Revisión de código y seguridad

- La API exige identidad y pertenencia a la sesión/cuenta; el store filtra por
  usuario y empresa. La referencia de una entrevista queda fijada de forma
  inmutable. Las pruebas SQL cubren cruces de cuenta y empresa e idempotencia.
- El procesamiento de imágenes requiere consentimiento registrado, valida
  formato y tamaño, limita la lectura por chunks y usa una URL de visión HTTPS
  o loopback con token interno. Las respuestas de calibración se marcan
  `Cache-Control: no-store`.
- La captura pide solo video, libera la cámara al terminar y no persiste las
  imágenes en la aplicación. Se guardan medidas, calidad, exclusiones y
  metadatos de la referencia. El borrado interno de las tablas está probado.
- La puntuación omite zonas excluidas y no evaluables; el informe no inventa
  ceros, notas ni confianza cuando faltan resultados. Las sesiones anteriores
  conservan su identificación de método.

Esta revisión es de código y pruebas locales; no equivale a una auditoría de
seguridad del despliegue ni demuestra la configuración de proxy o telemetría.
No se detectó un defecto nuevo que exija cambiar el código en T12.

## Condiciones antes de activar

1. Acordar con VISUM los umbrales `BODY_CONTINUITY_NOISE_FLOORS` por medida
   usando ejemplos reales, y revisar si la política `continuity-draft-v1`
   corresponde al criterio editorial esperado. Con `{}` la postura queda no
   evaluable.
2. Probar con voceros sentados y cámara física: encuadre, calidad por zona,
   gestos naturales, cambio de cámara, exclusiones y acceso al escenario.
3. Probar en un entorno desplegado con API, SQL, visión y worker reales;
   verificar la migración, claves de recibo, token interno, autorización entre
   empresas, límites de carga, retención de logs/proxy/telemetría y la salida
   sin referencia. Mantener la opción desactivada hasta cerrar esa prueba.
4. El flujo de borrado completo de cuenta incorporado después en `main` ya
   llama a `purge_account_data`; verificarlo también en el entorno desplegado.
   Revisar con el equipo el tratamiento de referencias creadas en una sesión
   cuando la solicitud borra solo esa sesión.

## Diff y propuesta de commit

Después de este cierre se integró el `main` actualizado en la rama para
preparar el PR. Se resolvieron los conflictos de consentimiento, borrado,
informes y límites de carga. La verificación posterior incluye compilación de
producción, pruebas dirigidas y SQL Server local. La activación sigue pendiente.

Mensaje propuesto para la revisión del commit:

`feat: completar informe y verificación de referencia corporal`

Al revisar, incluir los archivos nuevos que `git diff` no muestra hasta
agregarlos al índice: pruebas de navegador y cierres T10 a T12. No activar la
opción corporal como parte del commit.
