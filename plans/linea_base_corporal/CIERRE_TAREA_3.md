# Cierre T3. Extracción y calidad por fotograma

Rama `feat/linea-base-corporal`. Base `32afb73`.

El servicio de visión ya tiene [un extractor compartido](../../voxready-vision/core/body_extractor.py)
para fotogramas de calibración y entrevista. Usa MediaPipe Tasks en CPU, permite
detectar una segunda pose y lee JPEG o píxeles BGR en memoria. Devuelve cinco
medidas 2D, calidad por medida, motivos de exclusión y el tiempo dado por el
consumidor. La versión de ejecución y el SHA-256 del modelo permiten comprobar
compatibilidad antes de comparar referencias.

Las [medidas](../../voxready-vision/core/body_measurements.py) preservan el
signo de la inclinación de hombros, la inclinación y posición relativa de
cabeza y el eje frontal del tronco. Las caderas ocultas dejan el tronco sin
valor. Se adoptó un mínimo instrumental provisional de 10% del ancho de hombros
para descartar ejes de orejas o tronco casi indistinguibles. La API existente
ahora distingue una imagen decodificada de un rostro detectado.

## Verificación local

- Python 3.11.16, MediaPipe 1.3.0 y OpenCV 5.1.0 en un entorno aislado de
  Windows. Modelo Pose Landmarker Lite float16 v1, SHA-256
  `59929e1d1ee95287735ddd833b19cf4ac46d29bc7afddbbf6753c459690d574a`.
- 14 pruebas aprobadas, incluida una de integración con el modelo real. Los
  casos cubren ángulos con signo, independencia de escala y aspecto en la
  geometría, caderas y orejas no observables, confianza ausente o insuficiente,
  ejes casi degenerados e imágenes vacías o inválidas.
- Se invocó localmente el manejador existente `/analyze-frame` con una imagen
  vacía y con la ilustración frontal. Ambas se decodificaron, y `face_detected`
  solo se activó en la ilustración. Esta comprobación no abrió un servidor HTTP.
- Se probaron las tres ilustraciones de la guía en memoria a dos tamaños y dos
  niveles de compresión. Frontal y tres cuartos produjeron medidas de cabeza
  y hombros. El perfil presentó escala insuficiente y las tres dejaron el
  tronco fuera de cuadro. El detector devolvió dos poses al duplicar la imagen
  frontal en el mismo fotograma y excluyó todas sus medidas.
- JPEG y su decodificación a píxeles produjeron la misma salida para cada
  variante. Esto comprueba ambas entradas del mismo extractor con los mismos
  píxeles. La paridad entre captura y grabación de una entrevista real se
  comprueba al integrar ambos recorridos.
- Cinco series calientes de 70 fotogramas tomaron entre **1,56 y 1,62 s** de
  procesamiento local. Esta medición excluye HTTP, aprovisionamiento del
  servicio y carga concurrente.

Para repetir las pruebas, ejecutar en `voxready-vision` con las dependencias
del servicio y `pytest`. La integración usa el archivo del modelo indicado en
`VOXREADY_TEST_POSE_MODEL`.

```powershell
python -m pytest -q
```

## Evidencia pendiente

En la ilustración frontal, el rango observado al variar tamaño y compresión
fue aproximadamente 0,08° para hombros y 1,04° para inclinación relativa de
cabeza. Es una comprobación de sensibilidad sobre una imagen. La estimación
del piso de ruido para una cámara real requiere secuencias repetidas, incluida
alguna con caderas visibles. Hasta tener esa evidencia, T4 puede usar pisos
explícitos en datos sintéticos y mantener el perfil de producción provisional.

La API de capturas y el worker se conectan en T5 y T9. Las verificaciones con
webcam real, el runtime desplegado y la latencia de extremo a extremo siguen
pendientes. T4 construye la referencia y compara desviaciones sostenidas
usando las medidas y tiempos de T3.

Consulta Context7: [MediaPipe Pose Landmarker](https://developers.google.com/edge/mediapipe/solutions/vision/pose_landmarker)
y [configuración de MediaPipe Tasks en Python](https://developers.google.com/edge/mediapipe/solutions/setup_python).
