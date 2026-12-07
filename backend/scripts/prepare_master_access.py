"""Prepara únicamente invitaciones de maestros; requiere destino explícito para aplicar."""
import argparse
import os
from pathlib import Path
import sys

import pyodbc


def verify(cursor):
    columns = {'id', 'display_name', 'created_by', 'created_at', 'updated_at',
               'token_hash', 'expires_at', 'generation', 'used_at', 'completed_user_id'}
    rows = cursor.execute("SELECT name FROM sys.columns WHERE object_id=OBJECT_ID('dbo.master_access')").fetchall()
    if not columns.issubset({row[0] for row in rows}):
        raise ValueError('Falta el esquema de invitaciones de maestros.')
    required = {'PK_master_access', 'FK_master_access_creator', 'FK_master_access_completed',
                'CK_master_access_name', 'CK_master_access_token', 'CK_master_access_completion'}
    rows = cursor.execute("""SELECT name FROM sys.check_constraints
        WHERE parent_object_id=OBJECT_ID('dbo.master_access') AND is_disabled=0 AND is_not_trusted=0
        UNION ALL SELECT name FROM sys.foreign_keys
        WHERE parent_object_id=OBJECT_ID('dbo.master_access') AND is_disabled=0 AND is_not_trusted=0
        UNION ALL SELECT name FROM sys.key_constraints WHERE parent_object_id=OBJECT_ID('dbo.master_access')""").fetchall()
    if not required.issubset({row[0] for row in rows}):
        raise ValueError('Faltan restricciones verificadas de invitaciones de maestros.')
    row = cursor.execute("""SELECT 1 FROM sys.indexes WHERE object_id=OBJECT_ID('dbo.master_access')
        AND name='UQ_master_access_token' AND is_unique=1 AND is_disabled=0 AND has_filter=1""").fetchone()
    if not row:
        raise ValueError('Falta el índice único de tokens de maestros.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--verify-only', action='store_true')
    mode.add_argument('--apply', action='store_true')
    parser.add_argument('--expected-database')
    args = parser.parse_args()
    if args.apply and not args.expected_database:
        parser.error('--apply requiere --expected-database con la base de destino confirmada.')
    value = os.environ.get('SQL_CONNECTION_STRING', '')
    if not value:
        raise ValueError('Falta SQL_CONNECTION_STRING.')
    if 'DRIVER=' not in value.upper():
        value = 'DRIVER={ODBC Driver 18 for SQL Server};' + value
    connection = pyodbc.connect(value, timeout=15, autocommit=False)
    connection.timeout = 15
    try:
        cursor = connection.cursor()
        if args.apply:
            actual = cursor.execute('SELECT DB_NAME()').fetchone()[0]
            if actual != args.expected_database:
                raise ValueError('La base no coincide con el destino confirmado.')
            cursor.execute("EXEC sys.sp_set_session_context @key=N'voxready_expected_database', @value=?", args.expected_database)
            # ODBC ya abrió la transacción al consultar el destino. Otro BEGIN
            # dejaría un nivel pendiente después de connection.commit().
            sql = (Path(__file__).resolve().parents[1] / 'migrations/004_master_access.sql').read_text(encoding='utf-8')
            cursor.execute(sql)
            while cursor.nextset():
                pass
            verify(cursor)
            connection.commit()
        else:
            verify(cursor)
    finally:
        connection.rollback()
        connection.close()
    if args.apply:
        # Confirmar persistencia fuera de la sesión que ejecutó la migración.
        committed = pyodbc.connect(value, timeout=15, autocommit=True)
        committed.timeout = 15
        try:
            verify(committed.cursor())
        finally:
            committed.close()
    print('MASTER_ACCESS_SCHEMA_OK')


if __name__ == '__main__':
    try:
        main()
    except ValueError as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
    except Exception as error:
        print('No se pudo preparar el esquema: ' + type(error).__name__, file=sys.stderr)
        sys.exit(1)
