# Cierre T2: contrato y experiencia

Fecha: 10 de diciembre de 2026. Rama: `feat/linea-base-corporal`.
Autorización: el usuario aprobó el desglose y pidió avanzar con T2.
Resultado: diseño documentado; no implementación de API, pantalla o algoritmo.

## Entregables

- [Contrato técnico](CONTRATO_T2.md): medidas y unidades, calidad, agregados,
  captura sin persistir medios, versiones, endpoints, consentimiento, referencia
  inmutable por entrevista y política provisional de puntuación.
- [Experiencia](EXPERIENCIA_T2.md): diagrama de estados, boceto de cámara grande,
  textos y acciones, reutilización, exclusiones y recuperación de fallos.
- [Matriz de aceptación](MATRIZ_T2.md): 43 casos asignados a las tareas siguientes.
- Ejemplos sintéticos JSON: [evaluación parcial](fixtures_t2/evaluacion_parcial.json),
  [vínculo sin medición](fixtures_t2/vinculo_sin_medicion.json) y
  [cinco casos numéricos](fixtures_t2/casos_numericos.json).
- [Plan actualizado](PLAN.md), con T2 cerrada como diseño y T3 siguiente.

## Decisiones concretas

1. Extracción temporal en el servidor de visión para usar las mismas medidas
   que en entrevista. JSON acotado y lectura sin archivos temporales; no usar
   la subida multipart actual para medios de calibración.
2. 10 s cómodo +25 s hablando; 5 s de comprobación en usos posteriores.
3. V1 mide inclinación lateral y posición relativa de cabeza, inclinación de
   hombros y eje frontal de tronco si se ven ambas caderas. No promete flexión
   hacia delante ni orientación 3D completa. Tronco no observable → no evaluable.
4. Calidad distinta de nota; referencias agregadas por fase, versiones, recibo
   verificable y confirmación atómica. No guardar medios, transcripciones,
   landmarks completos ni identificadores del dispositivo.
5. Cambios sostenidos con tiempo real, huecos explícitos y pesos parciales
   normalizados. Perfil inicial draft: no representa un estándar validado VISUM.
6. Guardar acuse corporal mínimo sin cambiar el estado global `created` de
   sesión que exige actualmente finish. La referencia no cambia una vez fijada.

## Revisión de arquitectura

Se delegaron revisiones de medición y API de acuerdo con ECC `orch-add-feature`.
Se corrigieron los hallazgos concretos antes de cerrar:

- Durante entrevista, el desplazamiento corporal no se autoexcluye como cambio
  de cámara usando la misma señal que se pretende evaluar. Suspensión solo con
  evidencia técnica; la ambigüedad monocular queda declarada.
- La cobertura de una zona usa intersección de sus medidas elegibles; alternar
  medidas visibles no produce una cobertura plena aparente.
- Cadencia de captura definida por slots a 500 ms y tolerancia draft ±150 ms.
- Exclusiones voluntarias figuran en solicitud, recibo y vínculo; reutilizar no
  modifica la baseline original.
- Aviso/aceptación corporal, fases y referenceId tienen contrato explícito.
- Cancelar HTTP no se presenta como rollback de una confirmación ya persistida.

## Verificación documental

Los JSON se parsean; las referencias Markdown locales y rutas de integración se
comprueban; los cinco ejemplos numéricos se recalculan independientemente del
motor que se implementará. Los ejemplos verifican asimetría inicial estable,
gesto de 2 s, cambio de 5 s, hueco de 4 s y ausencia total. Comprobación de
espacios de Git aplicada también a los archivos nuevos, aún sin seguimiento.

Resultado de la comprobación: 6 documentos Markdown, 19 enlaces locales
resueltos, 3 JSON válidos, 5 ejemplos numéricos correctos, 43 casos únicos de
aceptación y 10 rutas de integración existentes. Sin errores de espacios de Git.

Esto es consistencia del contrato, no pruebas del extractor, API, cámara real,
seguridad desplegada o cálculo de puntuación implementado. No se repitió la
suite funcional de T1 para este cambio documental.

## Context7 y límites

Se consultó documentación actual de MediaPipe Face Landmarker y FastAPI Request
y UploadFile; el contexto anterior ya incluía Pose Landmarker y React. Context7
no tenía documentación exacta de FastAPI 0.115.0, por lo que no se asumieron
garantías automáticas de versiones posteriores. Referencias en el contrato.

Queda pendiente para T3/T4: demostrar observabilidad sentada y paridad de
extractores, medir piso de ruido, ajustar parámetros técnicos y probar latencia.
T5/T11 deben verificar RAM, límites, autenticación y ausencia de temporales en
toda la ruta. La sensibilidad comunicacional requiere ejemplos VISUM; los
parámetros propuestos no son una validación atribuida a Jorge.

## Siguiente tarea

T3: extraer medidas y calidad con pruebas de imágenes sin persona, asimetría,
escala/aspecto, oclusiones, caderas fuera de imagen y compatibilidad de runtime.
No hay nuevas dudas funcionales bloqueantes. No se han realizado commits, push,
migraciones ni despliegues en T2.
