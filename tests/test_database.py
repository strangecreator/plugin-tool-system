import json
import sqlite3
from pathlib import Path

import pytest

from plugin_tool_system.registry import Registry
from plugin_tool_system.contracts import ToolContext


def query(registry: Registry, context: ToolContext, sql: str) -> dict:
    return registry.execute("sql_query", json.dumps({"query": sql}), context)


def test_sample_aggregate(registry: Registry, context: ToolContext) -> None:
    result = query(registry, context, "SELECT SUM(price * stock) AS inventory_value FROM products")
    assert result["data"] == {"columns": ["inventory_value"], "rows": [[8400.0]], "row_count": 1, "truncated": False, "database": "demo"}


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM products",
        "UPDATE products SET price = 0",
        "DROP TABLE products",
        "INSERT INTO products VALUES ('a','b',1,1)",
        "ATTACH DATABASE '/tmp/agent-test.sqlite' AS other",
        "PRAGMA writable_schema=ON",
        "SELECT load_extension('attack')",
        "SELECT randomblob(1000000000)",
        "SELECT * FROM products; DELETE FROM products",
        "WITH x AS (SELECT 1) DELETE FROM products",
        "SELECT * FROM missing",
        "BEGIN",
        "VACUUM",
    ],
)
def test_sql_restrictions(registry: Registry, context: ToolContext, sql: str) -> None:
    result = query(registry, context, sql)
    assert result["ok"] is False
    assert result["error"]["code"] == "sql_error"
    assert query(registry, context, "SELECT COUNT(*) FROM products")["data"]["rows"] == [[4]]


def test_existing_database_stays_read_only(registry: Registry, context: ToolContext, tmp_path: Path) -> None:
    path = tmp_path / "data #?.sqlite"
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE example(value TEXT)")
        connection.execute("INSERT INTO example VALUES ('original')")

    context.settings.database_path = path
    assert query(registry, context, "SELECT value FROM example")["data"]["rows"] == [["original"]]
    assert query(registry, context, "DELETE FROM example")["ok"] is False
    with sqlite3.connect(path) as connection:
        assert connection.execute("SELECT value FROM example").fetchall() == [("original",)]


def test_missing_database(registry: Registry, context: ToolContext, tmp_path: Path) -> None:
    context.settings.database_path = tmp_path / "missing.sqlite"
    assert query(registry, context, "SELECT 1")["error"]["code"] == "database_missing"
    assert not context.settings.database_path.exists()


def test_result_limit_and_blob(registry: Registry, context: ToolContext) -> None:
    sql = "WITH RECURSIVE seq(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM seq WHERE x<120) SELECT x FROM seq"
    result = query(registry, context, sql)
    assert result["data"]["row_count"] == 100
    assert result["data"]["truncated"] is True
    assert query(registry, context, "SELECT X'ABCD'")["data"]["rows"] == [["abcd"]]


def test_recursive_query_budget(registry: Registry, context: ToolContext) -> None:
    sql = "WITH RECURSIVE seq(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM seq) SELECT SUM(x) FROM seq"
    assert query(registry, context, sql)["error"]["code"] == "sql_error"
