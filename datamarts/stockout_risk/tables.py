from lakehouse.silver import TableSpecs

_STORE = "store_id STRING COMMENT 'M5 store id, for example CA_1'"
_ITEM = "item_id STRING COMMENT 'M5 item id, for example FOODS_3_090'"
_SIMULATED = "data_source STRING COMMENT 'Always SIMULATED: this row is not real M5 data'"

# Overwritten, not merged. Columns copied from INVENTORY_SCHEMA and PURCHASE_ORDER_SCHEMA in
# simulation.py, which carry no comments; change both together.
TABLES: TableSpecs = {
    "sim_inventory_daily": (
        "SIMULATED daily inventory per store and item from an (s, S) policy; not real data",
        [
            _STORE,
            _ITEM,
            "inventory_date DATE COMMENT 'Simulated day'",
            "opening_units INT COMMENT 'Simulated units on hand at the start of the day'",
            "received_units INT COMMENT 'Simulated units received from purchase orders'",
            "sold_units INT COMMENT 'Units sold: the lower of demand and stock (simulated)'",
            "lost_sales_units INT COMMENT 'Simulated demand not served because stock ran out'",
            "closing_units INT COMMENT 'Simulated units on hand at the end of the day'",
            _SIMULATED,
        ],
    ),
    "sim_purchase_orders": (
        "SIMULATED purchase orders placed by the (s, S) policy; not real data",
        [
            "po_id STRING COMMENT 'Simulated purchase order id'",
            _STORE,
            _ITEM,
            "order_date DATE COMMENT 'Day the simulated order was placed'",
            "qty_ordered INT COMMENT 'Simulated units ordered'",
            "expected_arrival_date DATE COMMENT 'Order date plus the simulated lead time'",
            "actual_arrival_date DATE COMMENT 'Simulated arrival day, later when delayed'",
            "is_delayed BOOLEAN COMMENT 'TRUE when the simulated order arrived late'",
            _SIMULATED,
        ],
    ),
}
