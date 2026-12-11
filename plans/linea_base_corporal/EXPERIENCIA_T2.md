# T2. Experiencia de calibración sentada

Propuesta de interacción para T7/T8. No es una pantalla ya implementada.
Contrato técnico: [CONTRATO_T2.md](CONTRATO_T2.md).

## Ajuste solicitado durante la prueba local

El vocero pidió una vista con menos texto y sin paneles de referencias de sesión,
historial, versiones ni respuestas técnicas. La captura termina con la acción
**Comenzar escenario**, que confirma internamente la referencia y avanza tras
recibir la respuesta del servidor. Las indicaciones se presentan por fase y las
adaptaciones quedan en una opción secundaria. Este ajuste guía la pantalla de
producto de T7/T8 y prevalece sobre los rótulos de confirmación detallados abajo.

La comprobación de reutilización pasa a **10 s en postura cómoda + 15 s hablando**,
con un contador por etapa, indicación y texto de prueba centrados. Las exclusiones quedan visibles bajo
«Si prefieres excluir una zona». Los botones secundarios conservan el formato
del principal con menor contraste. El registro inicial sigue siendo de 10 + 25 s.

## Recorrido

```mermaid
stateDiagram-v2
  [*] --> Consentimiento
  Consentimiento --> ConsultarReferencia: consentimiento confirmado
  ConsultarReferencia --> Preparacion: primera vez o recalibrar
  ConsultarReferencia --> Comprobacion: usar referencia existente
  Preparacion --> PosturaComoda: iniciar captura
  PosturaComoda --> HablaNatural: 10 segundos completos
  HablaNatural --> Procesando: 25 segundos completos
  Comprobacion --> HablaComprobacion: 10 segundos cómodos
  HablaComprobacion --> Procesando: 15 segundos hablando
  Procesando --> Confirmacion: medidas disponibles
  Procesando --> Ajustar: encuadre o calidad insuficiente
  Ajustar --> Preparacion: recalibrar
  Ajustar --> Comprobacion: volver a comprobar
  Ajustar --> Confirmacion: continuar con exclusiones
  Confirmacion --> Vinculando: comenzar entrevista
  Vinculando --> Entrevista: selección confirmada por servidor
  Vinculando --> Confirmacion: error recuperable
```

Cancelar en cualquier paso vuelve al catálogo, detiene dispositivos y descarta
capturas/recibos en RAM; nunca inicia entrevista por respuesta tardía. Recargar
antes de confirmar requiere repetir la captura. Después de vincular se recupera
la selección de esa sesión; no se crea otra versión por una recarga.

## Boceto de pantalla amplia

```text
Tu referencia corporal                         Paso 1 de 3
Una postura cómoda para comparar tus propias prácticas.

┌───────────────────────────────────┐ ┌──────────────────────────┐
│                                   │ │ Encuentra tu postura     │
│                                   │ │                          │
│          CÁMARA EN GRANDE          │ │ 1. Siéntate con comodidad│
│       vista previa en espejo      │ │ 2. Mira hacia la cámara  │
│                                   │ │ 3. Relaja tus hombros    │
│     guía suave de encuadre         │ │                          │
│   sin molde de un cuerpo ideal    │ │ Puedes adaptar estas     │
│                                   │ │ indicaciones a ti.       │
└───────────────────────────────────┘ └──────────────────────────┘
Cabeza: visible · Hombros: visibles · Tronco: no visible
No evaluaremos las zonas que no podamos observar con fiabilidad.

[Continuar]   [Cancelar]                 Ver imagen de ayuda
```

En escritorio: cámara ~70% del ancho útil, ayuda ~30%, sin encoger el video
para acomodar textos largos. En notebook/móvil: cámara arriba, indicaciones
debajo y una instrucción principal a la vez. Conservar relación de aspecto,
permitir scroll y no tapar cara/torso con botones. La guía de encuadre es una
zona orientativa, no una silueta que obligue a imitar proporciones ajenas.

## Pantallas, texto y acciones

| Momento | Texto principal y comportamiento | Acciones |
|---|---|---|
| Consentimiento previo | “Para crear tu referencia corporal procesaremos temporalmente imágenes de tu cámara. Guardaremos las medidas calculadas y su calidad para tus próximas prácticas; no guardaremos imágenes, video ni audio de esta calibración.” Mostrar también conservación y borrado. | Confirmar el aviso junto al consentimiento vigente antes de enviar imágenes. |
| Primera vez | “Prepararemos tu referencia corporal sentado. Buscamos una postura cómoda que puedas mantener dentro de tus capacidades.” Explicar 10 s cómodo +25 s hablando, además del procesamiento. | Preparar mi postura; cancelar. |
| Referencia existente | “Mantén la misma cámara y posición: 10 segundos cómodo y 15 hablando.” | Comprobar postura; volver a registrar mi postura; continuar sin evaluación corporal. |
| Preparación | “Siéntate en una posición estable y cómoda. Coloca la cámara aproximadamente a la altura de tus ojos y deja visibles tu rostro y hombros, y tanto torso como resulte cómodo.” | Continuar; adaptar indicación; ver ayuda. |
| Cabeza | “Mira hacia la cámara y deja tu cabeza en una posición natural, sin forzar el mentón.” | Siguiente indicación; esta indicación no se adapta a mí. |
| Hombros y torso | “Relaja los hombros. Mantén el torso cómodo y sin tensión. Puedes moverte y gesticular naturalmente.” | Registrar referencia; repetir preparación. |
| Antes de capturar | “¿Estás cómodo? No necesitas copiar la postura de otra persona.” Cuenta 3, 2, 1, aún sin guardar el tramo basal. | Comenzar captura; ajustar. |
| Postura cómoda | “Mantén tu postura cómoda. Respira con naturalidad.” Reloj 10→0, ayuda mínima. | Detener y repetir; cancelar. |
| Habla natural | “¿Cuál es una idea importante que te gustaría comunicar hoy? Habla con naturalidad y permite que tus gestos acompañen lo que dices.” Reloj 25→0. No grabar ni transcribir audio. | Detener y repetir; cancelar. |
| Procesando | “Estamos calculando tu referencia corporal.” Mostrar espera real; no simular validación concluida por terminar la cuenta. | Cancelar; ante timeout, reintentar explícitamente o continuar sin evaluación. |
| Resultado completo | “Tu referencia corporal está lista. Durante la entrevista compararemos cambios sostenidos con esta referencia. Puedes moverte y gesticular naturalmente.” Aún no afirmar que está guardada. | Usar esta referencia y comenzar entrevista; repetir. |
| Resultado parcial | “Podemos evaluar cabeza y hombros. El tronco no se ve con suficiente claridad y quedará sin evaluar.” Enumerar las zonas reales, sin porcentajes de desempeño. | Comenzar con estas mediciones; ajustar encuadre; repetir. |
| Sin mediciones | “No pudimos obtener medidas corporales fiables. Puedes ajustar el encuadre o continuar entrenando sin evaluación corporal.” | Ajustar y reintentar; continuar sin evaluación corporal. |
| Confirmando | “Guardando tu selección…” Un único envío idempotente; no abrir entrevista antes del acuse. | Botón deshabilitado mientras se confirma; cancelar evita navegación tardía. |

“Adaptar indicación” omite la instrucción sin pedir explicación ni una postura
alternativa universal. Ofrecer por zona “Prefiero no evaluar esta zona”; enviar
esa exclusión al cálculo y registrar solo su código, nunca razón médica o texto
libre. No excluir automáticamente por haber omitido una indicación: una postura
cómoda adaptada todavía puede medirse.

Las fotografías de Jorge son ayuda voluntaria de postura/encuadre. Usar la vista
frontal como ejemplo, con el texto “Referencia ilustrativa: adapta la postura a
tu comodidad”. No pedir reproducir su cuerpo ni tomar fotos lateral/de perfil.
Su inclusión como recursos del producto se verifica en T7; T2 no copia medios
personales de los usuarios ni publica las imágenes del documento.

## Comprobación y fallos

- Antes de reutilizar: preguntar “¿Sigues sentado con la misma cámara y una
  disposición similar?”; si responde que cambió, recomendar recalibrar. Sin
  almacenar IDs de dispositivos. Comprobación 10 s cómodo + 15 s hablando, sin pedir inmovilidad absoluta.
- Si no coincide el encuadre: “El encuadre cambió o no podemos compararlo con
  fiabilidad. Puedes reajustarlo o registrar una nueva referencia.” No afirmar
  que su postura empeoró ni exigir copiar ángulos basales en esta comprobación.
- Cámara desconectada o permiso revocado: detener captura, limpiar muestras y
  ofrecer conectar/reintentar. El resto de requisitos técnicos de entrevista se
  mantiene; omitir evaluación corporal no evita comprobar cámara/micrófono.
- Imagen congelada, varias personas o mala calidad: ayuda técnica y repetición,
  sin convertir el motivo en una mala nota. Validaciones técnicas instrumentales
  se ajustan en T3; no afirmar que prueban presencia real o descartan una foto.
- Cambio de cámara durante captura: abortar el intento entero y volver a
  preparación. No mezclar dos encuadres en una misma baseline.
- Falta de red antes de enviar: conservar muestras solo mientras la pantalla
  siga activa y dentro del plazo; permitir reintento explícito. Al salir se pierden.
- Confirmación con respuesta perdida: consultar vínculo y repetir la misma clave;
  no capturar de nuevo ni crear otra referencia si ya se confirmó.
- Cancelar mientras se confirma detiene la navegación y limpia la captura, pero
  no revierte una transacción que ya confirmó el servidor. Al retomar, consultar
  el vínculo; no prometer que abortar la petición deshace una referencia guardada.
- Conflicto entre pestañas: “Tu referencia cambió en otra ventana. Revisa cuál
  quieres utilizar”; recargar estado antes de confirmar. Nunca elegir por el
  usuario ni sobrescribir una selección ya fijada.

## Durante entrevista e informe

No mostrar consejos de postura ni semáforos de desempeño durante las respuestas.
Avisos permitidos: cámara desconectada, puntos fuera de imagen o cambio técnico
que impide medir. Suspender comparación solo de las medidas afectadas. El
movimiento corporal visible no dispara por sí solo una exclusión de encuadre,
porque es parte de lo que se analiza. No afirmar que
se detectará todo movimiento de cámara; si la causa es incierta, describir
únicamente que la medición dejó de ser comparable.

El informe muestra: referencia utilizada y fecha; zonas evaluadas/excluidas;
calidad y cobertura separadas de la nota; cambios sostenidos y su ubicación por
turno; explicación de que los gestos naturales están permitidos. Ejemplo:
“Durante algunos tramos mantuviste una inclinación de hombros fuera de tu rango
inicial”. No decir “eres inseguro” ni “tienes mala postura”. Si faltan datos:
“Tronco no evaluado: no hubo visibilidad suficiente”, sin 0% ni 100%.

## Accesibilidad y revisión visual pendiente

Todas las acciones se operan por teclado con foco visible. Texto y estado además
de color; pasos con encabezados; errores asociados a su acción; temporizador
visible sin anunciar cada segundo al lector de pantalla. Permitir detener y
repetir, sin avanza automático que envíe o confirme datos. Reducir movimiento
decorativo. Comprobar escritorio, notebook y móvil en T7/T11 con navegador real.

Este boceto y el diagrama son diseño documental. No se han probado permisos,
cámara, interacción ni render de una pantalla implementada en T2.
