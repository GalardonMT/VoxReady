# Entrega Final — VoxReady (`v1.0`)

Este paquete contiene el código fuente limpio, los scripts SQL autocontenidos, las plantillas de Infraestructura como Código (Azure Bicep) y la documentación necesaria para desplegar y operar **VoxReady**.

---

## Contenido del paquete

```text
VoxReady-Entrega-Alloxentric/
├── LEEME_ENTREGA.md                                      # Este índice
├── documentacion/
│   ├── 01_Guia_Despliegue_y_Transicion_Produccion.md     # Runbook completo de despliegue y paso a producción
│   └── 02_Manual_de_Usuario_VoxReady.*                   # Manual de uso para los 3 roles
├── sql/
│   ├── 01_schema_completo.sql                            # DDL completo (44 tablas activas, FKs, CHECK e índices)
│   ├── 02_seed_obligatorio.sql                           # Rúbrica VISUM inicial (v1.0) + 16 métricas/umbrales
│   ├── 03_bootstrap_master.sql                           # Creación del primer Configurador Maestro (parametrizado)
│   ├── 04_seed_catalogo_visum.sql                        # (Opcional) 3 temas maestros globales VISUM (24 preguntas)
│   └── README.md                                         # Orden de ejecución y verificación SQL
└── codigo/
    ├── frontend/                                         # SPA Next.js 16 + React 19 + TypeScript
    ├── backend/                                          # API FastAPI + Python 3.11 + ODBC 18
    ├── worker/                                           # Procesador multimodal (FFmpeg, audio, visión, Juez LLM)
    ├── voxready-vision/                                  # Microservicio MediaPipe Vision (2 FPS)
    ├── infra/azure/                                      # Plantillas Bicep (dev / prod) + guía operativa
    ├── .github/workflows/                                # Pipelines CI/CD de referencia
    ├── .env.example                                      # Plantilla de variables de entorno (sin secretos)
    ├── docker-compose.yml
    └── README.md
```

---

## Por dónde empezar

1. Leer **`documentacion/01_Guia_Despliegue_y_Transicion_Produccion.md`** (cubre Entra External ID, Bicep, SQL, ACR/Docker, Frontend, variables de entorno, transición a Azure AI Speech `S0` + Service Bus ACA Job, smoke test y apéndice de costos/IA/UK GDPR).
2. Ejecutar las plantillas Bicep de **`codigo/infra/azure/`** editando primero `parameters.prod.bicepparam` con el sufijo único, región y dominio definitivos.
3. Inicializar Azure SQL ejecutando en orden **`sql/01` → `sql/02` → `sql/03`** (y `sql/04` opcional).
4. Consultar **`documentacion/02_Manual_de_Usuario_VoxReady`** para la operación funcional de Vocero, Administrador de Cliente y Configurador Maestro.

---

## Verificaciones ejecutadas sobre esta entrega

* **Infraestructura Bicep:** compilación (`az bicep build`), linter (`az bicep lint`, 0 errores / 0 advertencias) y validación remota en Azure ARM (`az deployment group validate` → `Succeeded` en perfil `dev` y configuración completa `prod`).
* **Scripts SQL:** los 4 scripts (`258` lotes T-SQL) verificados con `SET PARSEONLY ON` contra Azure SQL sin errores ni datos de prueba filtrados.
* **Pruebas automatizadas:** suite de pruebas unitarias de `backend`, `worker`, `voxready-vision` y `frontend` + build productivo Next.js aprobados en CI.
* **Higiene de seguridad:** paquete generado sin archivos `.env`, credenciales, claves API ni historial `.git`.
