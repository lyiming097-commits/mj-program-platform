from ..shared.errors import require, DomainError
from .models import Attachment
from .permissions import target


def object_attachments(ctx, kind, pk):
    target(ctx, kind, pk)
    return Attachment.objects.filter(links__object_type=kind, links__object_id=pk)


def readable_attachment(ctx, pk):
    # A submitted voucher can reuse a draft file. Authorise a real object link;
    # the older draft link must not prevent finance from reading payment evidence.
    row = Attachment.objects.filter(pk=pk).first()
    require(row, "附件不存在或无权访问", code="NOT_FOUND", status=404)
    for link in row.links.all():
        try:
            obj = target(ctx, link.object_type, link.object_id)
        except DomainError as error:
            if error.status not in (403, 404):
                raise
            continue
        if obj.ledger_id == row.ledger_id:
            return row
    require(False, "附件不存在或无权访问", code="NOT_FOUND", status=404)
