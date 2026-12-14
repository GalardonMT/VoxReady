# T2. Matriz de aceptación

Matriz original de aceptación. Las ejecuciones y sus límites se documentan en
los cierres de T3 a T11; los casos que requieren cámara física o despliegue
siguen pendientes de esa validación.
Contrato: [CONTRATO_T2.md](CONTRATO_T2.md).

| ID | Caso | Resultado esperado | Tarea de validación |
|---|---|---|---|
| M01 | Imagen decodificable sin persona | decoded verdadero, detección/medidas ausentes; ninguna nota perfecta o cero. | T3 |
| M02 | Caderas ocultas, cabeza/hombros visibles | Tronco null; medidas disponibles continúan; resultado parcial. | T3/T7 |
| M03 | Hombros con asimetría estable | Conservar signo; misma postura que baseline no penaliza por separarse de cero. | T3/T4 |
| M04 | Escalar resolución con mismo aspecto | Ángulos y distancias relativas equivalentes dentro del error instrumental medido. | T3 |
| M05 | Relación de aspecto o espejo | Calcular en píxeles sin deformar, espejo solo visual; transformación incompatible se excluye. | T3/T7 |
| M06 | Puntos con baja confianza, varias personas o escala pequeña | Medida excluida con razón; no usar puntos inferidos como observación fiable. | T3 |
| M07 | Runtime/modelo incompatible | No reutilizar silenciosamente; explicar y recalibrar o excluir. | T3/T6 |
| M08 | Gesto fuera de rango durante 2 s | No evento bajo minEventMs=3000 del perfil draft. | T4 |
| M09 | Fuera de rango 5 s de 10 s observados | Evento 5 s, zoneScore=50 en fixture artificial. | T4 |
| M10 | Hueco de 4 s o punto inválido | Cortar evento; hueco no aporta estabilidad ni desviación. | T4 |
| M11 | Evento cruza pregunta o lote | Resultado global igual sin importar partición; turnos intersectan evento ya detectado. | T4/T9 |
| M12 | Submuestreo máximo genera gaps excesivos | Resolución insuficiente; no inventar continuidad usando índice de frame. | T9 |
| M13 | Una fase útil y otra insuficiente | No compensar calidad entre 10 s cómodo y 25 s hablando; excluir medida. | T4 |
| M14 | Ausencia corporal total | bodyScore null; excluir/normalizar en consumidores, informar parcial; análisis verbal posible. | T9/T10 |
| M15 | Postura nueva junto a fórmulas antiguas | Ningún respaldo resta pendiente/sway universales sobre indicador personalizado. | T9/T10 |
| M16 | Crear una referencia nueva | Guardar solo agregados/calidad y metadatos; versión anterior intacta. | T5 |
| M17 | Usuario/empresa ajena | No leer ni vincular, devolver 404 sin revelar existencia. | T5/T6 |
| M18 | Payload con agregados/calidad fabricados | Rechazar; solo aceptar evaluación y recibo calculados por servidor. | T5 |
| M19 | Sin consentimiento durable o aviso cambió | No recibir/procesar imágenes hasta renovar acuse; no cambiar status global de sesión. | T5/T6 |
| M20 | POST cuerpo >8 MiB incluso por chunks | 413 antes de parsear; sin cuerpo en logs ni escritura temporal. | T5/T11 |
| M21 | JPEG inválido/bomba de dimensiones/base64 o NaN | Rechazo acotado y seguro; sin inferencia costosa ni eco del payload. | T5/T11 |
| M22 | Repetir confirmación tras respuesta perdida | Misma clave devuelve referencia/vínculo original, incluso tras caducidad posterior del recibo. | T5/T6 |
| M23 | Misma clave con payload distinto | 409 IDEMPOTENCY_CONFLICT. | T5/T6 |
| M24 | Dos pestañas crean baseline | Revisión activa impide sobrescritura; elección consciente tras conflicto. | T5/T8 |
| M25 | Nueva baseline mientras una entrevista corre | Entrevista y reintentos conservan versión fijada inicialmente. | T6/T9 |
| M26 | Recibo caducado, alterado, otra sesión o actor | No confirmar; recaptura o comprobación necesaria según caso. | T5/T6 |
| M27 | Recarga antes/después de confirmar | Antes pierde captura; después recupera vínculo sin nueva baseline. | T6/T8 |
| M28 | Cambio de cámara/pestaña oculta/cancelación | No mezclar captura ni navegar por respuesta tardía; limpiar RAM y dispositivos. | T7/T8 |
| M29 | Servicio de visión caído | Reintento explícito o entrenamiento con ausencia corporal; conservar requisitos técnicos. | T8/T9 |
| M30 | Persistencia de medios | Inspeccionar navegador/API/visión/proxy/telemetría: sin imágenes/audio/video en disco, storage, DB o colas de calibración. | T11 |
| M31 | Primera práctica y reutilización | 10+25 s la primera; 10+15 s en siguiente; ninguna actualiza baseline sin elección. | T7/T8/T11 |
| M32 | Comparación histórica cambia cobertura o método | Mostrar diferencia; no presentar delta de nota como mejora directamente comparable. | T10 |
| M33 | Operación por teclado y tamaños de pantalla | Acciones accesibles, cámara legible, foco visible, error recuperable. | T7/T11 |
| M34 | Activación/rollback parcial | Sesiones nuevas solo con stack compatible; antiguas conservan ruta identificada; no downgrade silencioso. | T11/T12 |
| M35 | Solicitud de borrado de cuenta/datos | Incluir nuevas tablas; conservación del historial no bloquea borrado aplicable. | T5/T11 |
| M36 | Muestras iguales divididas en lotes distintos | Mismos tiempos/eventos/nota; orden y timestamps originales preservados. | T4/T9 |
| M37 | Tronco no observable en sentado real | Declarar límite; no exigir postura forzada ni usar ancho de hombros para inferir encorvamiento. | T3/T11 |
| M38 | Variación de encuadre en comprobación | Pedir revisión; no confundirla automáticamente con empeoramiento ni ajustar baseline sola. | T6/T8 |
| M39 | Exclusión voluntaria de zona al crear o reutilizar | Recibo y vínculo respetan exclusión; reuse no modifica la baseline anterior; no pedir razón médica. | T5/T8 |
| M40 | Cancelar PUT ya confirmado por servidor | Impedir navegación tardía; al retomar recuperar vínculo, sin prometer rollback por cancelar HTTP. | T6/T8 |
| M41 | Desviación corporal visible desplaza puntos >10% durante entrevista | No autoexcluir como cámara movida; evaluar si persiste con puntos fiables. | T4/T9 |
| M42 | Dos medidas de una zona solo se ven en tiempos alternados | La intersección insuficiente deja zona null; no anunciar cobertura plena por la unión. | T4 |
| M43 | Ráfagas de muestras con igual tiempo total | Rechazar cadencia fuera de slots ±150 ms; no sesgar percentiles ni compensar pérdidas con duplicados. | T4/T5 |

Los fixtures son ejemplos numéricos/artificiales para comprobar el contrato.
No contienen muestras de personas ni establecen un piso de ruido de producción.
