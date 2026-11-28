from stockout_radar.bronze import M5_SOURCES, SOURCES, stream_to_bronze
from stockout_radar.tasks.context import TaskContext
from stockout_radar.tasks.runs import tracked


def _stream(ctx: TaskContext, source_name: str) -> int:
    return stream_to_bronze(
        ctx.spark,
        SOURCES[source_name],
        ctx.names,
        autoloader=ctx.autoloader,
        landing_root=ctx.landing_root,
        checkpoint_root=ctx.checkpoint_root,
    )


def bronze_m5(ctx: TaskContext) -> int:
    """Load new M5 files into the four bronze tables; return the rows read."""
    return tracked(ctx, "bronze_m5", lambda: sum(_stream(ctx, name) for name in M5_SOURCES))


def bronze_weather(ctx: TaskContext) -> int:
    """Load new Open-Meteo files into bronze; return the rows read (one per file)."""
    return tracked(ctx, "bronze_weather", lambda: _stream(ctx, "open_meteo_daily"))
