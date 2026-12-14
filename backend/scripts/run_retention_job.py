#!/usr/bin/env python3
"""CLI ejecutable para el job idempotente de retención de videos UK GDPR (GDPR-09).

Uso:
    python scripts/run_retention_job.py --dry-run
    python scripts/run_retention_job.py --client-id <UUID> --dry-run
    python scripts/run_retention_job.py --batch-size 100
"""

import argparse
import json
import os
import sys
from pathlib import Path
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

try:
    from dotenv import load_dotenv

    load_dotenv(override=False)
    load_dotenv("../.env", override=False)
except ImportError:
    pass

import retention_job


def _normalize_sql(conn_str: str) -> str:
    if not conn_str:
        return conn_str
    if "Driver=" in conn_str or "DRIVER=" in conn_str:
        return conn_str
    return conn_str


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Ejecuta un barrido idempotente de purga de grabaciones vencidas o metrics_only."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Simula la purga y reporta candidatos sin modificar SQL ni Blob Storage.",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=retention_job.DEFAULT_BATCH_SIZE,
        help=f"Máximo de sesiones a evaluar por barrido (1..{retention_job.MAX_BATCH_SIZE}).",
    )
    parser.add_argument(
        "--client-id",
        type=str,
        default=None,
        help="UUID opcional de una empresa específica para acotar el barrido.",
    )
    parser.add_argument(
        "--json",
        dest="as_json",
        action="store_true",
        help="Imprime el resultado completo en formato JSON.",
    )
    args = parser.parse_args(argv)

    client_id = None
    if args.client_id:
        try:
            client_id = str(uuid.UUID(args.client_id))
        except ValueError:
            print("ERROR: --client-id debe ser un UUID válido.", file=sys.stderr)
            return 2

    sql_conn_str = _normalize_sql(os.getenv("SQL_CONNECTION_STRING", "").strip())
    storage_conn_str = os.getenv("STORAGE_CONNECTION_STRING", "").strip()
    container_name = (
        os.getenv("STORAGE_CONTAINER_NAME")
        or os.getenv("BLOB_CONTAINER_NAME")
        or "recordings"
    )

    try:
        result = retention_job.run_retention_sweep(
            sql_connection_string=sql_conn_str,
            storage_connection_string=storage_conn_str,
            container_name=container_name,
            dry_run=bool(args.dry_run),
            batch_size=args.batch_size,
            client_id=client_id,
        )
    except Exception as exc:
        print(f"ERROR: fallo ejecutando retention-job ({type(exc).__name__}): {exc}", file=sys.stderr)
        return 1

    if args.as_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        mode = "DRY-RUN" if result["dryRun"] else "REAL"
        print(
            f"[retention-job:{mode}] status={result['status']} "
            f"sessions_scanned={result['sessionsScanned']} "
            f"sessions_eligible={result['sessionsEligible']} "
            f"sessions_purged={result['sessionsPurged']} "
            f"blobs_deleted={result['blobsDeleted']} "
            f"blobs_missing={result['blobsAlreadyMissing']} "
            f"labeling_eligible={result['labelingEvidenceEligible']} "
            f"labeling_purged={result['labelingEvidencePurged']} "
            f"labeling_pending_preserved={result['labelingPendingPreserved']} "
            f"errors={len(result['errors'])}"
        )

    return 1 if result["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
