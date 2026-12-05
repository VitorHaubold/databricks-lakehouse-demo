"""The call log of the context App: one `ops.context_calls` row per tool call.

A row holds who called (the App proxy's `x-forwarded-email` header), which tool, the ids of the
rules that failed (`validate` only) and whether the call ended in an error. It never holds the
arguments or the answer. Every value that reaches SQL is matched against a pattern first, and a
failure to write only logs a warning, so the log can never fail or slow a tool call.
"""

import logging
import re
from collections.abc import Awaitable, Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from lakehouse.config import ops_names
from lakehouse.context import answers

log = logging.getLogger(__name__)

Query = Callable[[str], list[dict]]
Record = Callable[[str, str, list[str], bool], None]  # email, tool, failed rule ids, ok

TOOL = re.compile(r"[a-z][a-z_]{0,39}")
RULE = re.compile(r"[a-z][a-z_.]{0,59}")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,255}")
EMAIL_HEADER = "x-forwarded-email"


def insert_sql(domain: str, email: str, tool: str, rule_ids: list[str], ok: bool) -> str:
    """The INSERT of one call. A value that does not match its pattern is replaced by an empty
    text (a tool name by `unknown`) and a rule id that does not match is dropped."""
    ids = ",".join(i for i in rule_ids if RULE.fullmatch(i))
    values = (
        email if EMAIL.fullmatch(email) else "",
        tool if TOOL.fullmatch(tool) else "unknown",
        ids,
    )
    return (
        f"INSERT INTO {ops_names('staging', domain).table('context_calls')} "
        "(called_ts, user_email, tool, rule_ids, ok) "
        f"VALUES (current_timestamp(), '{values[0]}', '{values[1]}', '{values[2]}', "
        f"{'true' if ok else 'false'})"
    )


def recorder(query: Query, domain: str) -> Record:
    """A `Record` that writes each call to `ops.context_calls` on one background thread, so a
    warehouse that is still starting never delays an answer, and a failed write is a warning."""
    pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="context-calls")

    def insert(email: str, tool: str, rule_ids: list[str], ok: bool) -> None:
        try:
            query(insert_sql(domain, email, tool, rule_ids, ok))
        except Exception as error:
            reason = str(error).splitlines()[0] if str(error) else type(error).__name__
            log.warning("A tool call was not logged: %s", reason[:200])

    def record(email: str, tool: str, rule_ids: list[str], ok: bool) -> None:
        pool.submit(insert, email, tool, rule_ids, ok)

    return record


def _is_error(result: Any) -> bool:
    if isinstance(result, dict):
        return bool(result.get("isError"))
    return bool(getattr(result, "is_error", False))


def _failed_rules(tool: str, arguments: Any, domain: str) -> list[str]:
    """The rule ids `validate` reports for the files it was given; the files are read to find
    them and are never stored."""
    files = arguments.get("files") if isinstance(arguments, dict) else None
    if tool != "validate" or not isinstance(files, dict):
        return []
    if not all(isinstance(k, str) and isinstance(v, str) for k, v in files.items()):
        return []
    return answers.failed_rule_ids(files, domain)


def _log_call(record: Record, domain: str, ctx: Any, ok: bool) -> None:
    try:
        params = ctx.params or {}
        tool = str(params.get("name", ""))
        headers = getattr(ctx.request, "headers", None)
        email = str(headers.get(EMAIL_HEADER, "")) if headers is not None else ""
        record(email, tool, _failed_rules(tool, params.get("arguments"), domain), ok)
    except Exception as error:
        log.warning("A tool call was not logged: %s", type(error).__name__)


def middleware(
    record: Record, domain: str
) -> Callable[[Any, Callable[[Any], Awaitable[Any]]], Awaitable[Any]]:
    """Server middleware that calls `record` after every `tools/call`, whether it answered, ended
    in an error result or raised."""

    async def log_tool_call(ctx: Any, call_next: Callable[[Any], Awaitable[Any]]) -> Any:
        if ctx.method != "tools/call":
            return await call_next(ctx)
        ok = False
        try:
            result = await call_next(ctx)
            ok = not _is_error(result)
            return result
        finally:
            _log_call(record, domain, ctx, ok)

    return log_tool_call
