"""Material facts are frozen locally; live refresh requires a configured adapter."""
from ..integrations import unavailable
from .models import WorkshopCommand

def refresh(task, operation_id, owner_keys):
    if WorkshopCommand.objects.filter(ledger_id=task.ledger_id, operation_id=operation_id).exists():
        return
    if owner_keys:
        unavailable()
