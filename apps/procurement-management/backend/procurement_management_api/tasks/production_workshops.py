"""Workshop scopes use execution facts, then the active task-sheet destination."""
def workshop_source(order, output, tasks, completed, dispatch=None):
    from ..workshops.production_sheets.selection import selection_reason
    reason = selection_reason(order, executed=bool(tasks), claimed=bool(dispatch and dispatch.get('active')),
        completed=bool(output.manual_completed_quantity or output.completed_quantity or output.qualified_quantity))
    actual = list(dict.fromkeys(row.workshop.code for row in tasks))
    target = dispatch.get('workshopCode') if dispatch and dispatch.get('active') else None
    codes = actual or ([target] if target else [])
    return {'productionLineId': str(output.pk), 'productionOrderId': str(order.pk),
            'productionNumber': order.number,
            'itemId': str(output.item_id) if output.item_id else None,
            'itemCode': output.item_code, 'itemName': output.item_name, 'unit': output.unit,
            'quantity': str(output.quantity), 'completedQuantity': str(completed),
            'status': order.status,
            'canBatchHandle': not reason, 'batchHandlingReason': reason,
            'workshopCodes': codes, 'workshopBasis': 'actual' if actual else 'dispatch' if target else 'unassigned',
            'dispatch': dispatch}
