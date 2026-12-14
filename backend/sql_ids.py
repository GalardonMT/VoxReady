"""Canonical RFC 4122 lowercase UUID helpers and centralized SQL connection factory.

All Azure SQL connections in VoxReady backend MUST go through `connect_sql` so that
`pyodbc.SQL_GUID` (SQL Server UNIQUEIDENTIFIER) columns are decoded directly to
canonical lowercase UUID strings before entering application logic.
"""

from __future__ import annotations

import uuid

import pyodbc


def guid_output_converter(raw_bytes: bytes | bytearray | memoryview | str | None) -> str | None:
    """Decode SQL Server UNIQUEIDENTIFIER (pyodbc.SQL_GUID) to lowercase RFC 4122 UUID."""
    if raw_bytes is None:
        return None
    if isinstance(raw_bytes, memoryview):
        raw_bytes = raw_bytes.tobytes()
    if isinstance(raw_bytes, (bytes, bytearray)):
        if len(raw_bytes) == 16:
            return str(uuid.UUID(bytes_le=bytes(raw_bytes)))
        text = bytes(raw_bytes).decode("ascii", errors="strict").strip().strip("{}")
        return str(uuid.UUID(text))
    text = str(raw_bytes).strip().strip("{}")
    return str(uuid.UUID(text))


def canonical_uuid(value: object) -> str:
    """Validate and return a canonical lowercase RFC 4122 UUID string."""
    if value is None or isinstance(value, bool):
        raise ValueError("Identificador UUID inválido.")
    if isinstance(value, uuid.UUID):
        return str(value)
    text = str(value).strip().strip("{}")
    if not text:
        raise ValueError("Identificador UUID inválido.")
    return str(uuid.UUID(text))


def canonical_identifier(value: object) -> str:
    """Normalize valid UUID strings to lowercase; preserve non-UUID opaque identifiers."""
    if value is None:
        return ""
    if isinstance(value, uuid.UUID):
        return str(value)
    text = str(value).strip()
    if not text:
        return ""
    try:
        return str(uuid.UUID(text))
    except (ValueError, TypeError, AttributeError):
        return text


def canonical_optional_identifier(value: object) -> str | None:
    """Normalize optional identifiers; return None for None or blank values."""
    if value is None:
        return None
    normalized = canonical_identifier(value)
    return normalized or None


def register_guid_converter(conn) -> None:
    """Attach the lowercase SQL_GUID converter to a pyodbc connection if supported."""
    if hasattr(conn, "add_output_converter") and hasattr(pyodbc, "SQL_GUID"):
        conn.add_output_converter(pyodbc.SQL_GUID, guid_output_converter)


def normalize_driver(connection_string: str) -> str:
    """Ensure an ODBC driver prefix is present when omitted."""
    if "DRIVER=" not in connection_string.upper():
        return "DRIVER={ODBC Driver 18 for SQL Server};" + connection_string
    return connection_string


def connect_sql(
    connection_string: str,
    *,
    timeout: int = 30,
    autocommit: bool = False,
):
    """Open a pyodbc connection with canonical lowercase UNIQUEIDENTIFIER decoding."""
    conn = pyodbc.connect(
        normalize_driver(connection_string),
        timeout=timeout,
        autocommit=autocommit,
    )
    register_guid_converter(conn)
    return conn
