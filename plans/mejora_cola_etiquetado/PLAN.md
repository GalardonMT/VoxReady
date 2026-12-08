# Mejora de la cola de etiquetado

Fecha: 7 de diciembre de 2026.
Rama: `feature/mejora-cola-etiquetado`.
Base al crear la rama: `origin/main`, commit `b7fcb41e5765a83e96d648a13bffb3b262e96082`.

## Objetivo y decisiones

Facilitar la búsqueda y revisión de casos con páginas de diez elementos,
tarjetas legibles, una distribución adaptable y controles de video completos.

- Mantener los colores de VoxReady.
- Monitores amplios: video y rúbrica en paralelo; con menos espacio: video arriba.
- Mostrar y buscar el código seudonimizado del vocero que ya entrega la API.
- Buscar por caso, código del vocero o escenario; filtrar por fechas y motivo.
- Usar fecha de fin de sesión en Pendientes y fecha de última revisión en Revisadas.
- Ordenar por fecha, puntaje IA global o código del vocero, en ambas direcciones.
- Conservar la corrección abierta al navegar por los resultados de la lista.

## Fases y tareas

Se trabaja una tarea por avance. El cierre distingue diseño, implementación y
verificación; completar un contrato no significa que la API ya lo implemente.

| Fase | Tarea | Entregable y condición de cierre | Estado |
|---|---|---|---|
| 1. Preparación | T1. Crear rama y comprobar la base | Rama desde `main` actualizado y resultados iniciales registrados. | Completada |
| 2. Consulta | T2. Definir contrato | Parámetros, respuesta, compatibilidad, fechas, orden, errores y criterios verificables en [CONTRATO_CONSULTA_CASOS.md](CONTRATO_CONSULTA_CASOS.md). | Completada: diseño |
| 2. Consulta | T3. Implementar y probar API/store | Filtros y paginación en servidor; conteos coherentes; pruebas del contrato y compatibilidad. | Implementada; integración SQL local verificada y corregida en T8. [Cierre T3](CIERRE_TAREA_3.md), [cierre T8](CIERRE_TAREA_8.md). |
| 3. Lista | T4. Conectar paginación y filtros | Controles operativos, carga/vacío/error, respuestas antiguas ignoradas y caso abierto independiente de la página. | Implementada; modelos, navegador y compilación aprobados. [Cierre T4](CIERRE_TAREA_4.md). |
| 3. Lista | T5. Renovar tarjetas | Mayor legibilidad, código de vocero visible, jerarquía de datos y selección clara. | Implementada; revisión visual, navegador y compilación aprobados. [Cierre T5](CIERRE_TAREA_5.md). |
| 4. Revisión | T6. Aplicar diseño adaptable | Ancho y separación propios de esta pantalla; título «Evaluación y calibración»; video/rúbrica sin estrecharse. | Implementada; tres tamaños y conservación de edición verificados. [Cierre T6](CIERRE_TAREA_6.md). |
| 4. Revisión | T7. Corregir controles de video | Barra centrada y completa, con reproducción, saltos, volumen, velocidad y pantalla completa accesibles. | Implementada y validada en escritorio, notebook y móvil. [Cierre T7](CIERRE_TAREA_7.md). |
| 5. Validación | T8. Revisar flujo completo | Pruebas, lint/tipos/build pertinentes y revisión visual de lista, edición y video en distintos tamaños. | Completada para el alcance local acordado; Azure pendiente. [Cierre T8](CIERRE_TAREA_8.md). |

## Evidencia de T1

- Frontend: `npm run test:labeling`, 17 aprobadas.
- Backend: 24 aprobadas, 8 omitidas por la condición existente de Windows con
  Python 3.14 y 1 excluida después de que la ejecución quedara detenida en
  `test_unhandled_error_and_response_validation_keep_cors_headers`.
- Esas pruebas omitidas/excluida no se consideran aprobadas y siguen pendientes
  en esta línea base. Las ocho pruebas HTTP y la prueba de CORS se ejecutaron
  posteriormente sin omisiones en el entorno compatible de T3.

## Alcance de T2

Se revisaron API, esquemas, consultas del store, servicio y consumidores del
frontend. T2 entrega documentación de diseño y enlaza la extensión al contrato
histórico; no modifica todavía los endpoints ni la pantalla.

La siguiente tarea tras T2 era T3. No se contemplan migraciones persistentes, cambios en
el algoritmo público de códigos de vocero, despliegue, reentrenamiento ni
publicación de configuraciones para esta mejora.

Verificación documental de T2: cinco enlaces locales resueltos, dos ejemplos JSON
válidos y coherentes con las fórmulas de paginación, ocho parámetros definidos y
siete criterios de aceptación con su tarea de verificación. `git diff --check`
sin errores. No se ejecutaron pruebas funcionales para este cambio documental;
la validación de la API nueva comienza en T3.

## Cierre de T3 y siguiente tarea

La consulta ampliada está implementada en API/store y esquemas. Se aprobaron
101 pruebas backend sin omisiones y 17 pruebas de regresión del frontend.
Los detalles del entorno, cobertura y límites están en [CIERRE_TAREA_3.md](CIERRE_TAREA_3.md).

La ejecución SQL real (materialización, hash, colaciones y concurrencia) sigue
pendiente; Docker estaba apagado y no se accedió a Azure. No se confunde la
ejecución relacional de la consulta final en SQLite con una validación de T-SQL.

T3 dio paso a T4 para conectar los controles y proteger el caso abierto.

## Cierre de T4 y siguiente tarea

La pantalla consulta la API paginada y conserva filtros/página por pestaña. El
caso abierto, borrador y reserva no dependen de los resultados de la lista.
Al elegir otro caso con cambios sin guardar se solicita descartar o permanecer.

Verificación: 24 pruebas de modelo, 10 de interacción en Edge con API sintética,
102 pruebas backend sin omisiones, TypeScript, lint de los archivos afectados y
compilación de producción aprobados. [Evidencia y alcance de T4](CIERRE_TAREA_4.md).

T4 dio paso a T5 para renovar las tarjetas. La ejecución SQL real y la
aceptación integrada permanecen pendientes en T8.

## Cierre de T5 y siguiente tarea

Las tarjetas ahora muestran vocero, escenario, fecha de sesión/revisión, motivo,
duración y puntaje IA con mayor espacio y jerarquía. La selección incluye la
marca «Abierto», fondo suave y acento naranja; el foco por teclado es visible.
La lista de diez casos tiene altura acotada y desplazamiento interno.

Verificación: 24 pruebas de modelo, 13 de navegador (10 regresiones de T4 y 3
comprobaciones nuevas), lint y compilación con TypeScript aprobados. Se
inspeccionaron capturas de escritorio, móvil y tema oscuro con datos sintéticos.
Detalle y límites: [CIERRE_TAREA_5.md](CIERRE_TAREA_5.md).

T5 dio paso a T6 para adaptar el área de revisión.

## Cierre de T6 y siguiente tarea

La cola usa un lienzo de hasta 1600 px solo en esta pantalla. Video y evaluación
se disponen en paralelo cuando el detalle tiene espacio suficiente y se apilan
en notebook/móvil. El nuevo título es «Evaluación y calibración» y los campos
separan nombre, propuesta IA, valor experto y justificación.

Verificación: 24 pruebas de modelo, 17 de navegador, lint y compilación con
TypeScript aprobados. Se inspeccionaron las tres distribuciones con un video
sintético local. Redimensionar conserva los campos, caso abierto y reserva.
Detalle y límites: [CIERRE_TAREA_6.md](CIERRE_TAREA_6.md).

T6 dio paso a T7 para corregir los controles del reproductor.

## Cierre de T7 y siguiente tarea

La barra del video permanece visible bajo la imagen, dentro de su mismo ancho.
Los grupos de controles quedan centrados y saltan a dos filas cuando falta espacio;
la línea de tiempo y el tiempo transcurrido tienen su propia fila. Se mantienen
reproducción, saltos, volumen, velocidad y pantalla completa. El diseño usa azul
y naranja de VoxReady, iconos consistentes y una sombra más suave.

Verificación: 24 pruebas de navegador, 24 de modelos, lint y compilación con
TypeScript aprobados. Se inspeccionaron capturas en cuatro tamaños y pantalla
completa. Detalle y límites: [CIERRE_TAREA_7.md](CIERRE_TAREA_7.md).

T7 dio paso a T8 para validar el flujo completo localmente.

## Cierre de T8

La validación con SQL Server real detectó y corrigió un problema de alcance de
tablas temporales en consultas parametrizadas con ODBC. Ahora la tabla se crea
vacía sin parámetros y se llena mediante una consulta parametrizada antes de
calcular conteos y página.

Resultados: **122 pruebas backend**, incluidas ocho con SQL Server local real;
**24 de modelos frontend** y **28 de navegador**, todas aprobadas. Compilación,
TypeScript, lint del cambio y revisión visual aprobados. El lint global y tres
pruebas del dashboard presentan fallos previos en archivos sin cambios, que se
registran por separado en [CIERRE_TAREA_8.md](CIERRE_TAREA_8.md).

Por decisión del usuario, se cierra T8 con la validación local y **Azure queda
pendiente**. No se ha desplegado ni publicado la rama. La integración con datos,
autenticación y grabaciones reales debe verificarse en un entorno autorizado
antes de afirmar aceptación en Azure.

Revisión posterior: el usuario abrió la aplicación local con su cuenta y se
comprobó la consulta autenticada de dashboard, cola y video real. Se encontraron
dos detalles pendientes de presentación: fechas sin zona en reservas/historial
y duración no disponible cuando falta el inicio de sesión. Evidencia, límites
y correcciones propuestas en [REVISION_SESION_AUTENTICADA.md](REVISION_SESION_AUTENTICADA.md).

Los dos hallazgos posteriores quedaron corregidos: UTC explícito en respuestas
de reserva/revisiones y duración de grabación como respaldo de un intervalo de
sesión no disponible. Se aprobaron 133 pruebas backend y 24 de modelos frontend;
se actualizó únicamente la API local y se comprobaron fechas/duraciones de los
datos existentes sin guardar revisiones. Detalle y límites:
[CIERRE_AJUSTES_HORARIOS_DURACION.md](CIERRE_AJUSTES_HORARIOS_DURACION.md).

## Preparación del PR a main

La rama se adelantó sin conflictos a `origin/main` en `71a0d20`, conservando
la corrección de UUID de escenarios incorporada por el PR #31. Sobre esa base
se aprobaron de nuevo 133 pruebas backend, 24 de modelos de etiquetado,
28 de navegador y 21 de flujo de escenarios; la compilación y el lint de los
archivos frontend del cambio también pasaron.

Los errores globales previos documentados permanecen fuera del cambio. Los
archivos `.env` y la configuración local de autenticación no forman parte del PR.
La API debe actualizarse antes o junto al frontend porque la nueva pantalla
consume los metadatos de paginación ampliados.

## Referencias de trabajo

- [Contrato histórico de la cola](../cola_etiquetado/CONTRATOS_Y_MATRIZ.md).
- ECC: `api-design` e `intent-driven-development`, aplicados a compatibilidad,
  parámetros de consulta, estados de error y criterios observables.
- Context7: documentación oficial actual de FastAPI sobre parámetros de consulta
  y validación. No había documentación indexada específica de `0.115.0`; por
  ello, la implementación se verificará contra las dependencias del proyecto.
- Context7 consultado en T1: limpieza de consultas en React para evitar aplicar
  respuestas antiguas al cambiar filtros o página.
