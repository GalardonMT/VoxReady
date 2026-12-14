# Cierre T8. Reutilización y recuperación en la preparación corporal

Rama `feat/linea-base-corporal`. Cambios locales, sin publicación ni despliegue.

## Comportamiento

- Para reutilizar, el vocero confirma que sigue sentado con la misma cámara y
  una disposición similar. La comprobación conserva 10 s cómodos + 15 s hablando.
- Puede seleccionar otra cámara. El cambio descarta el intento y cualquier
  evaluación anterior sin confirmar y propone registrar una referencia nueva
  de 10 + 25 s. La preferencia de cámara se comparte con la entrevista mediante
  el mecanismo local existente; no se envían IDs de dispositivos al backend.
- Una desconexión detiene la captura, libera la cámara y pide conectar o
  seleccionar otra. No se mezclan muestras de cámaras distintas.
- La calidad parcial indica las zonas disponibles y las que quedarán sin
  evaluar. Permite comenzar con esas medidas; la calidad no se presenta como
  una nota de desempeño.
- Un encuadre no comparable pide reajustar o registrar de nuevo. Un extractor
  incompatible pide actualizar la referencia. La referencia guardada no se
  reemplaza al comprobarla.
- Si la referencia cambió en otra ventana o venció la evaluación, se descarta
  el comprobante anterior, se consulta el estado y se exige otra comprobación.
  Si falla esa consulta, la captura queda bloqueada hasta reintentar o elegir
  continuar sin evaluación corporal.
- Si cambian las condiciones de procesamiento, se obtiene la configuración
  actual de la sesión y se vuelve al consentimiento técnico para revisarla.
- Si falla la consulta de la referencia pero se conoce que la sesión sigue sin
  selección, puede continuar sin evaluación corporal: el backend debe confirmar
  esa ausencia antes de abrir la entrevista. No se omiten los controles técnicos.
- Los reintentos de confirmación conservan la clave y recuperan selecciones
  fijas. La selección de cámara se bloquea al confirmar para evitar cambiar un
  resultado cuyo guardado todavía podría estar en curso.

La captura conserva los medios solo en memoria durante el intento y los libera
al fallar, detener o salir. No se conserva un lote para reenviarlo después de un
fallo de evaluación: se pide repetir. La recuperación de una confirmación usa
su comprobante y clave, sin necesitar esas imágenes. Al volver desde la caché
del navegador se consulta nuevamente el vínculo de la sesión.

## Verificación

- 40 pruebas frontend aprobadas: captura temporal, mensajes por calidad,
  composición del flujo real, vuelta al consentimiento, catálogo y regresión
  del consentimiento técnico.
- TypeScript, ESLint selectivo, build de producción y `git diff --check`.
- Navegador Edge con componente React real, cámaras y API simuladas: comprobación
  de 25 s, calidad parcial y exclusión de tronco, conflicto de referencia,
  cambio de cámara durante captura, desconexión, cambio de condiciones y
  continuación sin evaluación durante un fallo de consulta.

No se usaron dispositivos físicos ni se realizó una entrevista completa con IA.
El cálculo personalizado y su informe corresponden a T9/T10. Esta tarea no
modifica la fórmula de expresión ni el resultado global.

## Siguiente tarea

T9 debe aplicar la referencia fijada en el análisis del video real, respetar las
exclusiones y ausencias y retirar los respaldos que vuelvan a usar criterios
corporales generales para estas sesiones.
