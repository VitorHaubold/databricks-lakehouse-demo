import logging
import re

from pyspark.errors import PySparkException
from pyspark.sql import SparkSession

from lakehouse.context.graph import Edge, Graph, build_graph
from lakehouse.quality import ensure_ops_tables
from lakehouse.runtime import TaskContext, tracked
from lakehouse.validate import RULES

log = logging.getLogger(__name__)

NODES = "id STRING, kind STRING, name STRING, attrs MAP<STRING, STRING>"
EDGES = "src STRING, dst STRING, kind STRING"
RULE_ROWS = "id STRING, topic STRING, text STRING, fix STRING"
LINEAGE_DAYS = 30


def _lineage_reads(spark: SparkSession, catalog: str, graph: Graph) -> list[Edge]:
    """`READS` edges from Unity Catalog lineage: for each table a step writes, the tables of this
    catalog that were read to fill it in the last 30 days. Empty when the task cannot read the
    system table (Free Edition, or no grant), so the parsed edges are all there is."""
    if not re.fullmatch(r"\w+", catalog):
        return []
    try:
        rows = spark.sql(
            "SELECT DISTINCT source_table_full_name AS src, target_table_full_name AS dst "
            "FROM system.access.table_lineage "
            f"WHERE source_table_catalog = '{catalog}' AND target_table_catalog = '{catalog}' "
            f"AND event_time >= current_timestamp() - INTERVAL {LINEAGE_DAYS} DAYS"
        ).collect()
    except PySparkException as error:
        log.warning("Lineage is not used: %s", str(error).splitlines()[0])
        return []
    ids = {n.id for n in graph.nodes}
    writers = {e.dst: e.src for e in graph.edges if e.kind == "WRITES"}
    edges = []
    for row in rows:
        src, dst = (f"table:{'.'.join(r.split('.')[1:])}" for r in (row["src"], row["dst"]))
        if src in ids and dst in writers and src != dst:
            edges.append(Edge(writers[dst], src, "READS"))
    return edges


def _write(ctx: TaskContext, files: dict[str, str], version: str) -> int:
    spark, names = ctx.spark, ctx.names
    graph = build_graph(files)
    lineage = _lineage_reads(spark, names.catalog, graph)
    edges = sorted({*graph.edges, *lineage}, key=lambda e: (e.kind, e.src, e.dst))
    ensure_ops_tables(spark, names)
    tables = (
        ("context_nodes", NODES, [(n.id, n.kind, n.name, n.attrs) for n in graph.nodes]),
        ("context_edges", EDGES, [(e.src, e.dst, e.kind) for e in edges]),
        (
            "context_rules",
            RULE_ROWS,
            [(r.id, r.topic, r.text, r.fix) for r in RULES]
            + [("min_version", "platform", version, "")],
        ),
    )
    for table, schema, rows in tables:
        frame = spark.createDataFrame(rows, schema)
        frame.write.format("delta").mode("overwrite").saveAsTable(names.table("ops", table))
    return sum(len(rows) for _, _, rows in tables)


def context_graph(ctx: TaskContext, files: dict[str, str], version: str) -> int:
    """Rewrite `ops.context_nodes`, `ops.context_edges` and `ops.context_rules` from the job
    files (`lakehouse.validate.read_job_files`): the graph, the rules, and `version` as the
    `min_version` row. Returns the rows written."""
    return tracked(ctx, "context_graph", lambda: _write(ctx, files, version))
