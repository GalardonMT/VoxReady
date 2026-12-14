# Línea base corporal personalizada

Fecha: 10 de diciembre de 2026, America/Santiago.
Rama: `feat/linea-base-corporal`.
Base sincronizada: `main` y `origin/main`, commit `32afb736cb8c1a49d79dc28cadc514507e198b4e`.
Estado: T1 a T12 completadas en código y verificación local. La activación
requiere prueba con cámara física, validación en despliegue y umbrales VISUM.

## Objetivo

Después del consentimiento y la comprobación técnica, ofrecer una cámara grande
con instrucciones breves para que el vocero registre una postura sentada cómoda,
adaptada a sus capacidades. Usar esa referencia personal y su rango natural de
movimiento en las entrevistas posteriores, en la puntuación y en el informe.

La referencia no define una postura universal ni permite inferir estados
psicológicos. Una diferencia geométrica por sí sola no demuestra una dificultad
comunicacional. Las reglas iniciales se identificarán como reglas de producto
pendientes de calibración con ejemplos de VISUM.

## Decisiones confirmadas por el usuario

- Incluir pantalla, cálculo, persistencia, reutilización, puntuación e informe.
- Solo postura sentada en esta entrega.
- Captura de 10 segundos en postura cómoda y 25 segundos hablando naturalmente.
- Guardar medidas calculadas y su calidad; no conservar video, audio ni fotos de
  la calibración. Los identificadores, fechas y versiones mínimos permiten
  asociar y reproducir el análisis; no se solicitan antecedentes médicos.
- Referencia vinculada a la cuenta, con versiones y comprobación breve antes
  de cada sesión; ofrecer recalibración ante cambios de cámara o encuadre.
- Cada entrevista conserva la referencia y la versión del método que utilizó.
- Personalizar inicialmente cabeza, hombros y tronco.
- Permitir adaptar u omitir instrucciones por comodidad y capacidades.
- Ante calidad insuficiente: explicar cómo ajustar, permitir reintentar o
  continuar entrenando; las zonas no observables quedan sin evaluar.
- Permitir gestos naturales y analizar cambios sostenidos, no inmovilidad.
- Mostrar ayuda postural durante calibración e informe; en entrevista, solo
  avisos técnicos que afecten la medición.

La guía de calibración y sus fotografías son material de referencia. Las
decisiones anteriores corresponden a las respuestas explícitas del usuario.
Las imágenes lateral y de tres cuartos no implican pedir una captura de perfil.

## Forma de trabajo

Se avanza una tarea a la vez. Cada cierre registra entregable, verificaciones,
limitaciones, cambios pendientes y siguiente tarea. Un diseño terminado no
equivale a una función implementada; una prueba sintética no equivale a una
validación con cámara real o a un despliegue validado.

Se aplica ECC `orch-add-feature` y su pipeline: investigación, plan, pruebas de
comportamiento, implementación, revisión y cierre. Antes de escribir código se
revisa el plan con el usuario; antes de un commit se presenta el cambio y su
mensaje. La preparación autorizada de Git y la documentación se realizan ahora.

## Fases y tareas

| Fase | Tarea | Entregable y criterio de cierre | Estado |
|---|---|---|---|
| 1. Preparación y diseño | T1. Sincronizar base y preparar avance | `main` actualizado, rama solicitada creada, diagnóstico inicial, consultas Context7/ECC, regresión inicial y plan documentados. | Completada; ver [cierre](CIERRE_TAREA_1.md). |
| 1. Preparación y diseño | T2. Definir contrato y experiencia | Diagrama de estados, boceto de pantalla, medidas observables, calidad por zona, captura transitoria, APIs/datos, versionado, ausencias y reglas provisionales de comparación con ejemplos verificables. | Completada: diseño; ver [contrato](CONTRATO_T2.md), [experiencia](EXPERIENCIA_T2.md), [matriz](MATRIZ_T2.md) y [cierre](CIERRE_TAREA_2.md). |
| 2. Motor de medición | T3. Extraer medidas y calidad | Cabeza, hombros y tronco tienen medidas definidas, unidades y estado observable/no evaluable, con la misma interpretación en calibración y entrevista. Distinguir imagen decodificada de persona detectada. | Implementada y verificada localmente. Véase [cierre T3](CIERRE_TAREA_3.md). |
| 2. Motor de medición | T4. Construir referencia y comparación | Estadística robusta por fase, rango natural, cobertura temporal y comparador de cambios sostenidos probados con asimetría inicial, gestos breves, oclusiones y huecos de muestreo. | Implementada y verificada localmente. Véase [cierre T4](CIERRE_TAREA_4.md). |
| 3. Cuenta y sesiones | T5. Persistir versiones de referencia | Migración reversible y store/API autorizados por usuario y empresa; solo medidas, calidad y metadatos mínimos. Idempotencia y concurrencia probadas sin sobrescribir versiones previas. | Implementada con pruebas de SQL Server local. Véase [cierre T5](CIERRE_TAREA_5.md). |
| 3. Cuenta y sesiones | T6. Fijar referencia por entrevista | Comprobación/reutilización, recalibración y continuación sin referencia dejan un vínculo inmutable o ausencia explícita por sesión. Dos pestañas y reintentos no cambian una sesión ya iniciada. | Implementada con pruebas SQL y HTTP. Véase [cierre T6](CIERRE_TAREA_6.md) y [prueba local](PRUEBA_LOCAL_T6.md). |
| 4. Calibración guiada | T7. Implementar cámara grande y captura | Pantalla entre consentimiento y entrevista; registro inicial 10 s + 25 s y comprobación 10 s + 15 s; texto centrado, exclusiones, repetir/cancelar, calidad y limpieza. Agregados confirmados disponibles en el contexto del worker por sesión. | Implementada y verificada localmente; ver [cierre T7](CIERRE_TAREA_7.md). |
| 4. Calibración guiada | T8. Reutilizar y resolver problemas | Comprobación de 10 + 15 s, nueva referencia voluntaria, cambio de cámara/encuadre, calidad parcial y recuperación de condiciones o conflictos. Se permite entrenar con mediciones excluidas. | Implementada y verificada localmente; ver [cierre T8](CIERRE_TAREA_8.md). |
| 5. Evaluación e informe | T9. Integrar análisis personalizado | Worker usa la versión fijada por sesión y tiempos reales; normaliza componentes disponibles y conserva zonas ausentes sin cero ni notas por defecto. | Implementada y verificada localmente; ver [cierre T9](CIERRE_TAREA_9.md). |
| 5. Evaluación e informe | T10. Mostrar resultados explicables | Informe resume cambios sostenidos, calidad y referencia usada; muestra “no evaluable” donde corresponde. Áreas y métricas derivadas no reintroducen una nota corporal ausente. Historial identifica diferencias de método. | Implementada y verificada localmente; ver [cierre T10](CIERRE_TAREA_10.md). |
| 6. Verificación y entrega | T11. Verificar recorrido completo | Pruebas funcionales/integración, migración local, permisos entre cuentas/empresas, captura sin almacenamiento, navegador y revisión visual con evidencia separada de pruebas con cámara real. | Verificada localmente con cámara simulada y servicios por componente; cámara física y despliegue pendientes. Ver [cierre T11](CIERRE_TAREA_11.md). |
| 6. Verificación y entrega | T12. Revisar y preparar entrega | Revisión de código y seguridad, documentación final, limitaciones y parámetros VISUM pendientes; diff y propuesta de commit revisables. Entornos y despliegue requieren verificación específica. | Preparada para revisión de cambios; ver [cierre T12](CIERRE_TAREA_12.md). Activación pendiente. |

## Contenido mínimo de T2

1. Recorrido: consentimiento → preparación sentada → captura cómoda → captura
   hablando → confirmación → entrevista; rutas de referencia existente, error,
   reintento, cancelación y continuación sin evaluación corporal.
2. Definir la duración de comprobación breve y cuándo pedir recalibración;
   no reemplazar silenciosamente la referencia mientras el vocero se mueve.
3. Elegir extracción compatible entre navegador y servicio de visión. Evaluar
   reutilizar el extractor servidor con imágenes transitorias frente a ejecutar
   un modelo local. Antes de instalar dependencias, resolver consistencia,
   latencia, límites de carga, privacidad y costo.
4. Garantizar que ninguna ruta de captura usa grabación persistente, Blob Storage,
   colas, cachés o logs con medios. Revisar también archivos temporales y el uso
   de archivos de carga que puedan terminar en disco. Eliminar referencias de
   memoria y detener streams al completar/cancelar.
5. Definir unidades, orientación, efecto de espejo, escala y relación de aspecto;
   distinguir movimiento de cámara de movimiento corporal. Una webcam frontal
   no garantiza medir encorvamiento o flexión del tronco con precisión.
6. Para cada variable: requisitos visibles, cobertura útil, medida central,
   dispersión, motivo de exclusión y versión del extractor. Si las caderas no
   son observables, no inventar un eje del tronco a partir del centro de hombros.
7. Definir muestras con tiempo real y límites de huecos; el worker actualmente
   muestrea a 1–2 FPS y limita fotogramas, por lo que contar frames no basta para
   afirmar duración de una desviación.
8. Definir reglas de cambio sostenido y conversión a puntuación, incluyendo
   duración mínima, tolerancias y ponderación parcial. Deben ser configurables,
   versionadas y presentadas como hipótesis de producto, no límites validados
   científicamente ni criterios aprobados aún por Jorge.
9. Precisar la nota agregada cuando falta postura, para que la exclusión no
   cause una penalización ni una nota perfecta; mantener visibles cobertura y
   comparabilidad. Revisar también expresión/empatía y narrativas consumidoras.
10. Fijar datos/API por cuenta y empresa, transacciones, idempotencia, historial,
    vinculación de sesión y compatibilidad con entrevistas anteriores. Documentar
    consentimiento previo sin asumir un estado persistido que hoy no existe.
11. No aceptar desde el navegador calidad arbitraria ni referencias ajenas.
    Validar finitud, límites, cobertura, versiones y procedencia de medidas.
    Persistir agregados, no series completas de landmarks ni transcripción de
    lo dicho durante los 25 segundos.
12. Definir disponibilidad por versión/capacidad para evitar exponer una pantalla
    cuya API, extractor o worker aún no estén listos. Preparar orden de despliegue
    y rollback que conserve referencias e informes anteriores.

## Hallazgos que condicionan la implementación

- `frontend/src/app/(spokesperson)/spokesperson/page.tsx`: al terminar
  `TechConsentView` pasa directamente a `LiveSessionView`; ahí se insertará el paso.
- `frontend/src/components/spokesperson/TechConsentView.tsx`: abre y limpia
  dispositivos y gestiona consentimiento. La nueva captura debe respetar esa
  gestión sin abrir streams huérfanos ni aceptar respuestas tardías.
- `backend/main.py` y `backend/spokesperson_store.py`: el endpoint de
  consentimiento comprueba acceso y devuelve un acuse; no persiste por sí mismo
  `status=consented`. Integrar la calibración sin asumir una migración global
  del ciclo de vida de las sesiones.
- `voxready-vision/core/analyzer.py`: calcula inclinación absoluta de hombros y
  centro horizontal de hombros; aún no entrega la orientación de cabeza, un eje
  del tronco y calidad por variable suficientes para este objetivo.
- `voxready-vision/main.py`: `face_detected` usa `valid`, que significa imagen
  decodificable; debe distinguirse de detección efectiva de rostro.
- `worker/core/vision_client.py`, `pipeline_orchestrator.py` y
  `report_builder.py`: hay consolidaciones, respaldos y cálculos por turno que
  pueden volver a aplicar umbrales generales o valores por defecto. Deben
  respetar el resultado personalizado y la ausencia explícita de medición.
- Los consumidores del informe deben mostrar ausencia y calidad, sin rellenar
  métricas no medidas con porcentajes de demostración o valores por defecto.
- `worker/services/db_service.py` recupera el contexto de la sesión: el worker
  debe obtener desde ahí la referencia fijada, incluso en reintentos y trabajos
  de cola, en vez de consultar la referencia activa más reciente.
- La ausencia de una medida corporal debe diferenciarse de un fallo técnico
  total de visión; no debe por sí sola impedir el análisis verbal del ejercicio.

## Context7 y documentación consultada

- MediaPipe: [Pose Landmarker](https://developers.google.com/edge/mediapipe/solutions/vision/pose_landmarker),
  consultado para Web y Python, puntos de referencia y calidad de detección.
  Context7 no tenía documentación indexada para `0.10.11`; devolvió la actual.
  Esto no verifica compatibilidad con cada runtime instalado ni valida la
  interpretación comunicacional de una medida. Verificar versiones en T2/T3.
- React: [sincronización con efectos](https://react.dev/learn/synchronizing-with-effects)
  y [useEffect](https://react.dev/reference/react/useEffect), consultado con la
  versión declarada `19.2.8`. Aplicar cancelación y limpieza de recursos al
  cambiar dispositivo, desmontar o repetir capturas; comprobar en el proyecto.
- ECC: habilidades `orch-add-feature` y `orch-pipeline`, para secuencia,
  planificación delegada, revisión y puntos de revisión humana.

## Límites de esta preparación

Solo se han sincronizado ramas, inspeccionado fuentes, ejecutado la regresión
inicial y redactado el plan. No hay funcionalidad nueva, migraciones ejecutadas,
medios capturados, acceso a datos de producción, commit, push o despliegue.
La implementación y sus verificaciones se registrarán en cada cierre posterior.

## Cierre de T2 y siguiente tarea

El usuario aprobó el desglose y autorizó T2. El contrato ya define extracción
transitoria en servidor, medidas 2D, calidad por medida, captura y comprobación,
versionado, API, consentimiento verificable, selección atómica por sesión y
propagación de ausencias hasta los informes. Se revisaron por separado medición
y API; los hallazgos corregidos se documentan en el cierre.

T3 implementó la extracción y calidad por fotograma. El cierre describe las
pruebas numéricas, el ensayo con imágenes de la guía y las limitaciones de
la evidencia. En T4 corresponde construir la referencia agregada y comparar
cambios sostenidos por tiempo observado.

## Criterios transversales de aceptación

- Una asimetría estable de la postura inicial no se penaliza por compararla con
  una postura externa. Gestos breves dentro de la variabilidad personal no
  generan eventos sostenidos.
- Ocultamiento, baja calidad y huecos de muestreo no cuentan como desviación ni
  como estabilidad demostrada. La calidad de detección no es una nota de vocería.
- Recalibrar hoy no altera los resultados de una entrevista anterior.
- Calibrar dos veces o reintentar por un fallo de red no crea versiones o
  vínculos duplicados sin intención; una cuenta no accede a referencias ajenas.
- Ningún tramo de los 10 + 25 segundos se agrega al video final de entrevista.
- Pruebas con datos controlados y pruebas con cámara real se reportan por
  separado; no se presenta calibración empírica de VISUM como ya realizada.
