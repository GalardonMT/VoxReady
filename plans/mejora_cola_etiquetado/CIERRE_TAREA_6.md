# T6 — Distribución adaptable de la revisión

Fecha: 7 de diciembre de 2026.
Rama: `feature/mejora-cola-etiquetado`.
Estado: **implementada; compilación, interacción y revisión visual aprobadas**.
Plan: [PLAN.md](PLAN.md).

## Resultado

La cola dispone de un ancho máximo de **1600 px**, aplicado solo al lienzo de
la pantalla de etiquetado del configurador maestro. Las demás pantallas conservan
su clase de lienzo habitual. La lista lateral mantiene sus 320 px; el detalle
usa el espacio restante y ambos se apilan al reducirse el ancho de la ventana.

La distribución interna se basa en el espacio disponible del detalle:

- Base: grabación arriba y evaluación debajo, ambas centradas/dentro del ancho
  de su sección. El video dispone de una superficie con máximo de 960 px.
- A partir de 600 px de detalle, los campos de rúbrica y métricas se agrupan
  en dos columnas; en un detalle menor, usan una columna.
- A partir de 1040 px de detalle, grabación y evaluación se colocan en paralelo,
  con separación de 24 px y algo más de ancho para la grabación.
- La decisión utiliza un contenedor CSS propio del espacio de trabajo, de modo
  que responde al ancho efectivo del detalle. La referencia técnica consultada
  fue la guía de [consultas de contenedor de MDN](https://developer.mozilla.org/en-US/docs/Web/CSS/Guides/Containment/Container_queries).

El nuevo título es **«Evaluación y calibración»**, con el subtítulo
«Compara los puntajes de la IA y registra el criterio experto».

También se reorganizaron:

- Cabecera: caso, escenario, vocero, duración, motivo y estado de reserva.
- Campos: nombre en su propia línea, propuesta IA junto al valor experto y
  justificación debajo. Las diferencias y desviaciones mantienen sus cálculos.
- Métricas por categoría, observaciones generales, acciones e historial.
- Espacio interior, bordes, radios, foco y fondos usando los tokens de VoxReady.

No se modifican validaciones, precisión, límites, guardado, clasificación ni
reglas de reservas. El cambio de distribución no desmonta el caso al redimensionar.

## Archivos

- `frontend/src/app/(master)/master/page.tsx`: clase del lienzo ampliado solo
  cuando está activa la cola de etiquetado.
- `LabelingQueueView.tsx` y su CSS: cuadrícula exterior y panel de detalle.
- `LabelingCaseWorkspace.tsx` y su nuevo CSS: cabecera, regiones de grabación y
  evaluación, campos y agrupaciones adaptables.
- Fixture de navegador: usa la misma clase de lienzo de la pantalla, para no
  probar el componente dentro del antiguo contenedor fijo de 1080 px.
- `frontend/tests/browser/fixtures/review-demo.webm`: clip sintético local de
  3 segundos, 960 × 540, sin audio y sin datos de personas. Su README documenta
  la procedencia. Se exceptúa únicamente este archivo de la regla general que
  excluye videos de Git.

El clip se generó con FFmpeg ya instalado. No se añaden dependencias de
producción ni se requieren herramientas de generación para ejecutar las pruebas.
La ruta de grabación de la prueba se intercepta y devuelve este archivo local;
no se consulta Azure ni se solicita un video externo.

## Verificación

| Comprobación | Resultado |
|---|---|
| Modelos: `npm run test:labeling` | 24 aprobadas. |
| Navegador: `npm run test:labeling:browser` con Edge | 17 aprobadas, sin omisiones. |
| Lint de los TSX y scripts afectados | Sin errores ni advertencias. |
| `npm run build` | Compilación, TypeScript y generación estática aprobados. |
| `git diff --check` | Sin errores. |

Los cuatro casos nuevos de T6 verifican:

1. **1920 × 1080**: video y rúbrica en paralelo, separados, con cuatro áreas y
   cuatro justificaciones. El video sintético se decodifica a su ancho de origen.
2. **1366 × 900**: video arriba y rúbrica debajo, con campos en dos columnas.
3. **390 × 844**: detalle con ancho útil, paneles apilados, campos en una columna,
   métricas visibles y ausencia de desbordamiento horizontal de la página/detalle.
4. **Cambio de tamaño durante una edición**: se conservan comentario, puntaje y
   justificación; no se repiten solicitudes de detalle/video ni se libera la
   reserva. Un lienzo normal de la página mantiene su ancho anterior.

Durante la validación móvil se corrigió el orden de las reglas CSS para que
la cuadrícula de escritorio no sustituyera la regla de una columna. La suite
completa se ejecutó de nuevo después de la corrección.

Se inspeccionaron las capturas completas de escritorio/notebook y la comparación
móvil. Los archivos se generan en `frontend/test-results` y se conservaron seis
copias locales en el área de visualizaciones de este chat: comparación y página
completa para escritorio, notebook y móvil. El clip y los metadatos son sintéticos;
el fixture bloquea fuentes/destinos externos y usa la tipografía de sistema.

## Límites y siguiente tarea

T6 adapta la superficie y el formulario. **Los controles internos del video no
se modificaron**: el recorte en anchos pequeños sigue siendo el trabajo de T7.
La decodificación del clip prueba el encaje del elemento de video; no acredita
el flujo de grabaciones selladas de Azure ni una prueba completa de reproducción.

La ejecución T-SQL real, colaciones/hash y concurrencia SQL continúan pendientes
para la aceptación integrada de T8. No se realizaron despliegues, commits o push.

La siguiente tarea es **T7: adaptar, completar y centrar los controles del video**.

## Guías consultadas

- Guía local de Next.js sobre límites de componentes de cliente y pautas de
  composición/estado de ECC `frontend-patterns`, aplicadas en las tareas anteriores.
- MDN: consultas de contenedor, enlazada junto a la decisión de distribución.
- Context7: FFmpeg para fuentes de video sintéticas, `drawbox` y `drawtext`.
  No había índice específico de FFmpeg 9.0.1; se usó documentación actual y se
  verificó la generación con la instalación local.
