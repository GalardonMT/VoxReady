FROM python:3.11-slim-bookworm AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Dependencias para FFmpeg (transcodificación por turno), pyodbc y Microsoft ODBC Driver 18
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    curl \
    gnupg \
    unixodbc-dev \
    gcc \
    g++ \
    && curl -fsSL https://packages.microsoft.com/keys/microsoft.asc | gpg --dearmor --yes -o /usr/share/keyrings/microsoft-prod.gpg \
    && curl -fsSL https://packages.microsoft.com/config/debian/12/prod.list > /etc/apt/sources.list.d/mssql-release.list \
    && apt-get update \
    && ACCEPT_EULA=Y apt-get install -y msodbcsql18 \
    && apt-get clean && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt

FROM base AS application
COPY main.py client_scenarios.py master_topics.py spokesperson_store.py progress_store.py schedule_store.py microlessons.py client_store.py client_usage.py master_dashboard_store.py microlesson_assignment_migration.py metrics_catalog.py metrics_migration.py metrics_store.py labeling_api.py labeling_classification.py labeling_migration.py labeling_store.py ./
COPY report_pdf.py http_hardening.py sql_ids.py ./
COPY schemas ./schemas
COPY services ./services
COPY scripts ./scripts
COPY interview_live ./interview_live
COPY pending_access.py master_access.py entra_access.py entra_directory.py ./
COPY user_directory.py ./
COPY migrations/004_master_access.sql ./migrations/004_master_access.sql
COPY rubric_store.py rubric_migration.py consent_migration.py consent_store.py retention_migration.py retention_store.py retention_job.py deletion_migration.py deletion_store.py ./
COPY migrations/005_user_account_status.sql ./migrations/005_user_account_status.sql
COPY rubric_store.py rubric_migration.py ./
COPY body_calibration_api.py body_calibration_migration.py body_calibration_receipt.py body_calibration_store.py ./

FROM application AS test
COPY tests ./tests
CMD ["python", "-m", "pytest", "tests", "-q", "-p", "no:cacheprovider"]

FROM application AS runtime

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
