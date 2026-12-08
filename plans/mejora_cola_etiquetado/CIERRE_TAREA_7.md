# T7 — Controles completos y centrados del reproductor

Fecha: 8 de diciembre de 2026.
Rama: `feature/mejora-cola-etiquetado`.
Estado: **implementada; interacción, compilación y revisión visual aprobadas**.
Plan: [PLAN.md](PLAN.md).

## Resultado

La barra ocupa el mismo ancho que la imagen y queda debajo de ella. Sus grupos
de botones se centran y pasan a dos filas cuando no caben juntos. La posición
y el tiempo transcurrido tienen una fila propia. Los controles permanecen
visibles durante la reproducción, sin cubrir la grabación ni depender del ratón.

El reproductor usa azul marino, acento naranja, iconos de Lucide, radios de 14 px
y una sombra más suave. El botón central queda centrado sobre la imagen.

Se conservan reproducción/pausa, saltos de cinco segundos, volumen, silencio,
velocidades 0.75/1/1.25/1.5/2x y pantalla completa. La posición ahora usa un
control de rango nativo que permite interacción por puntero, tacto y teclado.
Se verifica el puntero y teclado en navegador; no se ha probado un dispositivo
táctil físico.

Los atajos se aplican al enfocar el reproductor, sin interceptar otros campos o
botones de la página. Espacio activa un botón enfocado una sola vez. El estado de
pantalla completa sigue el evento real del navegador, incluso si se rechaza su
activación. Activar el sonido después de bajar el volumen a cero también restaura
el valor visible del deslizador.

## Alcance y archivos

- `frontend/src/components/spokesperson/RecordingVideoPlayer.tsx`: estructura de
  imagen y controles, rango de posición, accesibilidad y eventos.
- `RecordingVideoPlayer.module.css`: presentación adaptable, foco, colores,
  pantalla completa y movimiento reducido.
- `frontend/tests/browser/labelingQueue.fixture.tsx`: variante de prueba del
  reproductor compartido, sin crear una ruta de producción.
- `frontend/tests/browser/labelingQueue.spec.mjs`: siete escenarios nuevos y
  respuesta sintética del video con soporte de solicitudes HTTP por rango.

El componente también se usa en los modales de `CoachReportView` y
`FullVisumReportView`; reciben la mejora sin cambiar sus llamadas ni sus props.
La prueba aislada acredita posición inicial y reproducción automática del
componente compartido tras interacción del usuario. No acredita la apertura de
esos modales con autenticación y grabaciones reales.

No se cambian contratos de API, permisos, solicitudes de grabación, reservas,
guardado de correcciones ni lógica de renovación de enlaces de la cola.

## Verificación

| Comprobación | Resultado |
|---|---|
| `npm run test:labeling:browser` con Edge | 24 aprobadas, sin omisiones. |
| `npm run test:labeling` | 24 aprobadas. |
| Lint de componente, fixture y prueba modificados | Sin errores ni advertencias. |
| `npm run build` | Compilación, TypeScript y generación estática aprobados. |
| `git diff --check` | Sin errores. |

Las pruebas nuevas verifican:

1. **1920 × 1080, 1366 × 900, 390 × 844 y 320 × 740**: seis botones y dos
   deslizadores completos, habilitados y dentro del reproductor; barra bajo la
   imagen y del mismo ancho; grupos centrados al apilarse; sin desbordamiento.
2. Reproducción y pausa, búsqueda por clic y teclado, límites de los saltos,
   volumen a cero/restauración, silencio y ciclo de velocidades.
3. Atajos dentro del reproductor, escritura libre fuera de él y activación
   nativa de botones con espacio sin doble reproducción.
4. Entrada/salida real de pantalla completa y rechazo simulado de la solicitud,
   sin mostrar un estado falso; barra dentro de la altura disponible.
5. Posición inicial y prop de reproducción automática del reproductor aislado.

Se usa el clip sintético local de tres segundos, sin audio, creado en T6. Por su
duración, las pruebas de saltos verifican el límite al inicio/final; no miden un
salto completo de cinco segundos dentro de una grabación larga. Volumen y silencio
se comprueban contra las propiedades reales del elemento de video, sin acreditar
una comprobación auditiva.

Al principio fallaron las búsquedas de posición porque el fixture devolvía el
archivo completo con HTTP 200 ante solicitudes por rango. Se corrigió el fixture
para devolver HTTP 206 y los bytes solicitados. Después se ejecutaron nuevamente
los siete escenarios nuevos y el conjunto completo con resultado aprobado.

Se inspeccionaron las capturas de escritorio, notebook, móvil pequeño y pantalla
completa. Se conservaron cinco imágenes locales bajo el área de visualizaciones
de este chat, carpeta `t7`. Las capturas usan datos sintéticos y tipografía de
sistema; las peticiones externas se bloquean excepto el video interceptado.

## Guías y límites

Se consultaron la guía local de Next.js para componentes de cliente, las pautas
ECC `frontend-patterns` y Context7 sobre eventos de teclado en React y pruebas
de interacción de Playwright. Context7 no tenía índice específico de React
19.2.8 ni Playwright 1.65.2; devolvió documentación actual y el cambio se verificó
con las dependencias instaladas del proyecto.

T8 queda pendiente para la revisión integrada, incluida la ejecución T-SQL,
colaciones/hash, concurrencia y servicios/grabaciones reales. No se accedió a
Azure ni se hicieron despliegues, commits o push en T7.
