# T10. Informe de postura para el vocero

Rama `feat/linea-base-corporal`. Implementación y verificación locales.

## Resultado

El informe del vocero muestra la puntuación corporal solo cuando hubo medidas
comparables con su referencia personal. Presenta cabeza, hombros y tronco por
separado. Una zona excluida por elección aparece como «Excluida por ti»; una zona
que la cámara o el análisis no pudieron medir aparece como «No se pudo evaluar».
Ninguna de las dos recibe una puntuación ni reduce el resultado corporal.

Si no hubo evaluación corporal, se muestra «No evaluable» con una explicación
breve. Los ceros medidos se conservan como ceros. El informe no expone
identificadores de referencia ni huellas de política al vocero. Las sesiones del
método anterior se identifican como tales cuando su informe incluye esa
información.

Las vistas de informe completo y de coach eliminan números y fortalezas de
ejemplo. Las métricas y áreas sin datos permanecen ausentes. La API ya no cambia
un resultado ausente por 75 ni asigna una confianza de 70 por defecto. Cuando
solo quedan las tablas del informe, conserva la elección del método corporal y
las exclusiones de la sesión, sin reconstruir una puntuación inexistente.

El historial muestra el método utilizado. Los gráficos y deltas solo comparan
sesiones del método anterior entre sí o sesiones personales con la misma
referencia, política y cobertura de evaluación. Las demás sesiones conservan
sus resultados individuales sin una flecha de mejora o deterioro engañosa.

La revisión manual de un caso parcial permite enviar las áreas evaluables sin
crear una corrección ni un cero para expresión cuando esa área está ausente.

## Verificación

- 23 pruebas dirigidas de frontend: presentación, servicio de informe, modelo
  corporal e historial.
- 72 pruebas dirigidas de backend: informe, progreso y revisión manual.
- TypeScript, ESLint de los archivos del informe y compilación de producción
  de Next.js aprobados.
- `git diff --check` aprobado.

Estas son pruebas locales con datos controlados. T11 verificará el recorrido
completo en navegador, cámara real, migración, permisos y entornos de entrega.
La calibración de umbrales con VISUM sigue pendiente antes de habilitar la
función; `.env.example` mantiene la opción corporal desactivada.
