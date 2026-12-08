# T5 — Tarjetas de casos más legibles

Fecha: 7 de diciembre de 2026.
Rama: `feature/mejora-cola-etiquetado`.
Estado: **implementada y verificada visualmente con datos sintéticos**.
Plan: [PLAN.md](PLAN.md).

## Resultado

Se extrajo `LabelingCaseCard.tsx` para presentar la información de cada caso con
la misma jerarquía en Pendientes y Revisadas:

1. Número de caso y estado visible; el caso seleccionado se identifica como
   «Abierto» junto a una marca, además del acento naranja y `aria-pressed`.
2. Código seudonimizado del vocero, visible sin abrir el detalle.
3. Escenario completo, con ajuste de línea incluso para palabras muy largas.
4. Fecha identificada como Sesión o Revisión, en `America/Santiago`.
5. Motivo persistido del caso, con las áreas críticas cuando están disponibles.
6. Duración y puntaje IA en un pie separado, con valor numérico destacado.

Las fechas, duraciones o puntajes ausentes se indican con texto explícito:
«Fecha no disponible», «Sin duración» o «Sin puntaje». No se inventan valores ni
se recalculan clasificaciones o puntajes.

El lateral pasa de 280 a 320 px en escritorio y ocupa el ancho disponible en
pantallas pequeñas. Las tarjetas tienen más espacio interior, esquinas suaves,
sombras discretas y tipografía mayor en número/escenario/puntaje. Los colores
proceden de las variables existentes de VoxReady y respetan el tema oscuro.

La lista conserva hasta diez casos por página, pero su altura visual está
acotada a 640 px y permite desplazamiento interno. La paginación queda fuera
del área desplazable. Esto evita extender la página según la suma de alturas
de diez tarjetas más grandes; no reduce la cantidad de casos consultados.

## Interacción conservada

- Cada tarjeta sigue siendo un botón nativo con foco visible y selección mediante
  Tab/Enter; los iconos decorativos no agregan nombres al lector de pantalla.
- El estado seleccionado también se expresa mediante texto, no solo color.
- Las tarjetas se deshabilitan mientras se guarda una corrección.
- Las transiciones de borde, fondo y sombra se eliminan al solicitar movimiento
  reducido. No se agregan movimientos de escala o desplazamiento al pasar el ratón.
- Se mantiene la selección independiente de los resultados de T4 y la
  confirmación antes de descartar un borrador al abrir otro caso.

## Archivos

- `frontend/src/components/master/LabelingCaseCard.tsx`: componente de tarjeta.
- `frontend/src/components/master/LabelingQueueView.tsx`: lista semántica y uso
  del componente, sin modificar las reglas de consulta/edición.
- `frontend/src/components/master/LabelingQueueView.module.css`: ancho, tarjetas,
  desplazamiento, foco y estados visuales.
- `frontend/tests/browser/labelingQueue.spec.mjs`: tres comprobaciones adicionales
  de contenido, adaptación y teclado, más capturas.

Se reutiliza Lucide React ya instalado; T5 no añade dependencias ni cambia API,
esquemas o persistencia.

## Verificación

| Comprobación | Resultado |
|---|---|
| Modelos: `npm run test:labeling` | 24 aprobadas. |
| Navegador: suite completa de la cola | 13 aprobadas en Edge sin ventana. |
| Casos T5 tras estabilizar las capturas | 3 aprobados; se deshabilitan las animaciones al capturar el estado final. |
| ESLint de componentes/pruebas afectados | Sin errores ni advertencias. |
| `npm run build` | Compilación, TypeScript y generación estática aprobados. |
| `git diff --check` | Sin errores. |

Los tres casos nuevos comprueban:

- Escritorio a 1400 × 1000: diez elementos, metadatos completos, textos largos,
  valores ausentes, ausencia de desbordamiento horizontal y lista desplazable.
- Móvil a 390 × 844: las mismas condiciones dentro del ancho del lateral.
- Selección por Tab/Enter, marca de caso abierto y fecha de revisión en Revisadas.

Se inspeccionaron las capturas generadas de ambos laterales y de la tarjeta
seleccionada en temas claro/oscuro. Las capturas del fixture usan fuentes del
sistema para evitar solicitudes externas; la aplicación continúa heredando su
fuente habitual. Los títulos y los valores de estas capturas son sintéticos.

Los PNG se generan en `frontend/test-results`, excluido de Git. Se guardaron
copias locales de los cuatro artefactos de T5 en el área de visualizaciones de
este chat, para conservarlos cuando otra ejecución renueve `test-results`:
`cola-escritorio.png`, `cola-movil.png`, `tarjeta-seleccionada.png` y
`tarjeta-tema-oscuro.png`.

## Alcance pendiente

Este cierre acredita las tarjetas y su interacción con la cola local de pruebas.
La distribución final del video/rúbrica y el ancho general corresponden a T6;
el recorte de controles del reproductor, a T7. La ejecución SQL real y la
aceptación con servicios integrados siguen pendientes en T8.

No se creó commit, push ni despliegue. La siguiente tarea es **T6**.

## Guías consultadas

- Guía local de Next.js sobre componentes de cliente y las pautas de estado y
  accesibilidad de ECC `frontend-patterns` aplicadas en T4.
- Context7: Lucide React 1.47.0 para componentes de iconos y atributos SVG.
- Context7: Playwright para capturas de elementos, imágenes del estado final
  y navegación por teclado. No había índice específico de Playwright 1.65.2;
  la ejecución se verificó contra la versión instalada.
