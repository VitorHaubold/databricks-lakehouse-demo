from collections.abc import Callable

from datamarts.stockout_risk.declared import CONTRACT, DECLARED
from datamarts.stockout_risk.dq import dq_checks
from datamarts.stockout_risk.simulation import (
    INVENTORY_SCHEMA,
    PURCHASE_ORDER_SCHEMA,
    SimParams,
    simulate_inventory,
    simulate_purchase_orders,
)
from datamarts.stockout_risk.tables import TABLES
from datamarts.stockout_risk.tasks import simulate_inventory_task
from lakehouse.runtime import TaskContext

TASKS: dict[str, Callable[[TaskContext], int]] = {
    "simulate_inventory": simulate_inventory_task,
}

# Tasks that need every package's declarations, which only `lakehouse.tasks` has.
CHECK_TASKS: dict[str, Callable[..., int]] = {"dq_checks": dq_checks}

__all__ = [
    "CHECK_TASKS",
    "CONTRACT",
    "DECLARED",
    "INVENTORY_SCHEMA",
    "PURCHASE_ORDER_SCHEMA",
    "TABLES",
    "TASKS",
    "SimParams",
    "dq_checks",
    "simulate_inventory",
    "simulate_purchase_orders",
]
