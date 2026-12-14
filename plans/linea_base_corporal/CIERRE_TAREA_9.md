# T9. Análisis de postura con referencia personal

Rama `feat/linea-base-corporal`. Implementación y verificación locales; sin
commit, publicación ni despliegue.

## Resultado

El worker utiliza la referencia fijada para esa entrevista y calcula cambios
sostenidos respecto de la postura personal de cabeza, hombros y tronco. Una
asimetría presente en la referencia no recibe una penalización por compararse
con una posición externa. La comprobación previa no reemplaza la referencia.

Las zonas excluidas por el vocero o no observables en la referencia permanecen
excluidas. Una medida sin cobertura suficiente, con versión incompatible o
con un problema técnico queda no evaluable. Un fallo de análisis corporal o
la continuación sin evaluación corporal conservan el análisis verbal.

## Medición y tiempo

- El servicio interno de visión comparte extractor, modelo, versiones y límites
  con calibración. Recibe lotes transitorios de imágenes de entrevista y devuelve
  medidas y calidad. El worker reúne la serie y solicita una sola comparación
  global, incluyendo las ventanas de los turnos.
- Se seleccionan fotogramas usando sus tiempos de presentación de origen,
  registrados por FFmpeg. Los tiempos se conservan al reducir la cantidad de
  imágenes; no se reconstruyen a partir de índices tras el submuestreo.
- Eventos: desviación por el mismo lado durante al menos 3 s; un retorno,
  pérdida de detección o hueco mayor que 1,5 s interrumpe la secuencia. Un evento
  que cruza preguntas se detecta una vez y se recorta al informar cada turno.
- Cada medida y la intersección de las medidas elegibles de una zona necesitan
  al menos 70% de cobertura y 5 s observados. La puntuación usa únicamente el
  tiempo comparable, sin atribuir estabilidad ni desviación a los huecos.
- El cambio de aspecto o resolución es evidencia técnica de incomparabilidad.
  Un movimiento corporal por sí solo no se usa para invalidar la comparación.
  El reescalado para transporte no debe ocultar cambios de resolución fuente.
- El límite existente de fotogramas puede dejar huecos excesivos en grabaciones
  largas: en ese caso se devuelve ausencia de medición. No se declara continuidad
  donde el muestreo no la demuestra. Una cámara movida sin evidencia técnica
  independiente todavía puede resultar indistinguible de movimiento corporal.

## Puntuación y persistencia

Por zona: `100 × (1 − tiempo fuera de rango sostenido / tiempo comparable)`.
La postura es el promedio de las zonas evaluables, con cobertura y razones de
ausencia explícitas. No se aplica después una penalización adicional de balanceo
ni se reutilizan bandas de inclinación absoluta.

Expresión conserva sus componentes: contacto visual 40%, postura 30% y
gesticulación 30%. Si alguno está ausente, normaliza los pesos restantes. Si no
hay ninguno, expresión queda `null`. Empatía y el resultado global también usan
solo los componentes o áreas disponibles, exponiendo los pesos utilizados.
Un cero observado continúa siendo un cero; una ausencia no se convierte en cero.

Los resultados globales y por turno contienen referencia/revisión, política,
zonas, calidad, cobertura y eventos. Se guardan en el resultado del pipeline y
en el informe consolidado. Las áreas no evaluables no generan una fila con cero
en `area_score`. El saneado, la ruta alternativa de reporte, las bandas y la
narrativa conservan estas ausencias. Las sesiones históricas mantienen el método
anterior.

La cola de revisión admite áreas no evaluables solamente cuando la evidencia
del mismo informe las declara ausentes. Conserva su valor `null` y no publica
continuidad corporal o balanceo como métricas del método anterior. Así, la
creación de un caso no detiene el job por faltar una puntuación de expresión.

Los endpoints internos requieren token, tienen límites de cuerpo/imágenes y
validan secuencias y tiempos. El cliente verifica coherencia del promedio,
disponibilidad, cobertura de pesos y exclusiones. No acepta una nota corporal
global sin zonas observadas. La comunicación del worker verifica TLS, no sigue
redirecciones ni hereda proxies para enviar el token, y limita la respuesta.

## Configuración

`BODY_CONTINUITY_NOISE_FLOORS` requiere JSON con los cinco pisos instrumentales:
`head.rollRelativeDeg`, `head.offsetX`, `head.offsetY`, `shoulders.rollDeg` y
`torso.rollDeg`. Los ángulos se expresan en grados y los desplazamientos en
anchos de hombro. Los valores artificiales de pruebas no se convierten en
valores predeterminados de producto.

Si falta esta configuración, la postura queda no evaluable. La política y las
tolerancias usadas quedan registradas en el resultado. Los parámetros siguen
siendo provisionales y requieren calibración VISUM antes de habilitar la función.
`.env.example` conserva `BODY_CALIBRATION_ENABLED=false`.
La huella `policyFingerprint` permite distinguir resultados calculados con
tolerancias diferentes dentro de la misma familia de política provisional.

## Verificación y límites

- Worker: 175 pruebas aprobadas; 2 pruebas de Azure omitidas por ser opt-in.
- Servicio de visión: 93 pruebas aprobadas con el modelo MediaPipe local.
- Regresión dirigida de backend/API/contratos: 87 pruebas aprobadas.
- Cobertura de los dos módulos nuevos de transporte y puntuación: 94% total
  (93% transporte, 100% puntuación), sobre 59 pruebas dirigidas.
- Revisión independiente de código y seguridad, pruebas con FFmpeg real,
  compilación Python y `git diff --check` aprobados.

Las pruebas cubren transporte y comparación real en proceso, exclusiones,
asimetría inicial, gestos breves, huecos, eventos entre preguntas, versiones,
respuesta incoherente, tiempos reales con FFmpeg, puntuación nullable y pipeline
completo con proveedores externos simulados. La suite de visión también utiliza
el modelo MediaPipe local. No se realizó una entrevista con cámara física ni una
validación comunicacional de los umbrales con VISUM.

T10 debe adaptar la presentación del informe y del historial a la cobertura y
al método personal, eliminando los valores de demostración que aún puedan usar
los consumidores de frontend. También debe revisar la aprobación manual de casos
de etiquetado con áreas no evaluables. T11 verificará la entrega completa y los
entornos objetivo. Pasar pruebas locales no verifica Azure/Vercel.
