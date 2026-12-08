"""Node-specific business history; never infer events from a progress percentage."""
from .events import Events, sort_key
from .local import local_events
from .settlement import settlement_events
from .warehouse import warehouse_events

def project(task, ctx, closeout):
    events = Events(ctx)
    local_events(task, ctx, closeout, events)
    settlement_events(task, closeout, events)
    warehouse_events(task, events, ctx=ctx)
    return sorted(events.rows, key=sort_key, reverse=True)
