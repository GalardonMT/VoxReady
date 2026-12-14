# T2. Contrato de calibración y evaluación corporal v1

Fecha: 10 de diciembre de 2026. Rama: `feat/linea-base-corporal`.
Estado: diseño para implementar en T3–T10; ningún endpoint de este documento
existe todavía. Complementa [PLAN.md](PLAN.md) y [EXPERIENCIA_T2.md](EXPERIENCIA_T2.md).

## 1. Alcance y decisiones

- Solo sentado; referencia personal de cabeza, hombros y tronco, con adaptación
  de instrucciones y exclusión de lo que no pueda observarse.
- Primera captura: 10 s cómodo + 25 s hablando. Comprobación de reutilización:
  10 s cómodo + 15 s hablando, sin reemplazar ni actualizar automáticamente la referencia.
- Misma extracción geométrica y modelos para calibración e entrevista. Se
  elige procesamiento temporal en servidor; no agregar inferencia en navegador
  en v1. Su viabilidad de calidad/latencia se prueba en T3.
- Persistir agregados calculados y calidad, con metadatos mínimos de cuenta,
  empresa, fecha, versiones y sesión. No persistir medios de calibración, audio,
  transcripción, landmarks completos ni identificadores de cámara.
- Una referencia nueva no cambia sesiones previas. La selección queda fijada
  atómicamente al pulsar comenzar entrevista, incluida la ausencia de referencia.
- La nota nueva se denomina **continuidad respecto de tu referencia corporal**.
  No demuestra seguridad psicológica ni calidad comunicacional universal.
- Mirada y gesticulación mantienen su método actual, identificado por separado;
  esta entrega personaliza únicamente las tres zonas acordadas.

## 2. Arquitectura y límites de captura

```mermaid
flowchart LR
  A[Cámara y fotogramas en RAM del navegador] --> B[API autenticada y cuerpo limitado]
  B --> C[Extractor de visión compatible en RAM]
  C --> D[Agregados y calidad calculados en servidor]
  D --> E[Recibo temporal verificable]
  E --> F[Confirmación atómica: referencia y vínculo de sesión]
  F --> G[SQL: agregados y metadatos]
  G --> H[Worker: referencia fijada y medidas de entrevista]
```

Se reutiliza el servicio de visión, pero **no** su subida multipart actual para
estos medios. La nueva ruta interna recibe bytes/JSON acotados sin archivos
temporales. El backend es el único acceso de captura del navegador; el servicio
de visión se autentica internamente y no expone esta capacidad anónimamente.
T5 verificará el mecanismo de autenticación interna disponible antes de elegir
su implementación; la exposición pública sin autenticación impide habilitarla.

| Parámetro de protocolo `capture-seated-v1` | Propuesta técnica inicial |
|---|---|
| Cadencia objetivo | 2 FPS; aproximadamente 20 + 50 fotogramas |
| Captura máxima | 80 fotogramas; 40 s de línea temporal total |
| Imagen | JPEG, lado mayor ≤640 px, ≤307 200 píxeles, sin recorte ni deformación |
| Límite por JPEG | 65 536 bytes, comprobado después de base64 |
| Total JPEG decodificado | ≤5 MiB |
| Cuerpo HTTP JSON | ≤8 MiB, contado antes de parsear, aunque falte Content-Length |
| Comprobación | 10 s cómodo + 15 s hablando a 2 FPS; máximo 50 fotogramas |
| Ayuda de encuadre | Una imagen por consulta; máximo 1 consulta/s por actor |
| Evaluación completa | Un trabajo simultáneo por actor+empresa; sobrecarga → 429 |
| Tiempo de respuesta | Objetivo p95 caliente ≤15 s; corte a 45 s; todavía sin medir |
| Recibo calculado | Vigencia 10 min desde emisión; máximo 128 KiB |

No llenar el tiempo con fotogramas duplicados. Una pestaña oculta, cambio de
dispositivo o interrupción que impida cubrir una fase obliga a repetirla.
Mantener relación de aspecto y usar imagen sin espejo; el espejo solo se aplica
visualmente. No usar MediaRecorder para la calibración ni conectar su audio a
grabación, ASR o LLM. La fase hablada es guiada por el usuario: no se verifica
su contenido ni se declara una prueba de habla o de presencia real.

El navegador conserva los JPEG únicamente en memoria hasta obtener resultado,
cancelar o agotar el plazo; no usar localStorage, IndexedDB ni service worker.
En servidor, limitar antes de parsear, decodificar una imagen por vez y mantener
solo las medidas transitorias necesarias. No usar Blob Storage, colas, logs de
cuerpo, volcado de imágenes, caché HTTP ni archivos temporales. Verificar también
proxy/ingress y telemetría. Liberar referencias de memoria; no prometer borrado
criptográfico de RAM. Un fallo no dispara un reintento oculto con medios.

El costo principal son ~70 inferencias por captura, ancho de banda y memoria
acotada, sin costo de almacenar sus medios. No se estima dinero ni capacidad
concurrente antes de medir. Si 640 px/JPEG o la latencia no bastan, T3 documenta
el ajuste de protocolo; no reducir calidad silenciosamente.

## 3. Versiones y habilitación

Cada referencia registra `contractVersion`, `captureProtocolVersion`,
`measurementSchemaVersion`, `extractorVersion`, `modelFingerprint` y
`qualityPolicyVersion`. El vínculo de sesión fija también `scoringVersion`.
Los modelos se identifican por hashes del artefacto realmente usado. No cambiar
entre Solutions y Tasks silenciosamente como permite hoy el arranque.

V1 geométrica usa puntos de pose con una sola definición. T3 puede soportar ambos
runtimes solo si demuestra equivalencia dentro de tolerancias; de otro modo
se habilita uno y el otro informa capacidad incompatible. Un runtime distinto
no constituye por sí solo una nueva referencia personal.

`SessionSetup` agrega `bodyCalibration: {contractVersion, required, enabled,
reason}`. La versión y `required` se fijan al crear la sesión, según una
capacidad habilitada por servidor, y no se aceptan del cliente. Sesiones
anteriores quedan identificadas como `legacy`; no se les aplica retroactivamente
el método nuevo. Si la capacidad estaba habilitada y falla visión, continuar
con ausencia explícita; no volver a la fórmula corporal general.

Habilitar solo después de migración → API/visión/worker compatibles → frontend
→ pruebas integradas. Una versión no soportada se informa sin reinterpretar los
datos. Rollback deshabilita sesiones nuevas del contrato y conserva referencias,
vínculos e informes; sesiones ya creadas requieren backend/worker compatible
hasta terminar, o pausa explícita, nunca downgrade silencioso.

## 4. Geometría observable v1

Convertir coordenadas normalizadas a píxeles `p=(x·W,y·H)` antes de calcular
ángulos. Imagen: X hacia la derecha, Y hacia abajo. Puntos de pose MediaPipe:
nariz 0, orejas 7/8, hombros 11/12 y caderas 23/24. Anatómicos izquierdo/derecho
según el modelo, no según el espejo del usuario. Mantener ese orden; nunca
intercambiar puntos por posición X durante un giro.

Sean `L=p11`, `R=p12`, `S=(L+R)/2`, `s=norm(L−R)`,
`u=(L−R)/s` y `v=(-u.y,u.x)`. Esta orientación corresponde al encuadre frontal
de captura; giro extremo que invierta su interpretación → no comparable.
`wrap` lleva diferencias angulares a `[-180,180)`.

| Zona / medida | Fórmula | Requisitos e interpretación |
|---|---|---|
| `shoulders.rollDeg` | `atan2(L.y−R.y,L.x−R.x)·180/pi` | Ambos hombros visibles; inclinación frontal con signo, no valor absoluto. |
| `head.rollRelativeDeg` | `wrap(atan2(p7.y−p8.y,p7.x−p8.x)·180/pi − shoulders.rollDeg)` | Ambas orejas y hombros fiables; inclinación lateral relativa a hombros, estimada en 2D. |
| `head.offsetX` | `dot(p0−S,u)/s` | Nariz y hombros; desplazamiento relativo en anchuras de hombros. |
| `head.offsetY` | `dot(p0−S,v)/s` | Nariz y hombros; distancia relativa, no grados de flexión de cuello. |
| `torso.rollDeg` | `atan2(S.x−H.x,H.y−S.y)·180/pi`, `H=(p23+p24)/2` | Ambos hombros y caderas fiables; inclinación frontal del eje del tronco. |

Ángulos cerca del salto ±180 se desenvuelven alrededor de la mediana circular
antes de obtener percentiles/MAD; comparar con diferencias angulares cortas.
Si el rango cruza orientaciones incompatibles, excluirlo; no obtener una mediana
lineal entre +179° y −179° igual a 0°.

No usar centro de hombros como sustituto del eje del tronco. No pedir mostrar
caderas a costa de comodidad: se puede entrenar con tronco no evaluable. El
ancho de hombros es contexto de escala/encuadre, no prueba de encorvamiento.
No se prometen yaw/pitch físicos, flexión hacia delante ni profundidad con estas
medidas. La documentación de Face Landmarker admite matrices de transformación,
pero añadirlas exigiría otra definición y validación; no forman parte de v1.

## 5. Calidad, cobertura y referencia

Cada medida temporal tiene `value` finito o `null`, `status=observed|unavailable`,
`reason`, `timestampMs` y calidad de sus puntos requeridos. Separar `decoded`,
`faceDetected`, `poseDetected` y disponibilidad de medida. Una imagen válida
sin persona no es una medición corporal. No fabricar confianza=1 cuando un
runtime no proporciona ese indicador.

Política de calidad inicial `quality-draft-v1`, provisional para T3:

- Puntos requeridos dentro de imagen y visibilidad ≥0,60; presencia ≥0,60
  cuando el runtime la exponga, con ese hecho registrado en su versión.
- Escala de hombros `s/W≥0,15`; evitar división por una escala pequeña. T3
  confirmará si este mínimo basta y si es compatible con capturas sentadas.
- En T3 se añadió un mínimo instrumental provisional de `0,10·s` para el eje
  de orejas y el eje hombros a caderas. Un eje casi indistinguible no produce
  un ángulo evaluable aunque sus puntos tengan alta presencia y visibilidad.
- Descartar imágenes sin persona o con varias personas detectadas. Configurar
  el extractor para poder detectar al menos una segunda pose; no afirmar que
  `num_poses=1` prueba que solo hay una persona.
- Por medida, cobertura útil ≥80% en **cada** fase: ≥8 s cómodos y ≥20 s
  hablando. Las fases no se compensan. Si falla, esa medida no entra a baseline.
- `valid`: las cinco medidas definidas son elegibles; `partial`: al menos una
  pero falta alguna; `unavailable`: ninguna. Detallar además exclusiones por
  medida y zona; tener una medida de cabeza no equivale a observarla completa.
- Razones enumeradas: `invalid_image`, `not_detected`, `out_of_frame`, `low_confidence`,
  `insufficient_scale`, `multiple_people`, `insufficient_coverage`,
  `incompatible_extractor`, `insufficient_temporal_resolution`,
  `framing_not_comparable`, `user_excluded`.

Tiempo útil se calcula por intervalos entre muestras consecutivas válidas de
la misma fase y medida, con separación ≤1 500 ms. No extrapolar bordes ni unir
dos muestras a través de una inválida. Contar muestras es diagnóstico, no una
sustitución de tiempo. Guardar cobertura y motivos, no series completas.

Por medida guardar `comfortable: {median,mad,observedMs,coverage,sampleCount}` y
`speaking: {median,p05,p95,observedMs,coverage,sampleCount}`, más `unit` y estado.
Percentiles por interpolación lineal: índice `(n−1)·p`, entre vecinos, sobre
muestras válidas. La captura mantiene slots a 500 ms, tolerancia provisional
±150 ms respecto del tiempo objetivo del slot. Máximo una muestra por slot;
no compensar pérdidas con ráfagas. Slots faltantes o inválidos rompen continuidad
para cobertura. Fuera de tolerancia se repite la fase, sin construir su rango.
T3/T4 prueban esta tolerancia y la versionan si cambia; no dejarla implícita.

Rango de comparación:

```text
epsilon = max(3 × 1.4826 × MAD_comfortable, instrumentNoiseFloor)
lower = min(median_comfortable − epsilon, speaking_p05 − epsilon)
upper = max(median_comfortable + epsilon, speaking_p95 + epsilon)
```

`instrumentNoiseFloor` sale de T3, por medida, versión y unidad; no representa
una postura mundial. Hasta medirlo, el perfil no se habilita para puntuación
real. En fixtures se usa un piso explícito artificial, identificado como tal.
Una captura excesivamente variable o incoherente se solicita de nuevo; T4
documenta los límites instrumentales, sin clasificarlos como defecto del vocero.

La política provisional de referencia de T4 marca una medida como
`unstable_reference_capture` si su amplitud P90−P10 en la fase cómoda supera
30° para ángulos o 0,35 anchuras de hombros para desplazamientos. Evalúa
variación, independientemente de la mediana personal. El rango al hablar se
conserva en los percentiles de la segunda fase. Estos límites requieren
pruebas con distintas capacidades y encuadres antes de habilitar la función.

## 6. Comprobación antes de otra sesión

Capturar 10 s cómodos con ≥8 s útiles por medida y 15 s hablando con ≥12 s útiles.
Ambas fases deben cumplir su cobertura; los gestos naturales no se puntúan aquí.
Comparar el encuadre solo durante la fase cómoda. Exigir versiones compatibles y
preguntar si sigue sentado con la misma cámara/disposición. No guardar su
respuesta como antecedente personal ni almacenar deviceId/etiquetas.

Comparar solo contexto geométrico agregado: relación de aspecto, escala de
hombros y posición de hombros/nariz en imagen. Propuesta técnica: variación de
escala ≤20%, posición ≤10% del ancho/alto de imagen y aspecto idéntico tras
normalización. Son disparadores de revisión de encuadre, no criterios de nota.
No exigir coincidencia de ángulos personales para permitir reutilización.

La geometría sola no distingue siempre cámara movida de postura cambiada.
Ante discrepancia, decir “El encuadre cambió o no podemos compararlo con
fiabilidad”; ofrecer reajustar, recalibrar o continuar con esas medidas
excluidas. Nunca reemplazar automáticamente la referencia ni atribuir el cambio
con certeza a cámara o persona. Estos umbrales geométricos se aplican solo
antes de la entrevista. Durante ella, el desplazamiento de puntos corporales
por sí solo no suspende comparabilidad: podría ser la desviación sostenida
que queremos medir. Suspender por evidencia técnica (track cambiado,
resolución/aspecto alterado, puntos perdidos o fuera de imagen) y por medida,
sin convertir esa suspensión en penalización. Si una cámara se mueve sin dejar
evidencia independiente, v1 puede no distinguirlo; declararlo como limitación.

## 7. Política temporal y puntuación

Perfil inicial `continuity-draft-v1`, pendiente de pruebas y calibración VISUM:

- Timestamps reales desde inicio del video de entrevista; conservarlos al
  muestrear por lotes y por turnos. No inferir tiempo como `índice/FPS` después
  de submuestrear. Muestreo máximo actual de 600 frames no garantiza continuidad.
- `maxGapMs=1500`; evento sostenido `minEventMs=3000`.
- Intervalo fuera de rango solo si ambos extremos válidos están fuera por el
  mismo lado. Un retorno al rango, cambio de lado, muestra inválida o hueco
  mayor corta el evento; nunca imputar estabilidad en ese hueco.
- Solo se cuenta la duración de una secuencia fuera cuyo total alcance 3 s,
  incluyendo sus intervalos observados iniciales una vez confirmada. No se
  conectan gestos de 2 s separados por retornos a la referencia.
- En ventana global o turno, una medida requiere ≥70% de cobertura comparable
  y ≥5 s observados. Si no cumple: `score=null`, no cero/cien.
- La ventana no incluye los 35 s de calibración ni tiempos previos al ejercicio.

Por zona y ventana, fijar las medidas elegibles según baseline y cobertura
actual. Exigir también ≥70% y ≥5 s de **intersección** de tiempo comparable de
ese conjunto; si no cumple, zona null, sin ir quitando medidas a conveniencia.
El denominador es esa intersección. La unión de eventos de las medidas,
recortada a la misma intersección, es el numerador; cada instante cuenta una
sola vez. Publicar lista y cobertura por medida; zona parcial si falta alguna
medida de su definición. Dos señales observadas en tiempos alternados no
equivalen a una zona totalmente observada.

Eventos se detectan sobre cada serie global; al informar un turno se intersectan
con su ventana y el soporte comparable de la zona, sin borrar un evento por
cruzar el límite entre preguntas. La duración de un hueco nunca se contabiliza.

```text
zoneScore = 100 × (1 − sustainedOutsideObservedMs / comparableObservedMs)
bodyScore = promedio de zoneScore disponibles, con pesos iniciales iguales
```

Publicar `evaluatedZones`, `excludedZones`, `weightCoverage` (por ejemplo 2/3)
y `temporalCoverage`; un resultado parcial no es equivalente a cobertura total.
No volver a restar `body_sway_std`, pendiente absoluta de hombros ni bandas
antiguas de postura sobre ese resultado.

Áreas consumidoras: sustituir solo el componente corporal (peso actual 0,30
dentro de expresión). Componentes ausentes se excluyen y normalizan los pesos
disponibles; si ninguno existe, área `null`. El resultado se marca parcial y
expone pesos usados. Empatía usa reconocimiento verbal y expresión disponibles
con la misma regla de normalización, sin convertir ausencia de visión en baja
empatía. El global normaliza sobre áreas disponibles. Se mantiene el criterio
verbal/estratégico existente; no se inventa una nueva evaluación de esos campos.
Una diferencia de cobertura o versión impide presentar una variación histórica
de nota como mejora/empeoramiento directamente comparable.

## 8. API propuesta

Rutas canónicas bajo `/v1`; alias existentes se agregan solo cuando haga falta
compatibilidad del despliegue. Autenticación y autorización de sesión existente
por usuario+empresa; no confiar en esos IDs enviados en cuerpo. Respuestas
`Cache-Control: no-store`. Errores RFC 7807, sin muestras ni recibos en mensajes.

| Método y ruta | Contrato |
|---|---|
| `GET /me/body-baselines/current` | `{reference:null,activeRevision:0}` o referencia propia con agregados y revisión activa. |
| `GET /me/body-baselines?cursor=…&pageSize=10` | Historial propio paginado, máximo 50 por página. Desde T5 se ordena por revisión descendente y el cursor es la última revisión de la página. |
| `GET /sessions/{id}/body-reference` | `pending`, o vínculo inmutable con modo, versiones, cobertura y referencia. |
| `POST /sessions/{id}/body-calibration/evaluations` | `purpose=calibration|recheck|framing_probe`, `captureId`, protocolo, `referenceId` si recheck, `excludedZones` y muestras `{phase,sequenceNo,timestampMs,jpegBase64}`. Devuelve estado, agregados, exclusiones y recibo verificable, salvo probe que no emite recibo. |
| `PUT /sessions/{id}/body-reference` | `action=create_and_bind|reuse|unavailable`, recibo cuando aplica, `expectedActiveRevision` y razón enumerada si unavailable. Fija vínculo una sola vez. |

`excludedZones` es una lista sin duplicados del enum `head|shoulders|torso`,
vacía por defecto; forma parte del cálculo y del recibo. En recheck las
exclusiones adicionales se fijan en el vínculo de esta sesión, sin modificar
la baseline reutilizada. No se aceptan exclusiones nuevas en PUT que no hayan
sido incluidas en la evaluación. Si se excluyen todas, usar unavailable.

`purpose=calibration` exige fases `comfortable` y `speaking`, sin referenceId;
`recheck` usa `capture-seated-recheck-v3`, fases `comfortable` y `speaking`,
y referencia propia compatible. Emite política `seated-recheck-draft-v3`.
Se mantiene compatibilidad con la comprobación anterior `capture-seated-v1`
de 5 s y fase `recheck`, y con `capture-seated-recheck-v2` de 5 + 10 s,
sin reinterpretar sus agregados. `framing_probe`
exige una muestra de fase `probe`, sin recibo ni persistencia. sequenceNo crece
desde un entero ≥0 y timestampMs no se repite, relativo al inicio de captura. En calibración
comfortable pertenece a [0,10000) y speaking a [10000,35000); en recheck v3
a [0,10000) y [10000,25000), respectivamente. sequenceNo identifica el slot
a 500 ms: 0–19 cómodos, 20–69 hablando en calibración; 0–19 cómodos y 20–49
hablando en recheck v3; se permiten slots faltantes, nunca reutilizados. El desfase
respecto del objetivo no excede ±150 ms ni cruza la fase. No admitir fases
arbitrarias, ráfagas o tiempos que mezclen dos intentos.

`Idempotency-Key` UUID en confirmación. `captureId` identifica un intento; no
hay promesa de reproducir un recibo perdido en evaluación sin reenviar medios.
En reintento explícito se puede recalcular, sin persistir imágenes para ahorrar
trabajo. El recibo liga actor, empresa, sesión, consentimiento, propósito,
captureId, fecha de emisión/caducidad, referencia exacta y versiones, más
agregados/calidad firmados por servidor. No contiene imágenes ni landmarks.
No confundir autenticidad del recibo con prueba de que el cliente realmente
capturó la cámara en esos instantes; el protocolo no es un sistema antifraude.

La firma usa propósito y clave propios, identificador de clave y política de
rotación; verificar algoritmo permitido, caducidad y destinatario en servidor.
El cliente lo mantiene solo en RAM. Una firma no cifra las medidas: tratarlas
como datos de la cuenta. T5 implementa/revisa esto antes de aceptar recibos.

Confirmación atómica:

1. Revalidar acceso, consentimiento vigente, capacidad y estado de sesión.
2. Misma clave+petición → respuesta original; misma clave+petición distinta →
   409. Comprobar esta recuperación antes de rechazar un recibo ahora caducado.
3. Bloquear sesión y puntero activo con orden de bloqueo consistente. Vínculo
   existente equivalente devuelve original; distinto → 409.
4. `create_and_bind`: comprobar recibo y revisión activa, insertar una versión
   por captureId, actualizar puntero y asociar sesión en una transacción.
5. `reuse`: recibo recheck reciente para referencia exacta y revisión elegida;
   no actualizar ni crear baseline.
6. `unavailable`: referencia `null`, razones `user_skipped|insufficient_quality|
   vision_unavailable|incompatible_extractor`; no requiere recibo si no funciona
   visión. Se registra ausencia, no una baseline vacía.

Una baseline parcial puede crearse si al menos una zona es elegible. No guardar
como referencia una captura totalmente unavailable. Ante conflicto de referencia
activa en otra pestaña: recargar y elegir, sin sobrescribir silenciosamente.
Tras vincular, cambiar referencia exige otra práctica; no cambiar este vínculo
por cancelar/reanudar. Si se retoma con encuadre diferente, suspender medidas y
ofrecer nueva práctica para recalibrar, manteniendo la versión ya fijada.

## 9. Consentimiento, datos e integraciones

Extender el consentimiento actual con un acuse durable mínimo: sesión, actor,
empresa, versión de política y aviso de calibración, confirmaciones y fecha UTC.
La pantalla informa antes de la captura sobre uso de fotogramas temporales y
conservación de medidas; el backend valida aceptación vigente antes de recibir
medios de calibración. Cambio de aviso exige nuevo acuse. Esto no modifica
`dbo.session.status`: hoy finish exige `created`. No deducir autorización de la
variable visual `consented`. No es una conclusión sobre suficiencia legal.

Extensión del request de `/sessions/{id}/consent`: conservar `acceptRecording`,
`acknowledgeDeletion`, `policyVersion`; agregar
`acceptBodyCalibrationProcessing=true` y `bodyCalibrationNoticeVersion` igual
al aviso vigente entregado por SessionSetup. Para sesiones del contrato nuevo
ambos son obligatorios. Un cliente antiguo no obtiene aceptación implícita.
Respuesta conserva campos existentes y agrega `bodyCalibrationConsentId` y
`bodyCalibrationNoticeVersion`. Persistir el acuse y revalidarlo al evaluar y
confirmar. Aviso más nuevo exige aceptación nueva, sin alterar el vínculo
corporal de una sesión ya iniciada; si falta aceptación no se captura más.

Tablas nuevas propuestas, nombres definitivos en T5:

- `body_baseline`: ID, usuario+empresa, ordinal, captureId único, fecha UTC,
  postura seated, versiones, agregados por fase y medida, calidad/exclusiones.
- La revisión mayor del usuario y empresa es la activa. T5 la obtiene del índice
  único de revisiones, sin duplicar el puntero en `body_baseline_active`.
- `session_body_reference`: sesión única, referencia nullable, modo,
  consentimiento, resultado agregado de recheck, versiones de medición/scoring,
  fecha y claves/digest de confirmación para idempotencia.
- `session_body_consent`: acuse mínimo anterior, asociado a sesión y actor.
- `body_capture_lease`: turno temporal por usuario y empresa para limitar
  evaluaciones simultáneas, con UUID y vencimiento.

No borrar automáticamente a 30 días: ese plazo actual corresponde a grabaciones
de entrevista. Las referencias se conservan para futuras prácticas y la
reproducibilidad del historial mientras exista la cuenta, sujetas al borrado
aplicable de cuenta/datos. Incluir estas tablas en el flujo de borrado; una
solicitud de borrado prevalece sobre conservación histórica. Su política se
comunica antes de habilitar el guardado. No inventar un TTL legal.

Para sesiones del contrato nuevo, exigir vínculo —personal o unavailable— antes
del primer turno (`interview_live/router.py`), emitir URL de carga y finalizar.
No cambiar las reglas de sesiones legacy. El worker carga referencia por sesión
y job en `worker/services/db_service.py`; las llamadas HTTP y cola usan ese
contexto. Nunca busca “la activa actual”. La falta de una zona corporal no
interrumpe el análisis verbal; un fallo global se informa separadamente.

Persistir en el informe las versiones, resultados y razones para evitar que un
reintento con código actualizado cambie un resultado ya confirmado. El extractor
incompatible no se sustituye por una fórmula general. Los lectores de informes
no rellenan null con 0, 85, 91 o 100.

## 10. Respuestas y fallos

| HTTP | Código / acción |
|---|---|
| 200 | Evaluación calculada incluso si partial/unavailable; confirmación recuperada o nueva. |
| 401/403 | Acceso no autorizado; detener captura y limpiar RAM. |
| 404 | Sesión/referencia inexistente o ajena, sin revelar existencia. |
| 409 | `CONSENT_REQUIRED`, `ACTIVE_REFERENCE_CHANGED`, `BODY_REFERENCE_LOCKED`, `IDEMPOTENCY_CONFLICT` o `EVALUATION_EXPIRED`; recuperación explícita según código. |
| 413/415/422 | Cuerpo/tamaño excesivo, tipo no permitido o estructura/números/versiones inválidos; no eco de cuerpos en errores. |
| 429 | Saturación; Retry-After, sin trabajos duplicados ni cola con medios. |
| 503/504 | Visión indisponible/tiempo agotado; repetir explícitamente o continuar sin evaluación corporal. |

Validar base64 estrictamente, JPEG real/dimensiones antes de inferencia, números
finitos, fases/índices/tiempos ordenados, duración/cadencia y versiones. La línea
temporal de captura viene del cliente y se valida como protocolo, no se certifica
físicamente. Si se rechaza o se corta la petición, descartar sus medios.
No depender solo del límite de proxy ni de Content-Length; probar lectura por
chunks sin encabezado. Un nonce de captura/lease de metadatos puede limitar
concurrencia entre réplicas, pero nunca requiere afinidad de RAM ni guardar
medios. T5 prueba el límite efectivo y recuperación del lease tras timeout.

## 11. Verificación de T2 y evidencia pendiente

La matriz de [MATRIZ_T2.md](MATRIZ_T2.md) es la condición de aceptación de las
tareas siguientes. Los ejemplos en `fixtures_t2/` son contratos ilustrativos,
no respuestas emitidas por una API real.

Context7 confirmó en documentación actual los campos de pose y la posibilidad
de matrices faciales; también que UploadFile puede pasar a disco. Para esta
versión de FastAPI 0.115.0 y MediaPipe ≥0.10.11 no había documentación exacta
indexada. Por tanto, no asumir límites automáticos de versiones nuevas: usar
lector acotado y verificar el runtime instalado en T3/T5.

Fuentes: [Pose Landmarker](https://developers.google.com/edge/mediapipe/solutions/vision/pose_landmarker),
[Face Landmarker](https://developers.google.com/edge/mediapipe/solutions/vision/face_landmarker),
[Request](https://fastapi.tiangolo.com/reference/request/),
[UploadFile](https://fastapi.tiangolo.com/tutorial/request-files/).

Pendiente experimental: visibilidad sentado, piso de ruido, paridad de runtimes,
presupuesto RAM/latencia, cadencia temporal y cero persistencia de medios en
toda la ruta. Pendiente VISUM: interpretación y sensibilidad de eventos/pesos.
Los parámetros draft no son estándares mundiales ni validación ya realizada.
