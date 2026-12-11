# Cierre T4. Referencia personal y comparación temporal

Rama `feat/linea-base-corporal`. Base `32afb73`.

El [motor corporal](../../voxready-vision/core/body_reference.py) agrega los 10 s
en postura cómoda y los 25 s hablando. Conserva medianas, rango natural al
hablar y cobertura por medida. La referencia necesita un 80% de tiempo útil
por fase. Los huecos, fotogramas inválidos y zonas excluidas conservan su efecto
en la cobertura. El resultado se puede serializar sin series de fotogramas.

El comparador toma una referencia y una política explícita de puntuación.
Detecta cambios de al menos 3 s en la línea temporal de la entrevista. Cuenta
solo intervalos consecutivos observados y usa la intersección de las medidas
de cada zona. Un evento que cruza dos preguntas conserva su duración global y
aparece con el tramo correspondiente a cada pregunta. Si falta cobertura,
la zona queda sin nota y el resultado muestra qué zonas aportaron al agregado.

El método admite asimetrías estables y ángulos que cruzan ±180°. La variante
provisional de referencia usa la amplitud P90−P10 de la fase cómoda para detectar
una captura inestable. Los límites iniciales son 30° o 0,35 anchuras de hombros,
según la unidad. El margen instrumental de cada medida se suministra de forma
explícita. Aún requiere estimación con webcam y revisión con ejemplos VISUM.

## Verificación local

- 29 pruebas aprobadas en Python 3.11, incluida la integración con MediaPipe.
- Los cinco ejemplos del contrato se ejecutan contra el motor y mantienen sus
  resultados esperados. Se agregaron pruebas de turnos, huecos, cobertura
  conjunta, ángulos envolventes, variación en reposo y versiones incompatibles.
- Con el modelo real y la ilustración frontal de la guía se hizo una prueba
  conjunta de T3 y T4 en memoria, repitiendo una imagen fija. La calibración
  resultó parcial, con cabeza y hombros evaluables y tronco sin nota. Esta
  prueba comprueba compatibilidad de datos entre módulos.
- Ejecutar desde `voxready-vision`. La variable `VOXREADY_TEST_POSE_MODEL`
  habilita también la prueba del extractor con el archivo de modelo local.

```powershell
python -m pytest -q
```

T5 incorporará el guardado de versiones y sus controles de acceso. T9 conectará
el comparador al worker y a los tiempos reales de las grabaciones. La puntuación
en entrevistas reales requiere ambas integraciones y validar los parámetros.
