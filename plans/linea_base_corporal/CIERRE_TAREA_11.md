# T11. Verificación local de la línea base corporal

Rama `feat/linea-base-corporal`. Verificación del 14 de diciembre de 2026.

## Resultado

El recorrido de preparación corporal y la presentación del informe se probaron
en navegador con una cámara y respuestas de API simuladas. La primera referencia
duró 10 segundos en postura cómoda y 25 hablando; la comprobación posterior,
10 y 15 segundos. Se comprobó que el escenario se ofrece después de confirmar,
que la cámara se libera al salir y que continuar sin evaluación no envía imágenes.
El informe presenta cabeza evaluada, hombros no evaluables y tronco excluido sin
asignarles notas a estas dos últimas zonas ni exponer identificadores internos.

Las pruebas de API, worker y visión verifican por separado la autorización, el
cálculo, la referencia fijada por sesión y el tratamiento de zonas ausentes. La
migración se ejecutó en SQL Server local con datos sintéticos, incluida su
reversión en vacío, la protección frente a reversión con datos, el aislamiento
entre cuentas y empresas, la concurrencia y el borrado interno de la cuenta.
El contenedor temporal de SQL Server se detuvo y eliminó al terminar.

## Evidencia

- Backend: 94 pruebas de API, recibos, flujo, progreso y escenarios aprobadas.
- SQL Server real local: 4 pruebas de migración, aislamiento y persistencia
  aprobadas.
- Worker: 171 aprobadas y 2 omitidas por requerir servicios Azure optativos.
- Visión: 93 aprobadas con el modelo MediaPipe local.
- Frontend: 37 pruebas dirigidas de flujo e informe aprobadas.
- Navegador Edge: 8 pruebas aprobadas. Incluyen teclado, tamaños de 1440, 768 y
  375 px, modo claro y oscuro, y auditoría automatizada de accesibilidad WCAG
  con axe en las vistas cubiertas.
- TypeScript, ESLint dirigido, compilación de producción de Next.js y
  `git diff --check` aprobados.

Capturas locales: [preparación en escritorio](../../../.codex/visualizations/2026/12/10/01a2601d-0426-72f2-8ff0-f7056e6946b8/t11-browser/calibracion-desktop-1440.png),
[preparación móvil](../../../.codex/visualizations/2026/12/10/01a2601d-0426-72f2-8ff0-f7056e6946b8/t11-browser/calibracion-mobile-375.png),
[informe completo móvil](../../../.codex/visualizations/2026/12/10/01a2601d-0426-72f2-8ff0-f7056e6946b8/t11-browser/informe-completo-mobile-375.png)
y [coach en tableta](../../../.codex/visualizations/2026/12/10/01a2601d-0426-72f2-8ff0-f7056e6946b8/t11-browser/informe-coach-tablet-768.png).

## Privacidad y límites

La revisión del código confirma que la captura usa imágenes JPEG transitorias en
memoria, limita el tamaño del cuerpo HTTP, no solicita audio para calibrar y
guarda en SQL solo medidas, calidad y metadatos. El navegador probado no dejó
medios en `localStorage`; los tests verifican la liberación de pistas de cámara.
Esto no verifica por sí solo la configuración de proxy, trazas o telemetría del
entorno desplegado.

La cámara de navegador fue simulada: falta repetir el recorrido con una cámara
física, una persona sentada y el stack integrado real. No se probaron Azure ni
el despliegue. El borrado de las tablas nuevas está probado en el store, pero
no existe un flujo de eliminación de cuenta conectado para comprobarlo de punta
a punta. Los umbrales de evaluación requieren calibración con VISUM. La opción
permanece desactivada por defecto en `.env.example`.

T12 queda para revisar código y seguridad, preparar la entrega y registrar las
validaciones pendientes antes de activar la función.
