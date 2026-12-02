import time
from collections.abc import Callable

from databricks.sdk import WorkspaceClient

POLL_SECONDS = 2
GIVE_UP_SECONDS = 180
ROW_LIMIT = 10000


class NoLogin(Exception):
    """No Databricks login works: the profile is missing, expired or has no warehouse."""


class QueryError(Exception):
    """A statement failed; the message is Databricks' own."""


def connect(profile: str | None = None, warehouse_id: str | None = None) -> Callable[[str], list]:
    """A function that runs one SQL statement as the engineer and returns its rows as dicts of
    text (a NULL is None). `profile` is a Databricks CLI profile (None: the default one);
    `warehouse_id` is the SQL warehouse (None: the workspace's only warehouse). Raises
    `NoLogin` when the login does not work or the warehouse cannot be chosen."""
    try:
        client = WorkspaceClient(profile=profile) if profile else WorkspaceClient()
        client.current_user.me()
        warehouse = warehouse_id or _only_warehouse(client)
    except NoLogin:
        raise
    except Exception as error:
        raise NoLogin(str(error).splitlines()[0] if str(error) else type(error).__name__) from error

    def query(sql: str) -> list[dict]:
        response = client.statement_execution.execute_statement(
            statement=sql, warehouse_id=warehouse, wait_timeout="30s", row_limit=ROW_LIMIT
        )
        deadline = time.monotonic() + GIVE_UP_SECONDS
        while response.status.state.value in ("PENDING", "RUNNING") and time.monotonic() < deadline:
            time.sleep(POLL_SECONDS)
            response = client.statement_execution.get_statement(response.statement_id)
        if response.status.state.value != "SUCCEEDED":
            error = response.status.error
            raise QueryError(error.message if error and error.message else "the query did not end")
        names = [column.name for column in response.manifest.schema.columns]
        rows = response.result.data_array if response.result else None
        return [dict(zip(names, row, strict=True)) for row in rows or []]

    return query


def _only_warehouse(client) -> str:
    warehouses = list(client.warehouses.list())
    if len(warehouses) != 1:
        raise NoLogin(
            f"found {len(warehouses)} SQL warehouses; set DATABRICKS_WAREHOUSE_ID to the one to use"
        )
    return warehouses[0].id
