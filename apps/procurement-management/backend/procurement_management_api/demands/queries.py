from ..access.reserve_scope import own_products, scoped_demands
from ..shared.serializers import record
from ..shared.reading import read_rows


def source_attachments(doc):
    from ..attachments.models import Attachment
    return read_rows(doc, "attachments", Attachment.objects.filter(
        links__object_type="demand", links__object_id=doc.pk).order_by("id"))


def demand_detail(doc, ctx):
    result = record(doc)
    result["lines"] = [record(x) for x in read_rows(doc, "lines", doc.lines.order_by("line_no"))]
    result["attachments"] = [dict(id=x.pk, filename=x.filename, contentType=x.content_type, size=x.size)
                             for x in source_attachments(doc)]
    result["taskIds"] = [
        str(x.task_id) for x in doc.task_links.all()
    ]
    from .models import DemandDocument
    if not ctx.can_view_all_reserves and (doc.kind == "stock" or DemandDocument.objects.filter(
            scoped_demands(), pk=doc.pk).exists()):
        from ..tasks.models import TaskProductSource
        allowed = set(TaskProductSource.objects.filter(document=doc,
            task_product__in=own_products(ctx)).values_list('demand_line_id', flat=True))
        ids = {str(pk) for pk in allowed}
        total = len(result["lines"])
        result['lines'] = [row for row in result['lines'] if row['id'] in ids]
        # Raw source evidence and whole-document files may contain sibling lines.
        from ..access.reserve_scope import hidden_products
        if len(result['lines']) != total or doc.task_links.filter(
                task_id__in=hidden_products(ctx).values("task_id")).exists():
            result['sourceSnapshot'] = {}
            result['detailTemplateSnapshot'] = {}
            result['attachments'] = []
        from ..access.permissions import visible_tasks
        visible = {str(pk) for pk in visible_tasks(ctx).filter(pk__in=result['taskIds']).values_list('pk', flat=True)}
        result['taskIds'] = [pk for pk in result['taskIds'] if pk in visible]
    return result
