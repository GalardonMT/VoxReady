"""Apply/verify the additive account status migration against an explicit database."""
import argparse
import os
from pathlib import Path

import pyodbc


def verify(cursor):
    row = cursor.execute("""SELECT TYPE_NAME(user_type_id),max_length,is_nullable
        FROM sys.columns WHERE object_id=OBJECT_ID('dbo.app_user') AND name='account_status'""").fetchone()
    if row is None or tuple(row) != ('nvarchar', 40, False):
        raise ValueError('Falta dbo.app_user.account_status NVARCHAR(20) NOT NULL.')
    row = cursor.execute("""SELECT 1 FROM sys.check_constraints
        WHERE parent_object_id=OBJECT_ID('dbo.app_user') AND name='CK_app_user_account_status'
          AND is_disabled=0 AND is_not_trusted=0""").fetchone()
    if row is None:
        raise ValueError('Falta la restricción verificada del estado de cuentas.')
    row = cursor.execute("""SELECT 1 FROM sys.default_constraints
        WHERE parent_object_id=OBJECT_ID('dbo.app_user')
          AND parent_column_id=COLUMNPROPERTY(OBJECT_ID('dbo.app_user'),'account_status','ColumnId')
          AND definition IN ('(''active'')','(N''active'')')""").fetchone()
    if row is None:
        raise ValueError('Falta el estado activo por defecto para las nuevas cuentas.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--verify-only', action='store_true')
    mode.add_argument('--apply', action='store_true')
    parser.add_argument('--expected-database', required=True)
    args = parser.parse_args()
    connection_string = os.environ.get('SQL_CONNECTION_STRING', '')
    if not connection_string:
        raise ValueError('Falta SQL_CONNECTION_STRING.')
    if 'DRIVER=' not in connection_string.upper():
        connection_string = 'DRIVER={ODBC Driver 18 for SQL Server};' + connection_string
    connection = pyodbc.connect(connection_string, timeout=15, autocommit=False)
    connection.timeout = 15
    try:
        cursor = connection.cursor()
        actual = cursor.execute('SELECT DB_NAME()').fetchone()[0]
        if actual != args.expected_database:
            raise ValueError('La base no coincide con el destino esperado.')
        if args.apply:
            cursor.execute("EXEC sys.sp_set_session_context @key=N'voxready_expected_database',@value=?", actual)
            migration = Path(__file__).resolve().parents[1] / 'migrations' / '005_user_account_status.sql'
            cursor.execute(migration.read_text(encoding='utf-8'))
        verify(cursor)
        connection.commit()
        print('Estado de cuentas verificado.')
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


if __name__ == '__main__':
    main()
