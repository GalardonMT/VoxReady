# Editor de rúbrica maestra

El configurador maestro edita los pesos y los descriptores alto, medio y bajo de
Expresión, Tono de voz, Coherencia y Nivel de empatía. Nombres, canales y criterios
provienen de la versión publicada y no son editables. La configuración es global
y está disponible únicamente en español.

Los pesos son enteros entre 5 y 60, en pasos de 5, y deben sumar 100. Cada uno de
los doce descriptores es obligatorio, se recorta en los extremos y admite hasta
1.000 caracteres. Si una versión anterior no tiene descriptores persistidos, el
editor muestra campos vacíos para que un experto los complete; no inventa valores.

## API

Rutas canónicas (también disponibles bajo `/api/master` y `/v1/api/master`):

| Método y ruta | Comportamiento |
| --- | --- |
| `GET /v1/master/rubric` | Devuelve la versión publicada y el campo `draft`, con el borrador global o `null`. |
| `GET /v1/master/rubric?version=…` | Consulta una publicación histórica por etiqueta; `404` si no existe. |
| `PUT /v1/master/rubric` | Crea o actualiza el borrador compartido. |
| `POST /v1/master/rubric/publish` | Publica el borrador guardado como una nueva versión inmutable. |
| `DELETE /v1/master/rubric` | Descarta únicamente el borrador cuya identidad y revisión coinciden. |

El PUT recibe `sourceVersionId`, `draftId` (`null` al crear), `revision` (`0` al
crear) y `areas`. Cada área incluye exclusivamente `areaKey`, `weight` y
`descriptors: {high, medium, low}`. La publicación recibe `version` (etiqueta del
borrador), `revision` y opcionalmente `reevaluate: false`. La reevaluación histórica
no está habilitada; enviar `true` se rechaza. DELETE recibe `draftId` y `revision`.

Todas las rutas exigen identidad autenticada y rol `master_config` verificado en
la base de datos. No se acepta el autor, rol, tenant, nombre, canal ni criterio en
el cuerpo. Las consultas SQL usan parámetros y las lecturas envían `no-store`.
Los textos se muestran mediante controles React, sin interpretar HTML.

## Concurrencia y publicaciones

Un único registro con `draft_slot=1` representa el borrador global. Cada guardado
incrementa su revisión. Una revisión, identidad o versión origen obsoleta produce
`409` antes de escribir. La interfaz conserva los cambios visibles y exige recargar.
El descarte también verifica la revisión y advierte que afecta a todo el equipo.

Los editores de rúbrica y métricas comparten el bloqueo transaccional
`voxready-rubric-metrics`. Conservan borradores independientes: publicar desde uno
invalida la versión origen del borrador del otro, que deberá descartarse y crearse
otra vez. No se publica silenciosamente el trabajo pendiente del otro editor.

La publicación copia áreas con identificadores nuevos, descriptores y las 16
métricas de la versión origen. Después aplica los pesos y los doce descriptores
guardados. Publicación, auditoría (`rubric_publication`) y eliminación del borrador
se confirman en una sola transacción. El editor de métricas también conserva los
descriptores al clonar una rúbrica. Las versiones anteriores no se modifican.

Las sesiones nuevas reciben la versión publicada. El worker carga la versión
exacta guardada en cada sesión, incluidos los análisis en cola. Un error SQL o una
versión inexistente detiene el análisis, sin sustituir otra versión. Las versiones
históricas sin métricas mantienen sus valores numéricos de compatibilidad, con su
identidad original. Una configuración parcial de métricas se rechaza.

Los descriptores publicados llegan al juez de contenido y al generador narrativo
como referencia cualitativa. Los puntajes de visión y voz siguen calculándose a
partir de métricas observadas; los descriptores no reemplazan esas fórmulas ni las
reglas de líneas rojas y seguridad.

## Preparación del despliegue

Antes de habilitar el editor y el worker actualizados, ejecutar en el entorno
autorizado el procedimiento existente:

```powershell
python backend/scripts/prepare_azure_database.py
python backend/scripts/prepare_azure_database.py --verify-only
```

La preparación incorpora `rubric_descriptor` si falta, `rubric_edit_draft` y
`rubric_publication`, con claves foráneas, validación JSON y el único espacio de
borrador. No siembra descriptores ni cambia datos históricos. La preparación
completa también ejecuta las demás migraciones existentes del proyecto; debe
seguir el procedimiento habitual del entorno. Esta PR no ejecuta migraciones
contra la base compartida.

## Validación local

```powershell
# Usar las dependencias del backend y desactivar .env durante las pruebas offline.
$env:PYTHON_DOTENV_DISABLED='1'
$env:DEV_AUTH='false'
$env:ENVIRONMENT='test'
python -m pytest backend/tests/test_rubric_editor.py backend/tests/test_metrics_editor.py backend/tests/test_metrics_editor_unittest.py -q
python -m pytest worker/tests/test_rubric_versions.py worker/test_session_context.py worker/tests/test_gemini_judge.py -q
cd frontend
npm run test:rubric
npm run build
```

Las pruebas de persistencia usan fixtures SQL con estado, no un motor SQL Server.
La ejecución de la migración y la aceptación contra Azure requieren validación
en el entorno de despliegue.
