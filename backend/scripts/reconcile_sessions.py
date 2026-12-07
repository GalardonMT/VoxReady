#!/usr/bin/env python3
"""CLI para auditar y reconciliar sesiones vencidas en created/analyzing.

Por seguridad ejecuta ``--dry-run`` por defecto (solo lectura + rollback).
Usa ``--apply`` para confirmar la actualización en Azure SQL.
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.seed_master_topics import SeedError, connect as _connect
from session_reconciler import (
    DEFAULT_ANALYZING_TIMEOUT_MINUTES,
    DEFAULT_BATCH_LIMIT,
    DEFAULT_CREATED_TIMEOUT_MINUTES,
    reconcile_stale_sessions,
)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--dry-run",
        action="store_true",
        help="Simula la reconciliación sin modificar Azure SQL (modo por defecto).",
    )
    mode.add_argument(
        "--apply",
        action="store_true",
        help="Aplica los cambios de estado en Azure SQL dentro de una transacción.",
    )
    parser.add_argument(
        "--analyzing-timeout",
        type=int,
        default=DEFAULT_ANALYZING_TIMEOUT_MINUTES,
        help=f"Minutos sin cambios para considerar analyzing vencido (default: {DEFAULT_ANALYZING_TIMEOUT_MINUTES}).",
    )
    parser.add_argument(
        "--created-timeout",
        type=int,
        default=DEFAULT_CREATED_TIMEOUT_MINUTES,
        help=f"Minutos sin cambios para considerar created vencido (default: {DEFAULT_CREATED_TIMEOUT_MINUTES}).",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=DEFAULT_BATCH_LIMIT,
        help=f"Máximo de sesiones a procesar por ejecución (default: {DEFAULT_BATCH_LIMIT}).",
    )
    args = parser.parse_args(argv)
    dry_run = not args.apply

    connection = None
    try:
        connection = _connect()
        connection.timeout = 60
        cursor = connection.cursor()
        cursor.execute("SELECT CONVERT(int, SERVERPROPERTY('EngineEdition')), DB_NAME()")
        engine, db_name = cursor.fetchone()
        if engine not in (5, 8):
            raise SeedError(
                "La reconciliación requiere Azure SQL Database o Azure SQL Managed Instance."
            )

        summary = reconcile_stale_sessions(
            cursor,
            analyzing_timeout_minutes=args.analyzing_timeout,
            created_timeout_minutes=args.created_timeout,
            limit=args.limit,
            dry_run=dry_run,
        )
        if dry_run or summary.get("skipped"):
            connection.rollback()
        else:
            connection.commit()

        summary["database"] = db_name
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0
    except SeedError as error:
        if connection:
            connection.rollback()
        print(f"ERROR: {error}", file=sys.stderr)
    except Exception as error:
        if connection:
            connection.rollback()
        print(
            f"ERROR: reconciliación fallida ({type(error).__name__}); transacción revertida.",
            file=sys.stderr,
        )
    finally:
        if connection:
            connection.close()
    return 1


if __name__ == "__main__":
    sys.exit(main())
