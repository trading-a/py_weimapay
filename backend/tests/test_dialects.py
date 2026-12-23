from __future__ import annotations

from sqlalchemy.dialects.mysql import dialect as mysql_dialect
from sqlalchemy.dialects.postgresql import dialect as postgresql_dialect
from sqlalchemy.schema import CreateIndex, CreateTable

from app.models import ControlBase, GatewayBase


def _compile_schema(dialect):
    statements = []
    for metadata in (ControlBase.metadata, GatewayBase.metadata):
        for table in metadata.sorted_tables:
            statements.append(str(CreateTable(table).compile(dialect=dialect)))
            for index in sorted(table.indexes, key=lambda item: item.name or ""):
                statements.append(str(CreateIndex(index).compile(dialect=dialect)))
    return "\n".join(statements)


def test_schema_compiles_for_mysql_57_and_postgresql():
    mysql = mysql_dialect()
    mysql.server_version_info = (5, 7, 44)
    mysql_sql = _compile_schema(mysql)
    assert "CREATE TABLE ctl_users" in mysql_sql
    assert "CREATE TABLE pay_payments" in mysql_sql
    assert "JSON" not in mysql_sql
    assert "timestamptz" not in mysql_sql.lower()

    postgres_sql = _compile_schema(postgresql_dialect())
    assert "CREATE TABLE ctl_users" in postgres_sql
    assert "CREATE TABLE pay_payments" in postgres_sql
    assert "TIMESTAMP WITHOUT TIME ZONE" in postgres_sql
    assert "JSONB" not in postgres_sql

