"""The final prototype axis, projected independently of legacy operation rows."""
from decimal import Decimal
from ..assembly.models import AssemblySheet
from ..assembly.services import detail as sheet_detail
from ..shared.serializers import record, wire
from .models import TaskArchive, TaskTechnicalState
from .closeout_projection import project as closeout_project
from .archive_checks import evaluate
from .flow_preparation import target_capabilities, execution_item, purchase_facts, purchase_history
from .flow_progress import product_completion, task_completion, percent as completion_percent
from .flow_timeline import timeline
from .node_activity import project as node_activity_project
from .flow_assembly import projection as assembly_projection
from .flow_materials import material_executions
from .flow_registration_records import preparation_records
from .flow_nodes import DEFINITIONS
from .node_records import chat_records
from ..warehouse_sync.reservations.projection import task_facts

ZERO = Decimal(0)
ONE = Decimal(1)


def _assembly_requirement(summary):
    return {key: value for key, value in summary.items() if key != 'ratio'}


def build(task, legacy, ctx, node_records, *, preparation_scope=None, prepared_products=None):
    from ..access.reserve_scope import product_ids
    allowed = product_ids(ctx, task)
    from .execution_modes import is_direct, nodes_for
    from .execution_detail import _capabilities, _person
    from .receipts import receipt_summary, product_received
    receipts = receipt_summary(task, ctx.user_id, visible_product_ids=allowed)
    reviews = sorted(task.reviews.all(), key=lambda row: row.round_no)
    latest = reviews[-1] if reviews else None
    show_approval = not task.received_at or bool(reviews) or task.status == "pool"
    products, completions, displayed_completions = [], [], []
    product_rows = prepared_products if prepared_products is not None else task.products.select_related("item").order_by("line_no")
    from ..master_tasks.services import projections
    master_progress = projections(product_rows)
    for product in product_rows:
        if allowed is not None and product.pk not in allowed:
            continue
        completion = product_completion(product)
        completions.append(completion)
        if preparation_scope is not None and product.pk != preparation_scope[0]:
            continue
        displayed_completions.append(completion)
        if is_direct(product):
            products.append({"id": str(product.pk), "executionMode": product.execution_mode, "code": product.item_code,
                "name": product.item_name, "model": product.model, "unit": product.unit, "quantity": str(product.quantity),
                "received": product_received(product), "requiredDate": product.required_date, **completion["directPurchase"]})
            continue
        technical = {row.split_key: row for row in TaskTechnicalState.objects.filter(task_product=product)}
        children = completion["children"]
        execution_targets = []
        if children:
            for child in children:
                preparation = completion['preparations'][child.split_key]
                ratio = preparation['kitRatio']
                flag = technical.get(child.split_key)
                item = execution_item(child)
                assembly = completion['assemblyTargets'][child.split_key]
                execution_targets.append({"key": child.split_key, "name": child.name, "code": child.item_code, "model": child.model, "unit": child.unit, "quantity": str(child.required_quantity), "drawing": flag.drawing if flag else None, "bom": flag.bom if flag else None, "preparationPercent": completion_percent(ratio), "purchaseFacts": {action: purchase_facts(product, child.split_key, action) for action in ["finished", "parts"]}, "assemblyPercent": assembly['percent'], "assemblyRequirement": _assembly_requirement(assembly), **target_capabilities(product, child.split_key, child.required_quantity, item, target=child)})
                execution_targets[-1]['materialProgressPercent'] = completion_percent(preparation['progressRatio'])
                execution_targets[-1]['plannedKitPercent'] = completion_percent(preparation['plannedKitRatio'])
        flags = technical.get("")
        products.append({"id": str(product.pk), "executionMode": product.execution_mode, "code": product.item_code, "name": product.item_name, "model": product.model, "unit": product.unit, "quantity": str(product.quantity), "received": product_received(product), "drawing": flags.drawing if flags else None, "bom": flags.bom if flags else None, "executionTargets": execution_targets, "preparationPercent": completion_percent(completion['actualKit']), "assemblyPercent": completion['assembly']['percent'], "assemblyRequirement": _assembly_requirement(completion['assembly']), "purchaseFacts": {action: purchase_facts(product, "", action) for action in ["finished", "parts"]}, **target_capabilities(product, item=product.item)})
        products[-1]['materialProgressPercent'] = completion_percent(completion['materialProgress'])
        products[-1]['plannedKitPercent'] = completion_percent(completion['plannedKit'])
        products[-1]['productionMaster'] = master_progress.get(str(product.pk))
    checks = evaluate(task)
    archive = TaskArchive.objects.filter(task=task).first()
    percentages = {key: completion_percent(ratio) for key, ratio in task_completion(task, products=completions, checks=checks).items()}
    axis = []
    product_completions = [row for row in completions if row.get("executionMode") != "direct_purchase"]
    for node_id, label in nodes_for(task):
        if node_id == "intake_approval" and not show_approval:
            continue
        skipped = (is_direct(task) and node_id in {'purchase', 'assembly'} or
                   node_id == 'assembly' and bool(product_completions) and all(row['assembly']['skipped'] for row in product_completions))
        percent = 0 if skipped else percentages[node_id]
        status = "skipped" if skipped else "completed" if percent >= 100 else "processing" if percent > 0 else "pending" if task.received_at or node_id in {"pending", "intake_approval"} else "not_reached"
        date = receipts["completedAt"] if node_id == "pending" else latest.reviewed_at if node_id == "intake_approval" and latest else archive.archived_at if node_id == "archive" and archive else task.delivered_at if node_id == "shipping" else None
        schedule = timeline(task, node_id, percent, skipped=skipped)
        date = schedule.pop("completedDate", None) or date
        axis.append({"id":node_id,"label":label,"status":status,"percent":percent,"display":True,"date":date,"capabilities":_capabilities(ctx,task,node_id), **schedule})
        if skipped:
            axis[-1]['capabilities']['canEdit'] = False
            axis[-1]['skipped'] = True
        if node_id == 'purchase':
            axis[-1]['actualKitPercent'] = completion_percent(
                sum((row['actualKit'] for row in product_completions), ZERO)/len(product_completions) if product_completions else ZERO)
            axis[-1]['materialProgressPercent'] = completion_percent(
                sum((row['materialProgress'] for row in product_completions), ZERO)/len(product_completions) if product_completions else ZERO)
            axis[-1]['plannedKitPercent'] = completion_percent(
                sum((row['plannedKit'] for row in product_completions), ZERO)/len(product_completions) if product_completions else ZERO)
    if preparation_scope is not None:
        product_id, split_key = preparation_scope
        prepared = products[0]
        prepared['executionTargets'] = [row for row in prepared['executionTargets'] if row['key'] == split_key]
        prepared['nodePercents'] = {key: completion_percent(value)
                                    for key, value in displayed_completions[0]["ratios"].items()}
        return wire({
            'taskVersion': str(task.row_version),
            'products': [prepared],
            'nodes': axis,
            'preparations': preparation_records(task, node_records, lambda user_id: _person(ctx, user_id),
                                                scope=preparation_scope),
            'materialExecutions': material_executions(task, scope=preparation_scope),
            **task_facts(task, scope=(product_id, split_key), visible_product_ids=allowed),
        })
    closeout = closeout_project(task, ctx)
    node_activity = node_activity_project(task, ctx, closeout)
    from ..assembly.queries import readable_sheets
    result = wire({"executionMode": task.execution_mode, **task_facts(task, visible_product_ids=allowed), "taskVersion": str(task.row_version), "receiptSummary":receipts, "nodes":axis,"products":products,"showApproval":show_approval,"purchaseHistory":purchase_history(task,ctx),"materialExecutions":material_executions(task),"archive":{**record(archive), "archivedByName":_person(ctx,archive.archived_by_user_id)} if archive else None,"activity":node_activity,"assemblySheets":[sheet_detail(sheet) for sheet in readable_sheets(ctx).filter(task=task).select_related("group").prefetch_related("lines").order_by("created_at")],"assemblyExecutions":assembly_projection(task,ctx),"intakeReviews":[{**record(row),"reviewerName":_person(ctx,row.reviewer_user_id)} for row in reviews],"closeout":closeout,"preparations":preparation_records(task,node_records,lambda user_id:_person(ctx,user_id))})

    for product, completion in zip(result["products"], completions):
        product["nodePercents"] = {key: completion_percent(value) for key, value in completion["ratios"].items()}
    result['purchaseCapabilities'] = _capabilities(ctx, task, 'contract')
    if allowed is not None:
        ids = {str(pk) for pk in allowed}
        result['preparations'] = [row for row in result['preparations'] if row.get('taskProductId') in ids]
        result['materialExecutions'] = [row for row in result['materialExecutions'] if row.get('taskProductId') in ids]
        result['assemblyExecutions'] = [row for row in result['assemblyExecutions'] if row.get('productId') in ids]
        if len(allowed) != task.products.count():
            result['intakeReviews'] = []
            result['archive'] = None
    # Node IDs are dictionary identities, not field names to camel-case.
    result["records"] = {
        node_id: chat_records(node_records.get(node_id, []))
        for node_id, _label in nodes_for(task)
    }
    return result
