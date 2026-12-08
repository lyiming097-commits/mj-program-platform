"""Settlement changes update linked task plans in the caller's transaction."""


def sync(ctx, obj, *, entered=()):
    from ..tasks.flow_timing_events import sync_related
    sync_related(ctx, obj, entered=entered)
