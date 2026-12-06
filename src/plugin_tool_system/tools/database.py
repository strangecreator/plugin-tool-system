"""Read-only SQLite queries with execution and result limits."""

import time
import sqlite3
from typing import Any

from pydantic import Field

from plugin_tool_system.errors import ToolError
from plugin_tool_system.contracts import Arguments, ToolContext, FunctionTool

SAMPLE_PRODUCTS = [("Laptop", "electronics", 1200.0, 5), ("Keyboard", "electronics", 80.0, 20), ("Notebook", "stationery", 4.0, 100), ("Pen", "stationery", 2.0, 200)]
ALLOWED_FUNCTIONS = {
    "abs",
    "avg",
    "count",
    "max",
    "min",
    "sum",
    "total",
    "round",
    "coalesce",
    "ifnull",
    "nullif",
    "iif",
    "lower",
    "upper",
    "length",
    "substr",
    "substring",
    "trim",
    "ltrim",
    "rtrim",
    "replace",
    "instr",
    "like",
    "glob",
    "date",
    "datetime",
    "strftime",
    "julianday",
    "unixepoch",
    "typeof",
    "group_concat",
}


class SQLArguments(Arguments):
    query: str = Field(min_length=1, max_length=4000, description="One read-only SQLite SELECT or WITH query. Use sqlite_master to inspect tables.")


def _authorize(action: int, arg1: str | None, arg2: str | None, database: str | None, source: str | None) -> int:
    if action in {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_RECURSIVE}:
        return sqlite3.SQLITE_OK

    if action == sqlite3.SQLITE_FUNCTION and (arg2 or "").lower() in ALLOWED_FUNCTIONS:
        return sqlite3.SQLITE_OK

    return sqlite3.SQLITE_DENY


def query_database(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    path = context.settings.database_path
    if path is not None and not path.is_file():
        raise ToolError("database_missing", "DATABASE_PATH must point to an existing SQLite file.")

    try:
        connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro" if path else ":memory:", uri=path is not None, timeout=1)
        try:
            if path is None:
                connection.execute("CREATE TABLE products (name TEXT, category TEXT, price REAL, stock INTEGER)")
                connection.executemany("INSERT INTO products VALUES (?, ?, ?, ?)", SAMPLE_PRODUCTS)

            connection.execute("PRAGMA query_only = ON")
            connection.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 32_000)
            connection.setlimit(sqlite3.SQLITE_LIMIT_SQL_LENGTH, 4000)
            connection.setlimit(sqlite3.SQLITE_LIMIT_COLUMN, 50)
            connection.setlimit(sqlite3.SQLITE_LIMIT_EXPR_DEPTH, 32)
            connection.setlimit(sqlite3.SQLITE_LIMIT_COMPOUND_SELECT, 10)
            connection.set_authorizer(_authorize)
            deadline, ticks = time.monotonic() + 1.0, 0

            def progress() -> int:
                nonlocal ticks
                ticks += 1
                return int(ticks >= 100 or time.monotonic() >= deadline)

            connection.set_progress_handler(progress, 1000)
            cursor = connection.execute(str(arguments["query"]))
            rows = cursor.fetchmany(101)
            columns = [column[0] for column in cursor.description or []]
            values = [[cell.hex() if isinstance(cell, bytes) else cell for cell in row] for row in rows[:100]]
            return {"columns": columns, "rows": values, "row_count": len(values), "truncated": len(rows) > 100, "database": "configured" if path else "demo"}
        finally:
            connection.close()
    except sqlite3.Error as exc:
        raise ToolError("sql_error", "Use one read-only SELECT/WITH query with permitted functions and within the query budget. Check table and column names.") from exc


def sql_tool() -> FunctionTool:
    return FunctionTool(
        "sql_query",
        "Query a read-only SQLite database. Default demo table: products(name TEXT, category TEXT, price REAL, stock INTEGER). "
        "Inspect sqlite_master for the configured database schema. Returns at most 100 rows.",
        SQLArguments,
        query_database,
    )
