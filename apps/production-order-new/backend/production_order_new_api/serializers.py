from decimal import Decimal
from pathlib import Path

from django.utils import timezone

from .models import WorkflowRecord


def _iso(value):
    return value.isoformat() if value else ""


def _money(value):
    return float(value or 0)


def _quantity(value):
    value = Decimal(value or 0)
    return int(value) if value == value.to_integral_value() else float(value)


def _product_code(custom_requirements):
    """Read a product/catalog code across the order payload generations."""
    if not isinstance(custom_requirements, dict):
        return ""
    sources = [custom_requirements]
    for key in ("catalogSnapshot", "crmSolutionProduct", "crmProjectProduct", "crmProduct"):
        value = custom_requirements.get(key)
        if isinstance(value, dict):
            sources.append(value)
    for source in sources:
        for key in ("productCode", "kingdeeCode", "kingdee", "code", "itemCode"):
            value = str(source.get(key) or "").strip()
            if value:
                return value
    return ""


def _purchase_price_history_for_batches(batches, *, fallback_unit="", limit=20):
    """Return the latest recorded purchase prices for this product.

    Purchase prices live on execution batches because a single product can be
    bought in multiple batches from different suppliers.  Keep the history
    derived from those auditable records instead of duplicating a mutable
    ``latestPrice`` column on the order product.
    """
    rows = []
    batches = batches or []
    for batch in batches:
        if batch.step_id != "purchase" or batch.action != "purchase_order":
            continue
        detail = batch.detail if isinstance(batch.detail, dict) else {}
        raw_price = detail.get("unitPrice", detail.get("unit_price", detail.get("price")))
        try:
            price = Decimal(str(raw_price))
        except (TypeError, ValueError, ArithmeticError):
            continue
        if price < 0:
            continue
        rows.append({
            "batchId": batch.id,
            "supplier": batch.supplier or "",
            "unitPrice": _money(price),
            "unit": batch.unit or fallback_unit,
            "quantity": _quantity(batch.quantity),
            "purchaseOrderNo": str(detail.get("purchaseOrderNo") or ""),
            "purchaseKind": str(detail.get("purchaseKind") or "finished"),
            "purchasedAt": _iso(batch.actual_at or batch.created_at),
            "createdAt": _iso(batch.created_at),
        })
    rows.sort(key=lambda item: (item.get("purchasedAt") or item.get("createdAt") or "", item.get("batchId") or 0), reverse=True)
    return rows[: max(1, int(limit or 20))]


def _purchase_price_history(product, *, limit=20):
    try:
        batches = product.execution_batches.all()
    except AttributeError:
        batches = []
    return _purchase_price_history_for_batches(
        batches,
        fallback_unit=getattr(product, "unit", ""),
        limit=limit,
    )


def _purchase_price_summary(history):
    latest = history[0] if history else {}
    return {
        "latestPurchasePrice": latest.get("unitPrice") if latest else None,
        "latestPurchaseSupplier": latest.get("supplier", "") if latest else "",
        "latestPurchaseAt": latest.get("purchasedAt", "") if latest else "",
        "purchasePriceHistory": history,
    }


def serialize_split_item(item, *, include_financials=True):
    data = {
        "id": item.id,
        "splitNo": item.split_no,
        "category": item.category,
        "categoryLabel": item.get_category_display(),
        "subCategory": item.sub_category,
        "code": item.code,
        "name": item.name,
        "brand": item.brand,
        "source": item.source,
        "owner": item.owner,
        "quantity": _quantity(item.quantity),
        "unit": item.unit,
        "currentStep": item.current_step,
        "stepIndex": item.step_index,
        "processHours": item.process_hours,
        "drawings": item.drawings,
        "extra": item.extra,
    }
    # Keep the split item an auditable execution object.  The order detail
    # needs to show its own actions/history instead of inferring state from
    # the parent product's aggregate records.
    data["workflowRecords"] = [serialize_workflow_record(record) for record in item.workflow_records.all()]
    execution_batches = list(item.execution_batches.all())
    data["executionBatches"] = [serialize_execution_batch(batch) for batch in execution_batches]
    if include_financials:
        data.update(_purchase_price_summary(_purchase_price_history_for_batches(execution_batches, fallback_unit=item.unit)))
    return data


def serialize_workflow_stage(stage):
    return {
        "id": stage.id,
        "productNo": stage.product_id or "",
        "stepId": stage.step_id,
        "stepLabel": stage.get_step_id_display(),
        "sequence": stage.sequence,
        "status": stage.status,
        "statusLabel": stage.get_status_display(),
        "ownerId": stage.owner_id,
        "owner": stage.owner,
        "plannedDate": _iso(stage.planned_date),
        "startedAt": _iso(stage.started_at),
        "completedAt": _iso(stage.completed_at),
        "completedQuantity": _quantity(stage.completed_quantity),
        "conclusion": stage.conclusion,
        "detail": stage.detail,
        "approvalNote": stage.approval_note,
    }


def serialize_workflow_record(record):
    return {
        "id": record.id,
        "productNo": record.product_id or "",
        "splitItemId": record.split_item_id,
        "stepId": record.step_id,
        "stepLabel": record.get_step_id_display(),
        "action": record.action,
        "actorId": record.actor_id,
        "actorName": record.actor_name,
        "note": record.note,
        "before": record.before_state,
        "after": record.after_state,
        "attachments": record.attachments,
        "visibility": record.after_state.get("visibility", "internal") if isinstance(record.after_state, dict) else "internal",
        "createdAt": _iso(record.created_at),
    }


def serialize_execution_batch(batch):
    return {
        "id": batch.id,
        "orderNo": batch.order_id,
        "productNo": batch.product_id,
        "splitItemId": batch.split_item_id,
        "stepId": batch.step_id,
        "stepLabel": batch.get_step_id_display(),
        "action": batch.action,
        "sequence": batch.sequence,
        "quantity": _quantity(batch.quantity),
        "cumulativeQuantity": _quantity(batch.cumulative_quantity),
        "targetQuantity": _quantity(batch.target_quantity),
        "remainingQuantity": _quantity(max(Decimal("0"), batch.target_quantity - batch.cumulative_quantity)),
        "unit": batch.unit,
        "status": batch.status,
        "statusLabel": batch.get_status_display(),
        "ownerId": batch.owner_id,
        "owner": batch.owner,
        "supplier": batch.supplier,
        "requiredDate": _iso(batch.required_date),
        "actualAt": _iso(batch.actual_at),
        "conclusion": batch.conclusion,
        "note": batch.note,
        "detail": batch.detail,
        "attachments": batch.attachments,
        "createdBy": batch.created_by,
        "createdAt": _iso(batch.created_at),
    }


def serialize_product(product, *, include_detail=False, include_financials=True):
    custom_requirements = product.custom_requirements if isinstance(product.custom_requirements, dict) else {}
    data = {
        "productNo": product.product_no,
        "sequence": product.sequence,
        "productCode": _product_code(custom_requirements),
        "name": product.name,
        "specification": product.specification,
        "productType": product.product_type,
        "productTypeLabel": product.get_product_type_display(),
        "quantity": _quantity(product.quantity),
        "unit": product.unit,
        "unitPrice": _money(product.unit_price) if include_financials else None,
        "amount": _money(product.amount) if include_financials else None,
        "costPrice": _money(product.cost_price) if include_financials else None,
        "dueDate": _iso(product.due_date),
        "makeBuy": custom_requirements.get("makeBuy", ""),
        "customized": custom_requirements.get("customized", ""),
        "shippingMethod": custom_requirements.get("shippingMethod", ""),
        "labelContent": custom_requirements.get("labelContent", ""),
        "brandModel": custom_requirements.get("brandModel", ""),
        "customContent": custom_requirements.get("customContent", ""),
        "currentStep": product.current_step,
        "currentStepLabel": product.get_current_step_display(),
        "stepIndex": product.step_index,
        "completedQuantity": _quantity(product.completed_quantity),
        "shippedQuantity": _quantity(product.shipped_quantity),
        "deliveredQuantity": _quantity(product.delivered_quantity),
        "remainingQuantity": _quantity(max(Decimal("0"), product.quantity - product.shipped_quantity)),
        "logisticsStatus": product.logistics_status,
        "requirement": product.requirement,
        "remark": product.remark,
        "splitMode": product.split_mode,
        "invoiceCompletedAmount": _money(product.invoice_completed_amount) if include_financials else None,
        "invoiceRemainingAmount": _money(max(Decimal("0"), product.amount - product.invoice_completed_amount)) if include_financials else None,
        "paymentCompletedAmount": _money(product.payment_completed_amount) if include_financials else None,
        "paymentRemainingAmount": _money(max(Decimal("0"), product.amount - product.payment_completed_amount)) if include_financials else None,
    }
    if include_detail:
        purchase_history = _purchase_price_history(product)
        data.update({
            "customRequirements": product.custom_requirements,
            "processHours": product.process_hours,
            "attachments": product.attachments,
            "splitItems": [serialize_split_item(item, include_financials=include_financials) for item in product.split_items.all()],
            "workflowStages": [serialize_workflow_stage(stage) for stage in product.workflow_stages.all()],
            "executionBatches": [serialize_execution_batch(batch) for batch in product.execution_batches.all()],
            "workshopTasks": [serialize_workshop_task(task) for task in product.workshop_tasks.all()],
        })
        if include_financials:
            data.update(_purchase_price_summary(purchase_history))
    return data


def serialize_contract_review(review):
    return {
        "id": review.id,
        "kind": review.kind,
        "kindLabel": review.get_kind_display(),
        "stageId": review.stage_id,
        "category": review.category,
        "status": review.status,
        "statusLabel": review.get_status_display(),
        "reason": review.reason,
        "contentSnapshot": review.content_snapshot,
        "submittedBy": review.submitted_by,
        "submittedAt": _iso(review.submitted_at),
        "completedAt": _iso(review.completed_at),
        "levels": [{
            "id": level.id,
            "sequence": level.sequence,
            "levelCode": level.level_code,
            "name": level.name,
            "approverDescription": level.approver_description,
            "approvalMode": level.approval_mode,
            "status": level.status,
            "isAdditional": level.is_additional,
            "tasks": [{
                "id": task.id,
                "assigneeRole": task.assignee_role,
                "assigneeId": task.assignee_id,
                "assigneeName": task.assignee_name,
                "status": task.status,
                "statusLabel": task.get_status_display(),
                "note": task.note,
                "actionBy": task.action_by,
                "actionAt": _iso(task.action_at),
            } for task in level.tasks.all()],
        } for level in review.levels.all()],
    }


def serialize_contract(contract):
    signing_unit_profile = contract.signing_unit_profile if isinstance(getattr(contract, "signing_unit_profile", None), dict) else {}
    if not signing_unit_profile and contract.contract_type == "standard":
        # Legacy rows predate the dedicated snapshot column.  Resolve their
        # current profile for display while new saves remain immutable.
        from .services.settings import contract_signing_unit_profile

        signing_unit_profile = contract_signing_unit_profile(contract.signing_unit)
    return {
        "id": contract.id,
        "orderNo": contract.order_id,
        "contractNo": contract.contract_no or "",
        "contractType": contract.contract_type,
        "contractTypeLabel": contract.get_contract_type_display(),
        "status": contract.status,
        "statusLabel": contract.get_status_display(),
        "signingUnit": contract.signing_unit,
        "signingUnitProfile": signing_unit_profile,
        "customerName": contract.customer_name,
        "crmCustomerId": str(contract.crm_customer_id or ""),
        "crmCustomerSnapshot": contract.crm_customer_snapshot if isinstance(contract.crm_customer_snapshot, dict) else {},
        "customerContact": contract.customer_contact,
        "customerPhone": contract.customer_phone,
        "customerAddress": contract.customer_address,
        "projectName": contract.project_name,
        "proposedSignDate": _iso(contract.proposed_sign_date),
        "signDate": _iso(contract.sign_date),
        "deliveryDate": _iso(contract.delivery_date),
        "totalAmount": _money(contract.total_amount),
        "paymentPercent": _money(contract.payment_percent),
        "paymentTerms": contract.payment_terms,
        "paymentPlan": contract.payment_plan,
        "deliveryInfo": contract.delivery_info,
        "clauses": contract.clauses,
        "internalData": contract.internal_data,
        "standardSnapshot": contract.standard_snapshot,
        "attachments": contract.attachments,
        "signedFiles": contract.signed_files,
        "voidReason": contract.void_reason,
        "submittedAt": _iso(contract.submitted_at),
        "approvedAt": _iso(contract.approved_at),
        "signedAt": _iso(contract.signed_at),
        "lines": [{
            "id": line.id,
            "productNo": line.product_id or "",
            "sequence": line.sequence,
            "productName": line.product_name,
            "productCode": line.product_code,
            "specification": line.specification,
            "productType": line.product_type,
            "brand": line.brand,
            "quantity": _quantity(line.quantity),
            "unit": line.unit,
            "unitPrice": _money(line.unit_price),
            "costPrice": _money(line.cost_price),
            "taxRate": _money(line.tax_rate),
            "standardLeadDays": line.standard_lead_days,
            "amount": _money(line.amount),
            "customFiles": line.custom_files,
            "customRequirements": (
                line.product.custom_requirements
                if getattr(line, "product", None)
                and isinstance(line.product.custom_requirements, dict)
                else {}
            ),
            "description": line.description,
            "remark": line.remark,
        } for line in contract.lines.all()],
        "fees": [{
            "id": fee.id,
            "name": fee.name,
            "owner": fee.owner,
            "amount": None if fee.amount is None else _money(fee.amount),
            "budgetDetail": fee.budget_detail,
            "note": fee.note,
        } for fee in contract.fees.all()],
        "reviews": [serialize_contract_review(review) for review in contract.reviews.all()],
    }


def serialize_order(order, *, include_detail=False, include_financials=True):
    products = list(order.products.all())
    prefetched_bonus_items = getattr(order, "_prefetched_objects_cache", {}).get("bonus_items")
    bonus_settled = (
        any(item.settlement.status in {"settled", "paid"} for item in prefetched_bonus_items)
        if prefetched_bonus_items is not None
        else order.bonus_items.filter(settlement__status__in=["settled", "paid"]).exists()
    )
    order_meta = order.extra.get("orderMeta") if isinstance(order.extra, dict) and isinstance(order.extra.get("orderMeta"), dict) else {}
    crm_contract = order.extra.get("crmContract") if isinstance(order.extra, dict) and isinstance(order.extra.get("crmContract"), dict) else None
    data = {
        "orderNo": order.order_no,
        "title": order.title,
        "customer": order.customer,
        "customerName": order.customer,
        "crmCustomerId": str(order.crm_customer_id or ""),
        "crmCustomerSnapshot": order.crm_customer_snapshot if isinstance(order.crm_customer_snapshot, dict) else {},
        "contractReference": str(order_meta.get("contract") or ""),
        "contractId": str(order_meta.get("contractId") or (crm_contract or {}).get("contractId") or ""),
        "orderDate": str(order_meta.get("orderDate") or ""),
        "projectName": str(order_meta.get("projectName") or order.title),
        "warrantyPeriod": str(order_meta.get("warrantyPeriod") or ""),
        "packagingMethod": str(order_meta.get("packagingMethod") or ""),
        "createdBy": str(order_meta.get("createdBy") or ""),
        "orderMeta": order_meta,
        "crmContract": crm_contract,
        "orderType": order.order_type,
        "orderTypeLabel": order.get_order_type_display(),
        "internalAttribute": order.internal_attribute,
        "acceptanceBasis": order.acceptance_basis,
        "preorderStatus": order.preorder_status,
        "preorderStatusLabel": order.get_preorder_status_display(),
        "preorderData": order.preorder_data,
        "preorderApprovedAt": _iso(order.preorder_approved_at),
        "stage": order.stage,
        "stageLabel": order.get_stage_display(),
        "currentStep": order.current_step,
        "currentStepLabel": order.get_current_step_display(),
        "salesId": order.sales_id,
        "sales": order.sales,
        "ownerId": order.owner_id,
        "owner": order.owner,
        "urgency": order.urgency,
        "paymentTerms": order.payment_terms if include_financials else "",
        "shipDate": _iso(order.ship_date),
        "daysLeft": (order.ship_date - __import__("datetime").date.today()).days if order.ship_date else None,
        "totalAmount": _money(order.total_amount) if include_financials else None,
        "costAmount": _money(order.cost_amount) if include_financials else None,
        "logisticsStatus": order.logistics_status,
        "invoiceStatus": order.invoice_status if include_financials else "无权限",
        "paymentStatus": order.payment_status if include_financials else "无权限",
        "bonusSettled": bonus_settled if include_financials else None,
        "productCount": len(products),
        "completedProductCount": sum(1 for product in products if product.current_step == "delivered"),
        "version": str(order.version),
        "deleted": bool(order.deleted_at),
        "deletedBy": order.deleted_by,
        "deletedAt": _iso(order.deleted_at),
        "createdAt": _iso(order.created_at),
        "updatedAt": _iso(order.updated_at),
    }
    if include_detail:
        crm_project = order.extra.get("crmProject") if isinstance(order.extra, dict) else {}
        crm_control = None
        if isinstance(crm_project, dict) and crm_project.get("opportunityId"):
            from .services.crm_opportunities import opportunity_control_snapshot
            crm_control = opportunity_control_snapshot(
                crm_project["opportunityId"],
                project_snapshot=crm_project,
            )
        workflow_records = list(order.workflow_records.all())
        acceptance_record = next(
            (record for record in workflow_records if record.action == "accept"),
            None,
        )
        acceptance_after = acceptance_record.after_state if acceptance_record and isinstance(acceptance_record.after_state, dict) else {}
        data.update({
            "note": order.note,
            "attachments": order.attachments,
            "shippingRequirements": order.shipping_requirements,
            "archiveEvidence": order.archive_evidence,
            "extra": order.extra,
            "crmOpportunityControl": crm_control,
            "acceptedAt": _iso(order.accepted_at),
            "acceptedBy": acceptance_record.actor_name if acceptance_record else "",
            "acceptUrgency": acceptance_after.get("acceptUrgency") or (order.urgency if acceptance_record else ""),
            "acceptanceNote": acceptance_after.get("acceptanceNote") or (acceptance_record.note if acceptance_record else ""),
            "acceptanceAttachments": acceptance_record.attachments if acceptance_record else [],
            "completedAt": _iso(order.completed_at),
            "expensesConfirmedAt": _iso(order.expenses_confirmed_at),
            "products": [serialize_product(product, include_detail=True, include_financials=include_financials) for product in products],
            "workflowStages": [serialize_workflow_stage(stage) for stage in order.workflow_stages.filter(product__isnull=True)],
            "records": [serialize_workflow_record(record) for record in workflow_records[:200]],
            "expenses": [{
                "expenseNo": allocation.expense_id,
                "productNo": allocation.product_id or "",
                "category": allocation.expense.category,
                "subject": allocation.expense.subject,
                "amount": _money(allocation.amount),
                "incurredAt": _iso(allocation.expense.incurred_at),
                "note": allocation.expense.note,
                "attachments": allocation.expense.attachments,
                "allocatedBy": allocation.allocated_by,
                "allocatedAt": _iso(allocation.allocated_at),
            } for allocation in order.expense_allocations.select_related("expense", "product").all()] if include_financials else [],
            "contract": serialize_contract(order.contract) if include_financials and hasattr(order, "contract") else None,
        })
    return data


def serialize_shipment_attachment(attachment):
    shipment_no = str(attachment.shipment_id)
    attachment_id = str(attachment.id)
    url = (
        f"/api/production-order-new/shipments/{shipment_no}/attachments/"
        f"{attachment_id}"
    )
    return {
        "id": attachment_id,
        "name": attachment.name,
        "size": int(attachment.size or 0),
        "contentType": attachment.content_type,
        "sha256": attachment.sha256,
        "uploadedById": attachment.uploaded_by_id,
        "uploadedBy": attachment.uploaded_by,
        "uploadedAt": _iso(attachment.uploaded_at),
        "url": url,
        "downloadUrl": url,
    }


def _legacy_shipment_attachments(shipment):
    rows = shipment.attachments if isinstance(shipment.attachments, list) else []
    result = []
    for index, value in enumerate(rows):
        if isinstance(value, dict):
            name = str(
                value.get("name")
                or value.get("fileName")
                or value.get("filename")
                or value.get("title")
                or ""
            ).strip()
            raw_url = str(
                value.get("url")
                or value.get("downloadUrl")
                or value.get("fileUrl")
                or value.get("href")
                or ""
            ).strip()
            if not name:
                name = Path(raw_url).name or f"历史附件{index + 1}"
            result.append({
                "id": str(value.get("id") or f"legacy-{index + 1}"),
                "name": name,
                "size": int(value.get("size") or 0),
                "contentType": str(value.get("contentType") or value.get("content_type") or ""),
                "uploadedAt": str(value.get("uploadedAt") or ""),
                "uploadedBy": str(value.get("uploadedBy") or ""),
                "url": raw_url,
                "downloadUrl": raw_url,
                "legacy": True,
            })
            continue
        raw = str(value or "").strip()
        if not raw:
            continue
        is_url = raw.startswith(("http://", "https://", "/", "data:"))
        result.append({
            "id": f"legacy-{index + 1}",
            "name": Path(raw.split("?", 1)[0]).name or raw,
            "size": 0,
            "contentType": "",
            "uploadedAt": "",
            "uploadedBy": "",
            "url": raw if is_url else "",
            "downloadUrl": raw if is_url else "",
            "legacy": True,
        })
    return result


def serialize_shipment(shipment, *, can_edit=None):
    # Historical order-linked shipments may predate the CRM reference column
    # being populated on the shipment itself.  The order remains the
    # authoritative source in that case, so expose the effective identity to
    # list filters and downstream CRM context without mutating the record.
    order = getattr(shipment, "order", None)
    crm_customer_id = str(
        shipment.crm_customer_id
        or getattr(order, "crm_customer_id", "")
        or ""
    )
    crm_customer_snapshot = (
        shipment.crm_customer_snapshot
        if isinstance(shipment.crm_customer_snapshot, dict) and shipment.crm_customer_snapshot
        else getattr(order, "crm_customer_snapshot", {})
    )
    if not isinstance(crm_customer_snapshot, dict):
        crm_customer_snapshot = {}
    stored_attachments = getattr(shipment, "_active_stored_attachments", None)
    if stored_attachments is None:
        stored_attachments = list(shipment.stored_attachments.filter(deleted_at__isnull=True))
    attachments = [serialize_shipment_attachment(item) for item in stored_attachments]
    attachments.extend(_legacy_shipment_attachments(shipment))
    shipment_items = list(shipment.items.all())
    revisions = list(shipment.revisions.all()[:50])
    total_quantity = sum((Decimal(item.quantity or 0) for item in shipment_items), Decimal("0"))
    order_meta = (
        order.extra.get("orderMeta")
        if order and isinstance(order.extra, dict) and isinstance(order.extra.get("orderMeta"), dict)
        else {}
    )
    project_name = str(order_meta.get("projectName") or getattr(order, "title", "") or "")
    contract = order.contract if order and hasattr(order, "contract") else None
    contract_no = str(getattr(contract, "contract_no", "") or "")
    domain_editable = bool(
        shipment.status in {"draft", "in_transit"}
        and all(Decimal(item.delivered_quantity or 0) <= 0 for item in shipment_items)
    )
    if can_edit is None:
        can_edit = domain_editable
    else:
        can_edit = bool(can_edit and domain_editable)
    return {
        "id": shipment.shipment_no,
        "shipmentId": shipment.shipment_no,
        "shipmentNo": shipment.shipment_no,
        "kind": shipment.kind,
        "kindLabel": shipment.get_kind_display(),
        "orderNo": shipment.order_id or "",
        "contractId": shipment.order_id or "",
        "contractNo": contract_no,
        "projectName": project_name,
        "customer": shipment.customer,
        "customerName": shipment.customer,
        "crmCustomerId": crm_customer_id,
        "crmCustomerSnapshot": crm_customer_snapshot,
        "ownerId": shipment.owner_id,
        "owner": shipment.owner,
        "contact": shipment.contact,
        "phone": shipment.phone,
        "shippingAddress": shipment.shipping_address,
        "deliveryAddress": shipment.shipping_address,
        "registerDate": shipment.register_date.isoformat() if shipment.register_date else "",
        "orderAttribution": "yes" if shipment.attribution_order_no else "no",
        "boundOrderNo": shipment.attribution_order_no,
        "boundOrderName": shipment.attribution_order_name,
        "logisticsMode": shipment.logistics_mode,
        "carrier": shipment.carrier,
        "logisticsCompany": shipment.carrier,
        "trackingNo": shipment.tracking_no,
        "status": shipment.status,
        "statusLabel": shipment.get_status_display(),
        "recordStatus": "已作废" if shipment.status == "void" else "有效",
        "feeOwner": shipment.fee_owner,
        "freightAmount": None if shipment.freight_amount is None else _money(shipment.freight_amount),
        "unloadRequirement": shipment.unload_requirement,
        "upstairsRequirement": shipment.upstairs_requirement,
        "installationRequirement": shipment.installation_requirement,
        "shippedAt": _iso(shipment.shipped_at),
        "shipmentDate": timezone.localdate(shipment.shipped_at).isoformat() if shipment.shipped_at else "",
        "receivedAt": _iso(shipment.received_at),
        "receivedBy": shipment.received_by,
        "signedAt": shipment.signed_at.isoformat() if shipment.signed_at else "",
        "signer": shipment.signer,
        "signRecord": shipment.sign_record,
        "closedAt": _iso(shipment.closed_at),
        "arrivalPackageStatus": shipment.arrival_package_status,
        "arrivalNote": shipment.arrival_note,
        "note": shipment.note,
        "attachments": attachments,
        "receiptFiles": shipment.receipt_files,
        "createdById": shipment.created_by_id,
        "createdBy": shipment.created_by,
        "createdByName": shipment.created_by,
        "updatedBy": revisions[0].actor_name if revisions else shipment.created_by,
        "createdAt": _iso(shipment.created_at),
        "updatedAt": _iso(shipment.updated_at),
        "canEdit": can_edit,
        "totalQuantity": _quantity(total_quantity),
        "items": [{
            "id": item.id,
            "productNo": item.product_id or item.content_code or "",
            "productLineId": item.product_id or item.content_code or "",
            "productId": item.product_id or None,
            "kingdeeCode": _product_code(item.product.custom_requirements) if item.product else item.content_code,
            "productName": item.product_name,
            "contentMode": item.content_mode,
            "source": item.content_source,
            "contentSource": item.content_source,
            "contentCode": item.content_code,
            "specification": item.specification,
            "specModel": item.specification,
            "brandModel": (
                item.product.custom_requirements.get("brandModel", "")
                if item.product and isinstance(item.product.custom_requirements, dict)
                else ""
            ),
            "quantity": _quantity(item.quantity),
            "shippedQuantity": _quantity(item.quantity),
            "contractQuantity": _quantity(item.product.quantity) if item.product else _quantity(item.quantity),
            "deliveredQuantity": _quantity(item.delivered_quantity),
            "packageStatus": item.package_status,
            "arrivalNote": item.arrival_note,
            "unit": item.unit,
            "note": item.note,
        } for item in shipment_items],
        "revisions": [{
            "id": revision.id,
            "actorId": revision.actor_id,
            "actorName": revision.actor_name,
            "beforeState": revision.before_state,
            "afterState": revision.after_state,
            "createdAt": _iso(revision.created_at),
        } for revision in revisions],
    }


def serialize_finance_attachment(attachment):
    return {
        "id": str(attachment.id),
        "ownerType": attachment.owner_type,
        "ownerId": str(
            attachment.finance_task_id
            or attachment.payment_receipt_id
            or attachment.expense_id
            or ""
        ),
        "name": attachment.name,
        "size": int(attachment.size or 0),
        "contentType": attachment.content_type,
        "sha256": attachment.sha256,
        "url": f"/api/production-order-new/finance-attachments/{attachment.id}",
        "uploadedAt": _iso(attachment.uploaded_at),
        "uploadedById": attachment.uploaded_by_id,
        "uploadedBy": attachment.uploaded_by,
    }


def _finance_attachments(record):
    legacy = record.attachments if isinstance(record.attachments, list) else []
    stored = [
        serialize_finance_attachment(item)
        for item in record.stored_attachments.filter(deleted_at__isnull=True)
    ]
    stored_ids = {item["id"] for item in stored}
    result = list(stored)
    for item in legacy:
        if isinstance(item, dict) and str(item.get("id") or "") in stored_ids:
            continue
        result.append(item)
    return result


def _finance_company(record):
    snapshot = record.company_entity_snapshot if isinstance(record.company_entity_snapshot, dict) else {}
    return (
        str(record.company_entity_id or snapshot.get("id") or snapshot.get("companyEntityId") or ""),
        snapshot,
        str(snapshot.get("companyName") or snapshot.get("fullName") or ""),
    )


def serialize_finance_task(task):
    # Legacy order-linked finance tasks may not carry a task-level CRM
    # reference.  The linked order remains authoritative, matching the
    # customer-relations and finance list filters.
    task_snapshot = task.crm_customer_snapshot if isinstance(task.crm_customer_snapshot, dict) else {}
    linked_orders = [item.order for item in task.items.all() if getattr(item, "order", None)]
    linked_order = linked_orders[0] if linked_orders else None
    effective_crm_id = str(task.crm_customer_id or getattr(linked_order, "crm_customer_id", "") or "")
    order_snapshot = getattr(linked_order, "crm_customer_snapshot", {})
    effective_snapshot = task_snapshot or (order_snapshot if isinstance(order_snapshot, dict) else {})
    items = list(task.items.all())
    company_entity_id, company_entity_snapshot, company_name = _finance_company(task)
    detail = task.detail if isinstance(task.detail, dict) else {}
    order_summaries = {}
    for item in items:
        if not item.order_id or not item.order:
            continue
        summary = order_summaries.setdefault(item.order_id, {
            "orderNo": item.order_id,
            "projectName": item.order.title,
            "customer": item.order.customer,
            "companyName": company_name,
            "amount": Decimal("0"),
            "completedAmount": Decimal("0"),
        })
        summary["amount"] += item.amount
        summary["completedAmount"] += item.completed_amount
    non_order_amount = sum((item.amount for item in items if not item.order_id), Decimal("0"))
    return {
        "taskNo": task.task_no,
        "kind": task.kind,
        "kindLabel": task.get_kind_display(),
        "phase": task.phase,
        "phaseLabel": task.get_phase_display(),
        "status": task.status,
        "statusLabel": task.get_status_display(),
        "customer": task.customer,
        "crmCustomerId": effective_crm_id,
        "crmCustomerSnapshot": effective_snapshot,
        "companyEntityId": company_entity_id,
        "companyEntitySnapshot": company_entity_snapshot,
        "companyName": company_name,
        "amount": _money(task.amount),
        "nonOrderAmount": _money(non_order_amount),
        "invoiceType": task.invoice_type,
        "invoiceAttribute": task.invoice_attribute,
        "paymentAttribute": task.payment_attribute,
        "paymentMethod": task.payment_method,
        "requestedAt": _iso(task.requested_at),
        "executedAt": _iso(task.executed_at),
        "handedOffAt": _iso(task.handed_off_at),
        "requestedById": task.requested_by_id,
        "requestedBy": task.requested_by,
        "handledBy": task.handled_by,
        "note": task.note,
        "invoiceNo": str(detail.get("invoiceNo") or ""),
        "invoiceDate": str(detail.get("invoiceDate") or ""),
        "attachments": _finance_attachments(task),
        "detail": detail,
        "createdAt": _iso(task.created_at),
        "updatedAt": _iso(task.updated_at),
        "orderSummaries": [{
            **summary,
            "amount": _money(summary["amount"]),
            "completedAmount": _money(summary["completedAmount"]),
        } for summary in order_summaries.values()],
        "items": [{
            "id": item.id,
            "orderNo": item.order_id or "",
            "productNo": item.product_id or "",
            "amount": _money(item.amount),
            "completedAmount": _money(item.completed_amount),
            "note": item.note,
        } for item in items],
    }


def serialize_receipt(receipt):
    company_entity_id, company_entity_snapshot, company_name = _finance_company(receipt)
    return {
        "receiptNo": receipt.receipt_no,
        "customer": receipt.customer,
        "crmCustomerId": str(receipt.crm_customer_id or ""),
        "crmCustomerSnapshot": receipt.crm_customer_snapshot if isinstance(receipt.crm_customer_snapshot, dict) else {},
        "companyEntityId": company_entity_id,
        "companyEntitySnapshot": company_entity_snapshot,
        "companyName": company_name,
        "amount": _money(receipt.amount),
        "allocatedAmount": _money(receipt.allocated_amount),
        "remainingAmount": _money(receipt.amount - receipt.allocated_amount),
        "receivedAt": _iso(receipt.received_at),
        "paymentMethod": receipt.payment_method,
        "bankReference": receipt.bank_reference,
        "status": receipt.status,
        "statusLabel": receipt.get_status_display(),
        "createdById": receipt.created_by_id,
        "createdBy": receipt.created_by,
        "note": receipt.note,
        # Keep receipt evidence available to the client.  The reference
        # workflow exposes receipt attachments in the payment ledger; omitting
        # this field made an otherwise persisted upload impossible to inspect
        # after the record was reloaded.
        "attachments": _finance_attachments(receipt),
        "nonOrderAmount": _money(receipt.amount - receipt.allocated_amount),
        "createdAt": _iso(receipt.created_at),
        "updatedAt": _iso(receipt.updated_at),
        "allocations": [{
            "id": item.id,
            "orderNo": item.order_id,
            "productNo": item.product_id or "",
            "amount": _money(item.amount),
            "refundedAmount": _money(item.refunded_amount),
            "refundedBy": item.refunded_by,
            "refundedAt": _iso(item.refunded_at),
            "refundNote": item.refund_note,
            "allocatedBy": item.allocated_by,
            "allocatedAt": _iso(item.allocated_at),
        } for item in receipt.allocations.all()],
    }


def serialize_expense(expense):
    crm_customer_id = str(expense.crm_customer_id or "").strip()
    crm_customer_snapshot = expense.crm_customer_snapshot if isinstance(expense.crm_customer_snapshot, dict) else {}
    # Legacy order-level expenses may predate the CRM columns. Expose the
    # effective order identity so list handoffs and allocation controls remain
    # consistent with the customer-relations endpoint.
    if not crm_customer_id:
        snapshot_id = str(crm_customer_snapshot.get("id") or crm_customer_snapshot.get("customerId") or "").strip()
        crm_customer_id = snapshot_id
    if not crm_customer_id:
        for allocation in expense.allocations.all():
            order = getattr(allocation, "order", None)
            order_id = str(getattr(order, "crm_customer_id", "") or "").strip()
            if order_id:
                crm_customer_id = order_id
                if isinstance(getattr(order, "crm_customer_snapshot", None), dict):
                    crm_customer_snapshot = order.crm_customer_snapshot
                break
    company_entity_id, company_entity_snapshot, company_name = _finance_company(expense)
    return {
        "expenseNo": expense.expense_no,
        "name": expense.name or expense.category,
        "category": expense.category,
        "subject": expense.subject,
        "customer": expense.customer,
        "crmCustomerId": crm_customer_id,
        "crmCustomerSnapshot": crm_customer_snapshot,
        "companyEntityId": company_entity_id,
        "companyEntitySnapshot": company_entity_snapshot,
        "companyName": company_name,
        "sales": expense.sales,
        "amount": _money(expense.amount),
        "allocatedAmount": _money(expense.allocated_amount),
        "remainingAmount": _money(expense.amount - expense.allocated_amount),
        "incurredAt": _iso(expense.incurred_at),
        "status": expense.status,
        "statusLabel": expense.get_status_display(),
        "createdById": expense.created_by_id,
        "createdBy": expense.created_by,
        "note": expense.note,
        "attachments": _finance_attachments(expense),
        "createdAt": _iso(expense.created_at),
        "updatedAt": _iso(expense.updated_at),
        "allocations": [{
            "id": item.id,
            "targetLevel": item.target_level,
            "targetId": item.target_id or item.order_id or "",
            "targetSnapshot": item.target_snapshot if isinstance(item.target_snapshot, dict) else {},
            "orderNo": item.order_id or "",
            "productNo": item.product_id or "",
            "amount": _money(item.amount),
            "allocatedBy": item.allocated_by,
            "allocatedAt": _iso(item.allocated_at),
        } for item in expense.allocations.all()],
    }


def serialize_workshop_task(task):
    sheet = task.detail.get("productionTaskSheet", {}) if isinstance(task.detail, dict) else {}
    if not isinstance(sheet, dict):
        sheet = {}
    products = sheet.get("products", []) if isinstance(sheet.get("products"), list) else []
    if not sheet and task.order_id:
        sheet = {
            "customerName": task.order.customer,
            "projectName": task.order.title,
            "sales": task.order.sales,
            "orderType": task.order.get_order_type_display(),
            "products": [],
        }
    if not products and task.product_id:
        products = [{
            "productCode": task.product.product_no,
            "productName": task.product.name,
            "specification": task.product.specification,
            "unit": task.product.unit,
            "quantity": _quantity(task.product.quantity),
            "dueDate": _iso(task.product.due_date),
        }]
        sheet = {**sheet, "products": products}
    first_product = products[0] if products else {}
    crm_snapshot = sheet.get("crmCustomerSnapshot") if isinstance(sheet.get("crmCustomerSnapshot"), dict) else {}
    crm_id = str(sheet.get("crmCustomerId") or crm_snapshot.get("id") or crm_snapshot.get("customerId") or "")
    if task.order_id:
        crm_id = str(task.order.crm_customer_id or crm_id or "")
        if not crm_snapshot and isinstance(task.order.crm_customer_snapshot, dict):
            crm_snapshot = task.order.crm_customer_snapshot
    # WorkshopTask deliberately keeps its audit events in the shared order
    # workflow table.  Use the task number stamped by _record_task_workflow to
    # return a stable history for both the order drawer and the workbench.
    prefetched = getattr(task.order, "_workshop_workflow_records", None) if task.order_id else None
    if prefetched is None and task.order_id:
        prefetched = getattr(task.order, "_prefetched_objects_cache", {}).get("workflow_records")
    if prefetched is None and task.order_id:
        prefetched = WorkflowRecord.objects.filter(
            order_id=task.order_id,
            product_id=task.product_id,
            after_state__taskNo=task.task_no,
        ).order_by("-created_at", "-id")[:100]
    history = [
        serialize_workflow_record(record)
        for record in (prefetched or [])
        if isinstance(record.after_state, dict) and str(record.after_state.get("taskNo") or "") == str(task.task_no)
    ]
    handoff_records = task.detail.get("handoffRecords", []) if isinstance(task.detail, dict) else []
    if not isinstance(handoff_records, list):
        handoff_records = []
    latest_handoff = handoff_records[-1] if handoff_records else (task.detail.get("handoff", {}) if isinstance(task.detail, dict) else {})
    if not isinstance(latest_handoff, dict):
        latest_handoff = {}
    inspection_records = task.detail.get("inspectionRecords", []) if isinstance(task.detail, dict) else []
    if not isinstance(inspection_records, list):
        inspection_records = []
    latest_inspection = inspection_records[-1] if inspection_records else {}
    if not isinstance(latest_inspection, dict):
        latest_inspection = {}
    sheet_axis = task.detail.get("sheetAxis", {}) if isinstance(task.detail, dict) else {}
    if not isinstance(sheet_axis, dict):
        sheet_axis = {}
    axis_records = sheet_axis.get("records", []) if isinstance(sheet_axis, dict) else []
    if not isinstance(axis_records, list):
        axis_records = []
    latest_axis = axis_records[-1] if axis_records else {}
    if not isinstance(latest_axis, dict):
        latest_axis = {}
    completed_by = str(
        latest_handoff.get("handoffBy")
        or latest_handoff.get("by")
        or latest_inspection.get("inspectedBy")
        or latest_inspection.get("by")
        or latest_axis.get("by")
        or latest_axis.get("actorName")
        or task.owner
        or sheet.get("productionPerson")
        or sheet.get("productionPersonnel")
        or sheet.get("createdBy")
        or ""
    ).strip()
    order_accepted = True
    order_stage = ""
    order_stage_label = ""
    accepted_at = None
    if task.order_id:
        order_stage = str(task.order.stage or "")
        order_stage_label = task.order.get_stage_display()
        accepted_at = _iso(task.order.accepted_at)
        # ``accepted_at`` was introduced after some legacy records. Treat an
        # order that already left contract/pool as operational for backwards
        # compatibility, while keeping newly-created pending orders blocked.
        order_accepted = bool(accepted_at) or order_stage not in {"contract", "pool"}
    operation_hold_reason = "" if order_accepted else "关联订单尚未正式接单"
    return {
        "taskNo": task.task_no,
        "derivationKey": task.derivation_key or "",
        "derived": bool(task.derivation_key),
        "orderNo": task.order_id or "",
        "orderStage": order_stage,
        "orderStageLabel": order_stage_label,
        "acceptedAt": accepted_at,
        "canOperate": order_accepted,
        "canSchedule": order_accepted,
        "operationHoldReason": operation_hold_reason,
        "crmCustomerId": crm_id,
        "crmCustomerSnapshot": crm_snapshot,
        "productNo": task.product_id or "",
        "productName": task.product.name if task.product_id else first_product.get("productName", ""),
        "splitItemId": task.split_item_id,
        "workshop": task.workshop,
        "workshopLabel": task.get_workshop_display(),
        "processName": task.process_name,
        "status": task.status,
        "statusLabel": task.get_status_display(),
        "priority": task.priority,
        "queuePosition": task.queue_position,
        "quantity": _quantity(task.quantity),
        "completedQuantity": _quantity(task.completed_quantity),
        "unit": task.unit,
        "standardHours": _money(task.standard_hours),
        "plannedStart": _iso(task.planned_start),
        "expectedFinish": _iso(task.expected_finish),
        "startedAt": _iso(task.started_at),
        "completedAt": _iso(task.completed_at),
        "handedOffAt": _iso(task.handed_off_at),
        "handoffAt": _iso(task.handed_off_at),
        "handoffBy": str(latest_handoff.get("handoffBy") or ""),
        "completedBy": completed_by,
        "handoffConclusion": str(latest_handoff.get("conclusion") or task.inspection_result or ""),
        "handoffRecords": handoff_records,
        # Expose the sheet-metal process axis as a first-class response field
        # while retaining the raw detail payload for older clients.
        "sheetAxis": sheet_axis if task.workshop == "sheet" else {},
        "workflowRecords": history,
        "history": history,
        "owner": task.owner,
        "device": task.device,
        "assemblyGroup": task.assembly_group,
        "inspectionResult": task.inspection_result,
        "note": task.note,
        "detail": task.detail,
        "productionTaskSheet": sheet,
        "reservations": [serialize_workshop_reservation(item) for item in task.reservations.all()],
    }


def serialize_urge_task(task):
    order_snapshot = task.order.crm_customer_snapshot if isinstance(task.order.crm_customer_snapshot, dict) else {}
    return {
        "ticketNo": task.ticket_no,
        "orderNo": task.order_id,
        "orderTitle": task.order.title,
        "customer": task.order.customer,
        # UrgeTask is intentionally order-owned and does not duplicate CRM
        # columns. Expose the order identity so CRM-style lists and handoffs
        # can keep using the same stable customer key as every other module.
        "crmCustomerId": str(task.order.crm_customer_id or ""),
        "crmCustomerSnapshot": order_snapshot,
        "productNo": task.product_id or "",
        "stepId": task.step_id,
        "stepLabel": task.get_step_id_display(),
        "source": task.source,
        "sourceLabel": task.get_source_display(),
        "level": task.level,
        "levelLabel": task.get_level_display(),
        "senderId": task.sender_id,
        "sender": task.sender,
        "recipientId": task.recipient_id,
        "recipient": task.recipient,
        "content": task.content,
        "attachments": task.attachments,
        "dueDate": _iso(task.due_date),
        "status": task.status,
        "statusLabel": task.get_status_display(),
        "completionNote": task.completion_note,
        "completedBy": task.completed_by,
        "completedAt": _iso(task.completed_at),
        "createdAt": _iso(task.created_at),
    }


def serialize_workshop_resource(resource):
    detail = resource.detail if isinstance(resource.detail, dict) else {}
    deleted_value = detail.get("deleted")
    deleted = deleted_value is True or str(deleted_value).strip().lower() in {"1", "true", "yes"}
    prefetched_reservations = getattr(resource, "_prefetched_objects_cache", {}).get("reservations")
    reservations = prefetched_reservations if prefetched_reservations is not None else resource.reservations.all()
    now = timezone.now()
    active_reservations = [item for item in reservations if item.status in {"planned", "locked", "delayed"} and item.planned_end > now]
    has_active_fault = any(not item.recovered_at for item in resource.faults.all())
    if deleted:
        lifecycle_status, lifecycle_label = "deleted", "已删除"
    elif has_active_fault:
        lifecycle_status, lifecycle_label = "fault", "故障中"
    elif not resource.active:
        lifecycle_status, lifecycle_label = "inactive", "已停用"
    else:
        lifecycle_status, lifecycle_label = "active", "可用"
    return {
        "resourceNo": resource.resource_no,
        "workshop": resource.workshop,
        "workshopLabel": resource.get_workshop_display(),
        "resourceType": resource.resource_type,
        "resourceTypeLabel": resource.get_resource_type_display(),
        "name": resource.name,
        "capacity": resource.capacity,
        "dailyHours": _money(resource.daily_hours),
        "active": resource.active,
        "deleted": deleted,
        "deletedAt": detail.get("deletedAt") or "",
        "deletedBy": detail.get("deletedBy") or "",
        "lifecycleStatus": lifecycle_status,
        "lifecycleStatusLabel": lifecycle_label,
        "activeReservationCount": len(active_reservations),
        "hasActiveFault": has_active_fault,
        "detail": detail,
        "createdAt": _iso(resource.created_at),
        "updatedAt": _iso(resource.updated_at),
    }


def serialize_workshop_reservation(reservation):
    return {
        "id": reservation.id,
        "taskNo": reservation.task_id,
        "resourceNo": reservation.resource_id,
        "resourceName": reservation.resource.name,
        "plannedStart": _iso(reservation.planned_start),
        "plannedEnd": _iso(reservation.planned_end),
        "hours": _money(reservation.hours),
        "quantity": reservation.quantity,
        "status": reservation.status,
        "statusLabel": reservation.get_status_display(),
        "lockedBy": reservation.locked_by,
        "lockedAt": _iso(reservation.locked_at),
        "releasedAt": _iso(reservation.released_at),
        "detail": reservation.detail,
    }


def serialize_workshop_fault(fault):
    return {
        "id": fault.id,
        "resourceNo": fault.resource_id,
        "resourceName": fault.resource.name,
        "workshop": fault.resource.workshop,
        "workshopLabel": fault.resource.get_workshop_display(),
        "reason": fault.reason,
        "startedAt": _iso(fault.started_at),
        "recoveredAt": _iso(fault.recovered_at),
        "recordedBy": fault.recorded_by,
        "recoveryNote": fault.recovery_note,
        "impactDetail": fault.impact_detail,
        "createdAt": _iso(fault.created_at),
    }
