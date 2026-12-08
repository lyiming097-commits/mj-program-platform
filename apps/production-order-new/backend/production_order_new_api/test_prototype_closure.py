from copy import deepcopy
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from .crm_client import CrmProjectClientError
from .models import AppBusinessRoleAssignment, AppBusinessRoleAudit, AppPermissionRule, BonusSettlement, ContractApprovalTask, ContractReview, Expense, FinanceTask, OrderProduct, ProductionOrder, Shipment, ShipmentItem, StageExecutionBatch, UrgeTask, WorkflowRecord
from .serializers import serialize_workshop_task
from .services import DomainError
from .services.contracts import (
    decide_approval_task,
    save_contract,
    return_contract_stage,
    sign_contract,
    submit_contract_review,
    submit_preorder_review,
)
from .services.finance import (
    advance_finance_task,
    allocate_expense,
    allocate_receipt,
    confirm_order_expenses,
    create_bonus_settlement,
    create_expense,
    create_finance_task,
    create_receipt,
    pay_bonus_settlement,
    register_order_expense,
    refund_payment_allocation,
)
from .services.business_roles import replace_business_roles
from .services.orders import accept_order, archive_order, create_order, replace_product_splits, set_product_split_mode, transition_product, update_order, update_product, update_stage_plan
from .services.settings import ensure_default_settings, update_setting
from .services.shipping import close_shipment, confirm_arrival, create_shipment
from .services.tasks import (
    advance_workshop_task,
    create_workshop_fault,
    create_workshop_resource,
    create_workshop_task,
    recover_workshop_fault,
    reserve_workshop_resource,
    reorder_workshop,
    create_urge,
    sync_automatic_urges,
)


class PrototypeClosureTests(TestCase):
    actor = {"actor_id": "closure-user", "actor_name": "闭环测试员"}

    @staticmethod
    def crm_customer_payload(name, customer_id=None):
        customer_id = customer_id or f"CRM-CLOSURE-NONORDER-{name}"
        return {
            "crmCustomerId": customer_id,
            "crmCustomerSnapshot": {
                "source": "crm",
                "id": customer_id,
                "customerId": customer_id,
                "name": name,
            },
        }

    standard_clauses = {
        "quality": "乙方提供的产品应符合本合同附件《产品清单》中约定的规格、型号、技术参数及配置要求。",
        "invoice": "乙方发货后三个工作日内开具增值税专用发票，并交付给甲方。",
        "custodySignoff": "货物到达甲方交货地点后，甲方应及时清点并在货物明细签收单或包装清单上签字；一周内未提出书面异议视为默认签收无异议。",
        "ownershipTransfer": "乙方确认收到甲方的全额货款后，双方认同货物的所有权完成交接；如仅收到部分货款，甲方仅拥有实际支付部分货款对应的物权。",
        "breach": "任何一方违约，应承担继续履行、采取补救措施或赔偿损失等违约责任。",
        "forceMajeure": "因不可抗力导致不能履行合同的，受影响方应及时通知对方并在合理期限内提供证明。",
        "dispute": "因本合同发生争议，双方应友好协商；协商不成的，提交我方所在地人民法院处理。",
        "other": "本合同自双方盖章之日起生效；本合同壹式贰份，供需双方各执壹份；履行过程中如需变更，须经双方协商一致并签订书面补充协议。",
    }

    def create_order(self, suffix, *, order_type="internal", quantity=2, legacy=False):
        payload = {
            "orderNo": f"CLOSE-{suffix}",
            "title": f"原型闭环订单 {suffix}",
            "customer": "闭环测试客户",
            "orderType": order_type,
            "internalAttribute": "内部研发" if order_type == "internal" else "",
            "sales": "闭环销售",
            "owner": "闭环经办",
            "shipDate": "2026-12-20",
            "paymentTerms": "按合同节点付款",
            "products": [{
                "productNo": f"CLOSE-P-{suffix}",
                "name": "闭环测试产品",
                "quantity": quantity,
                "unit": "套",
                "unitPrice": 1000,
                "costPrice": 500,
                "dueDate": "2026-12-15",
            }],
        }
        if legacy and order_type != "internal":
            # Historical compatibility fixtures are persisted directly. The
            # public/domain create path intentionally rejects new unbound
            # customer-facing orders.
            order = ProductionOrder.objects.create(
                order_no=payload["orderNo"],
                title=payload["title"],
                customer=payload["customer"],
                order_type=order_type,
                stage="contract",
                current_step="contract",
                payment_terms=payload["paymentTerms"],
                ship_date=payload["shipDate"],
                created_by=self.actor["actor_name"],
                updated_by=self.actor["actor_name"],
            )
            OrderProduct.objects.create(
                product_no=payload["products"][0]["productNo"],
                order=order,
                name=payload["products"][0]["name"],
                quantity=payload["products"][0]["quantity"],
                unit=payload["products"][0]["unit"],
                unit_price=payload["products"][0]["unitPrice"],
                cost_price=payload["products"][0]["costPrice"],
                due_date=payload["products"][0]["dueDate"],
            )
            return order
        # New customer-facing orders must reference CRM. Tests that exercise
        # historical compatibility opt in explicitly with ``legacy=True`` so
        # the strict domain gate remains covered by normal fixture creation.
        if order_type != "internal" and not legacy:
            customer_id = f"CRM-CLOSURE-{suffix}"
            payload.update({
                "crmCustomerId": customer_id,
                "crmCustomerSnapshot": {
                    "source": "crm",
                    "id": customer_id,
                    "customerId": customer_id,
                    "name": "闭环测试客户",
                },
            })
        return create_order(payload, **self.actor)

    def test_unaccepted_order_workshop_tasks_are_visible_but_not_operational(self):
        """Planning tasks may exist before acceptance, but cannot consume capacity."""
        ensure_default_settings()
        order = self.create_order("WORKSHOP-ACCEPTANCE-GATE")
        product = order.products.get()
        task = create_workshop_task({
            "taskNo": "WS-ACCEPTANCE-GATE",
            "orderNo": order.order_no,
            "productNo": product.product_no,
            "workshop": "sheet",
            "processName": "接单前排产准备",
            "quantity": product.quantity,
            "unit": product.unit,
        }, **self.actor)
        serialized = serialize_workshop_task(task)
        self.assertFalse(serialized["canOperate"])
        self.assertEqual(serialized["operationHoldReason"], "关联订单尚未正式接单")
        resource = create_workshop_resource({
            "resourceNo": "WS-ACCEPTANCE-GATE-RESOURCE",
            "workshop": "sheet",
            "resourceType": "device",
            "name": "接单门禁测试设备",
            "capacity": 1,
        }, **self.actor)
        with self.assertRaisesRegex(DomainError, "尚未正式接单"):
            reserve_workshop_resource(task.task_no, {
                "resourceNo": resource.resource_no,
                "plannedStart": "2026-10-01T08:00:00+00:00",
                "plannedEnd": "2026-10-01T12:00:00+00:00",
            }, **self.actor)
        with self.assertRaisesRegex(DomainError, "尚未正式接单"):
            advance_workshop_task(task.task_no, "start", {}, **self.actor)
        with self.assertRaisesRegex(DomainError, "尚未正式接单"):
            reorder_workshop("sheet", [task.task_no], **self.actor)
        accept_order(order.order_no, **self.actor)
        task.refresh_from_db()
        self.assertTrue(serialize_workshop_task(task)["canOperate"])

    def test_new_product_defaults_to_no_split_and_can_enter_materials(self):
        """The prototype's ``none`` mode means an explicit no-split product."""
        order = self.create_order("DEFAULT-NO-SPLIT", order_type="internal", quantity=1)
        product = order.products.get()
        self.assertEqual(product.split_mode, "no_split")

        accept_order(order.order_no, **self.actor)
        transition_product(order.order_no, product.product_no, {
            "action": "inventory_call",
            "stepId": "purchase",
            "quantity": product.quantity,
        }, **self.actor)
        product.refresh_from_db()
        self.assertEqual(product.current_step, "assembly")

    def purchase_materials(self, order, product, *, split_item=None, suffix="MATERIAL"):
        payload = {
            "action": "purchase_order",
            "stepId": "purchase",
            "splitItemId": split_item.id if split_item else None,
            "quantity": split_item.quantity if split_item else product.quantity,
            "purchaseOrderNo": f"CG-{suffix}",
            "purchaseKind": "part",
            "supplier": "闭环零部件供应商甲",
            "requiredDate": "2026-10-01",
            "unitPrice": 100,
            "supplierQuotes": [
                {"supplier": "闭环零部件供应商甲", "unitPrice": 100},
                {"supplier": "闭环零部件供应商乙", "unitPrice": 105},
            ],
            "attachments": [f"{suffix}-order.pdf"],
        }
        transition_product(order.order_no, product.product_no, payload, **self.actor)
        purchase = product.execution_batches.get(action="purchase_order", detail__purchaseOrderNo=f"CG-{suffix}")
        transition_product(order.order_no, product.product_no, {
            "action": "purchase_arrival",
            "stepId": "purchase",
            "splitItemId": split_item.id if split_item else None,
            "purchaseBatchId": purchase.id,
            "quantity": purchase.quantity,
            "purchaseInspection": "到货检验合格",
            "attachments": [f"{suffix}-arrival.pdf"],
        }, **self.actor)
        return purchase

    def complete_workshop_task(self, task, *, resource_suffix="FLOW"):
        resource = create_workshop_resource({
            "resourceNo": f"WS-{resource_suffix}-{task.workshop}",
            "workshop": task.workshop,
            "resourceType": "group" if task.workshop == "assembly" else "device",
            "name": "装配1组" if task.workshop == "assembly" else f"{resource_suffix}-{task.get_workshop_display()}资源",
            "capacity": 1,
        }, **self.actor)
        reserve_workshop_resource(task.task_no, {
            "resourceNo": resource.resource_no,
            "plannedStart": "2026-10-02T08:00:00+00:00",
            "plannedEnd": "2026-10-02T17:00:00+00:00",
        }, **self.actor)
        advance_workshop_task(task.task_no, "start", {}, **self.actor)
        advance_workshop_task(task.task_no, "complete", {"completedQuantity": task.quantity}, **self.actor)
        advance_workshop_task(task.task_no, "inspect", {
            "conclusion": "检验合格",
            "attachments": [f"{resource_suffix}-inspection.pdf"],
        }, **self.actor)
        return advance_workshop_task(task.task_no, "handoff", {
            "note": "检验资料与实物交接完成",
            "attachments": [f"{resource_suffix}-handoff.pdf"],
        }, **self.actor)

    def approve_review(self, review):
        tasks = list(ContractApprovalTask.objects.filter(level__review=review).order_by("level__sequence"))
        for index, task in enumerate(tasks):
            review = decide_approval_task(task.id, "approve", f"第 {index + 1} 级同意", **self.actor)
        return review

    def complete_contract_payload(self, order, **overrides):
        product = order.products.first()
        payload = {
            "contractNo": "HT-20260812-99",
            "contractType": "standard",
            "signingUnit": "迈杰教育",
            "customerName": order.customer,
            "projectName": order.title,
            "proposedSignDate": "2026-08-12",
            "deliveryDate": "2026-12-20",
            "paymentTerms": "预付款30%，发货前付清",
            "paymentPlan": {"mode": "standard", "advancePercent": 30},
            "deliveryInfo": {"leadTimeText": "预付款到账后 25 天", "address": "闭环测试客户收货人", "packageRequirement": "标准包装", "transportRequirement": "物流运输"},
            "clauses": self.standard_clauses,
            "internalData": {"grossProfit": "50%", "reviewNote": "同意", "supplierPayment": "到货付款"},
            "fees": [{"name": name, "owner": "客户承担", "amount": 0} for name in ["运输费用", "卸货费用", "搬楼费用", "安装费用", "上门调试费用"]],
            "lines": [{
                "productNo": product.product_no,
                "productCode": product.product_no,
                "productName": product.name,
                "quantity": product.quantity,
                "unit": product.unit,
                "unitPrice": product.unit_price,
                "costPrice": product.cost_price,
                "taxRate": 13,
                "standardLeadDays": 25,
            }],
        }
        payload.update(overrides)
        return payload

    def approve_contract_workflow(self, order):
        for review in order.contract.reviews.filter(kind__in=["contract", "risk"]).exclude(stage_id="final"):
            self.approve_review(review)
        final = order.contract.reviews.get(kind="contract", stage_id="final")
        return self.approve_review(final)

    def execute_to_warehouse(self, order):
        product = order.products.get()
        set_product_split_mode(order.order_no, product.product_no, "no_split", **self.actor)
        transition_product(order.order_no, product.product_no, {
            "action": "inventory_call", "stepId": "purchase", "quantity": product.quantity,
        }, **self.actor)
        transition_product(order.order_no, product.product_no, {
            "action": "assembly_delivery", "stepId": "assembly", "quantity": product.quantity,
        }, **self.actor)
        transition_product(order.order_no, product.product_no, {
            "action": "inspection", "stepId": "quality", "quantity": product.quantity,
            "conclusion": "检验合格", "attachments": ["inspection.pdf"],
        }, **self.actor)
        transition_product(order.order_no, product.product_no, {
            "action": "warehouse_entry", "stepId": "warehouse", "quantity": product.quantity,
            "warehouse": "成品库 A-01", "receiptNo": f"RK-{order.order_no}",
            "attachments": ["warehouse.pdf"],
        }, **self.actor)
        product.refresh_from_db()
        return product

    def close_delivery(self, order, product):
        shipment = create_shipment({
            "orderNo": order.order_no,
            "shippingAddress": "闭环测试客户收货点",
            "feeOwner": "客户承担",
            "attachments": ["shipping.pdf"],
            "items": [{"productNo": product.product_no, "quantity": product.quantity}],
        }, **self.actor)
        item = shipment.items.get()
        confirm_arrival(shipment.shipment_no, {
            "receivedBy": "客户签收人",
            "receiptFiles": ["receipt.pdf"],
            "items": [{
                "id": item.id,
                "deliveredQuantity": product.quantity,
                "packageStatus": "包装完整",
                "arrivalNote": "数量无误",
            }],
        }, **self.actor)
        close_shipment(shipment.shipment_no, **self.actor)
        product.refresh_from_db()
        return shipment

    def complete_finance(self, order, product):
        invoice = create_finance_task("invoice", {
            "customer": order.customer,
            "invoiceType": "电子发票",
            "invoiceAttribute": "材料费",
            "items": [{"orderNo": order.order_no, "productNo": product.product_no, "amount": product.amount}],
        }, **self.actor)
        advance_finance_task(invoice.task_no, "start", {}, **self.actor)
        invoice_item = invoice.items.get()
        advance_finance_task(invoice.task_no, "execute", {
            "attachments": ["invoice.pdf"],
            "items": [{"id": invoice_item.id, "completedAmount": product.amount}],
            "detail": {"invoiceNo": "FP-CLOSE-001", "invoiceDate": "2026-08-12"},
        }, **self.actor)
        advance_finance_task(invoice.task_no, "handoff", {
            "attachments": ["invoice-handoff.pdf"],
            "detail": {"handoffDate": "2026-08-12", "handoffForm": "电子交接"},
        }, **self.actor)

        payment = create_finance_task("payment", {
            "customer": order.customer,
            "paymentMethod": "银行转账",
            "items": [{"orderNo": order.order_no, "productNo": product.product_no, "amount": product.amount}],
        }, **self.actor)
        receipt = create_receipt({
            "customer": order.customer,
            "amount": product.amount,
            "receivedAt": "2026-08-12T09:00:00+00:00",
            "bankReference": "BANK-CLOSE-001",
            "attachments": ["bank.pdf"],
        }, **self.actor)
        allocate_receipt(receipt.receipt_no, [{
            "orderNo": order.order_no,
            "productNo": product.product_no,
            "amount": product.amount,
        }], **self.actor)
        advance_finance_task(payment.task_no, "start", {}, **self.actor)
        payment_item = payment.items.get()
        advance_finance_task(payment.task_no, "execute", {
            "attachments": ["payment.pdf"],
            "items": [{"id": payment_item.id, "completedAmount": product.amount}],
        }, **self.actor)
        advance_finance_task(payment.task_no, "handoff", {
            "attachments": ["payment-handoff.pdf"],
            "detail": {"handoffDate": "2026-08-12", "handoffForm": "电子交接"},
        }, **self.actor)
        product.refresh_from_db()
        return receipt

    def fully_archive_internal_order(self, suffix="ARCHIVE"):
        order = self.create_order(suffix)
        accept_order(order.order_no, **self.actor)
        product = self.execute_to_warehouse(order)
        self.close_delivery(order, product)
        self.complete_finance(order, product)
        confirm_order_expenses(order.order_no, note="全部费用已核对", **self.actor)
        evidence = {key: f"{key}.pdf" for key in ["contract", "inspection", "logistics", "invoice", "payment", "acceptance"]}
        archive_order(order.order_no, note="闭环归档", evidence=evidence, **self.actor)
        order.refresh_from_db()
        return order

    def test_preorder_acceptance_and_later_contract_signing_keep_execution_progress(self):
        order = self.create_order("PREORDER", order_type="preorder")
        review = submit_preorder_review(order.order_no, {
            "reason": "客户要求提前备料",
            "conclusion": "客户承诺本月完成签约",
            "proofFiles": ["customer-promise.pdf"],
        }, **self.actor)
        self.approve_review(review)
        order.refresh_from_db()
        self.assertEqual(order.preorder_status, "approved")
        self.assertEqual(order.stage, "pool")
        accept_order(order.order_no, **self.actor)
        product = order.products.get()
        set_product_split_mode(order.order_no, product.product_no, "no_split", **self.actor)
        transition_product(order.order_no, product.product_no, {
            "action": "inventory_call", "stepId": "purchase", "quantity": 1,
        }, **self.actor)

        save_contract(order.order_no, self.complete_contract_payload(order, contractNo="HT-20260812-98"), **self.actor)
        submit_contract_review(order.order_no, **self.actor)
        self.approve_contract_workflow(order)
        sign_contract(order.order_no, {"signDate": "2026-08-12", "signedFiles": ["signed-contract.pdf"]}, **self.actor)
        order.refresh_from_db()
        product.refresh_from_db()
        self.assertEqual(order.stage, "running")
        self.assertEqual(order.acceptance_basis, "contract")
        self.assertEqual(order.preorder_data["convertedContractNo"], "HT-20260812-98")
        self.assertEqual(product.current_step, "purchase")
        self.assertEqual(product.execution_batches.get(action="inventory_call").cumulative_quantity, 1)

    def test_contract_products_and_signing_sync_every_related_order_field(self):
        ensure_default_settings()
        update_setting("product_catalog", {
            "categories": [{"id": "contract-sync", "label": "合同同步", "children": ["成品"]}],
            "products": [{
                "code": "CONTRACT-SYNC-P01", "name": "合同新增成品", "categoryId": "contract-sync",
                "subCategory": "成品", "brand": "迈杰", "unit": "套", "standardLeadDays": 18,
                "processHours": {"sheet": 2, "wood": 3, "assembly": 4},
            }],
        }, actor="合同同步测试")
        order = self.create_order("CONTRACT-SYNC", order_type="external")
        payload = self.complete_contract_payload(
            order,
            contractNo="HT-20260812-96",
            customerName="合同回写客户",
            customerContact="王老师",
            customerPhone="13800000000",
            customerAddress="杭州市合同地址",
            projectName="合同回写项目",
            deliveryDate="2026-11-30",
            paymentTerms="款到发货",
            deliveryInfo={
                "leadTimeText": "款到后18天",
                "address": "杭州市合同收货地址",
                "packageRequirement": "木箱包装",
                "transportRequirement": "专车送达",
            },
            attachments=["contract-draft.pdf"],
            lines=[{
                "productNo": "CONTRACT-SYNC-P01", "productCode": "CONTRACT-SYNC-P01",
                "productName": "合同新增成品", "specification": "MJ-SYNC", "productType": "custom",
                "quantity": 3, "unit": "套", "unitPrice": 1200, "costPrice": 700,
                "taxRate": 13, "standardLeadDays": 18, "description": "按确认图纸制作",
                "remark": "分批交付", "customFiles": ["drawing.pdf"],
            }],
            fees=[
                {
                    "name": "运输费用", "owner": "我方承担", "amount": 500,
                    "budgetDetail": {
                        "mode": "transport",
                        "formulaDetail": "50公里 × 10元/公里 = 500元",
                    },
                    "note": "按本次专车路程计算",
                },
                {"name": "卸货费用", "owner": "客户承担", "amount": 0},
                {"name": "搬楼费用", "owner": "我方承担", "amount": 200},
                {"name": "安装费用", "owner": "我方承担", "amount": 300},
                {"name": "上门调试费用", "owner": "客户承担", "amount": 0},
            ],
        )
        invalid_tax = deepcopy(payload)
        invalid_tax["lines"][0]["taxRate"] = 101
        with self.assertRaises(DomainError) as caught:
            save_contract(order.order_no, invalid_tax, **self.actor)
        self.assertEqual(caught.exception.code, "INVALID_TAX_RATE")
        invalid_lead_days = deepcopy(payload)
        invalid_lead_days["lines"][0]["standardLeadDays"] = "十八天"
        with self.assertRaises(DomainError) as caught:
            save_contract(order.order_no, invalid_lead_days, **self.actor)
        self.assertEqual(caught.exception.code, "INVALID_STANDARD_LEAD_DAYS")

        contract = save_contract(order.order_no, payload, **self.actor)
        self.assertFalse(order.products.filter(product_no=f"CLOSE-P-CONTRACT-SYNC").exists())
        product = order.products.get(product_no="CONTRACT-SYNC-P01")
        self.assertEqual(product.amount, Decimal("3600"))
        self.assertEqual(product.due_date.isoformat(), "2026-11-30")
        self.assertEqual(product.requirement, "按确认图纸制作")
        self.assertEqual(product.remark, "分批交付")
        self.assertEqual(product.attachments, ["drawing.pdf"])
        self.assertEqual(product.workshop_tasks.filter(derivation_key__isnull=False).count(), 3)
        line = contract.lines.get(product=product)
        self.assertEqual(line.specification, "MJ-SYNC")
        self.assertEqual(line.brand, "")
        self.assertEqual(line.tax_rate, Decimal("13"))
        self.assertEqual(line.standard_lead_days, 18)
        self.assertEqual(line.remark, "分批交付")
        freight_fee = contract.fees.get(name="运输费用")
        self.assertEqual(freight_fee.budget_detail["mode"], "transport")
        self.assertEqual(freight_fee.budget_detail["formulaDetail"], "50公里 × 10元/公里 = 500元")
        self.assertEqual(freight_fee.note, "按本次专车路程计算")
        order.refresh_from_db()
        self.assertEqual(order.total_amount, Decimal("3600"))
        self.assertEqual(order.cost_amount, Decimal("2100"))
        self.assertTrue(WorkflowRecord.objects.filter(order=order, action="save_contract").exists())

        submit_contract_review(order.order_no, **self.actor)
        self.approve_contract_workflow(order)
        sign_contract(order.order_no, {"signDate": "2026-08-12", "signedFiles": ["signed.pdf"]}, **self.actor)
        order.refresh_from_db()
        self.assertEqual(order.stage, "pool")
        self.assertEqual(order.current_step, "pending")
        self.assertEqual(order.title, "合同回写项目")
        # The CRM snapshot is authoritative for customer-facing documents;
        # the free-text contract field must not overwrite the selected CRM
        # customer's historical name.
        self.assertEqual(order.customer, "闭环测试客户")
        self.assertEqual(order.payment_terms, "款到发货")
        self.assertEqual(order.ship_date.isoformat(), "2026-11-30")
        self.assertEqual(order.shipping_requirements["address"], "杭州市合同收货地址")
        self.assertEqual(order.shipping_requirements["contact"], "王老师")
        self.assertEqual(order.shipping_requirements["installationFeeAmount"], 300.0)
        self.assertEqual(order.shipping_requirements["feeAmount"], 500.0)
        self.assertEqual(order.attachments, ["contract-draft.pdf", "signed.pdf"])

    def test_preorder_acceptance_locks_all_contract_product_execution_fields(self):
        order = self.create_order("PREORDER-PRODUCT-LOCK", order_type="preorder")
        review = submit_preorder_review(order.order_no, {
            "reason": "客户要求提前执行", "conclusion": "已确认", "proofFiles": ["promise.pdf"],
        }, **self.actor)
        self.approve_review(review)
        accept_order(order.order_no, **self.actor)
        payload = self.complete_contract_payload(order, contractNo="HT-20260812-95")
        save_contract(order.order_no, payload, **self.actor)
        changed = {**payload, "lines": [{**payload["lines"][0], "productName": "篡改名称", "unitPrice": 1}]}
        with self.assertRaises(DomainError) as caught:
            save_contract(order.order_no, changed, **self.actor)
        self.assertEqual(caught.exception.code, "ORDER_PRODUCTS_LOCKED")
        product = order.products.get()
        self.assertEqual(product.name, "闭环测试产品")
        self.assertEqual(product.unit_price, Decimal("1000"))

    def test_contract_product_with_business_relations_cannot_be_deleted(self):
        order = self.create_order("CONTRACT-DELETE-BLOCK", order_type="external")
        product = order.products.get()
        WorkflowRecord.objects.create(
            order=order, product=product, step_id="contract", action="business_reference", note="已有产品业务记录",
        )
        payload = self.complete_contract_payload(order, contractNo="HT-20260812-94")
        payload["lines"] = [{
            "productNo": "CONTRACT-DELETE-NEW", "productName": "替换产品", "quantity": 1,
            "unit": "套", "unitPrice": 100, "costPrice": 50,
        }]
        with self.assertRaises(DomainError) as caught:
            save_contract(order.order_no, payload, **self.actor)
        self.assertEqual(caught.exception.code, "CONTRACT_PRODUCT_DELETE_BLOCKED")
        self.assertTrue(order.products.filter(pk=product.pk).exists())
        self.assertFalse(order.products.filter(pk="CONTRACT-DELETE-NEW").exists())

    def test_contract_number_auto_generation_date_and_duplicate_validation(self):
        first = self.create_order("CONTRACT-NO-1", order_type="external")
        first_payload = self.complete_contract_payload(first, contractNo="", proposedSignDate="2026-09-01")
        first_contract = save_contract(first.order_no, first_payload, **self.actor)
        self.assertRegex(first_contract.contract_no, r"^HT-20260901-\d{2,}$")

        second = self.create_order("CONTRACT-NO-2", order_type="external")
        mismatch = self.complete_contract_payload(second, contractNo="HT-20260902-01", proposedSignDate="2026-09-01")
        with self.assertRaises(DomainError) as caught:
            save_contract(second.order_no, mismatch, **self.actor)
        self.assertEqual(caught.exception.code, "CONTRACT_NO_DATE_MISMATCH")
        duplicate = self.complete_contract_payload(second, contractNo=first_contract.contract_no, proposedSignDate="2026-09-01")
        with self.assertRaises(DomainError) as caught:
            save_contract(second.order_no, duplicate, **self.actor)
        self.assertEqual(caught.exception.code, "CONTRACT_NO_EXISTS")

    @patch("platform_auth.middleware.introspect_auth_token")
    def test_void_and_setting_http_permissions_use_verified_identity_not_payload_role(self, introspect):
        order = self.create_order("HTTP-PERMISSION", order_type="external")
        contract = save_contract(order.order_no, self.complete_contract_payload(order, contractNo="HT-20260812-93"), **self.actor)
        contract.status = "signed"
        contract.save(update_fields=["status", "updated_at"])
        AppPermissionRule.objects.create(
            permission="admin", scope_type="employee", target_id="app-admin", target_name="应用管理员",
        )
        identities = {
            "regular-token": {
                "userId": "regular-user", "name": "普通用户", "actorUserId": "regular-user",
                "canUseSystemAdmin": False, "claims": {"sub": "regular-user"},
            },
            "admin-token": {
                "userId": "app-admin", "name": "应用管理员", "actorUserId": "app-admin",
                "canUseSystemAdmin": False, "claims": {"sub": "app-admin"},
            },
        }
        introspect.side_effect = lambda token, **_kwargs: identities[token]

        forged = self.client.post(
            f"/api/production-order-new/orders/{order.order_no}/contract/void",
            data={"reason": "伪造角色申请", "role": "manager"},
            content_type="application/json",
            HTTP_AUTHORIZATION="Bearer regular-token",
        )
        self.assertEqual(forged.status_code, 403)
        self.assertEqual(forged.json()["code"], "CONTRACT_VOID_FORBIDDEN")
        contract.refresh_from_db()
        self.assertEqual(contract.status, "signed")

        accepted = self.client.post(
            f"/api/production-order-new/orders/{order.order_no}/contract/void",
            data={"reason": "管理员申请作废"},
            content_type="application/json",
            HTTP_AUTHORIZATION="Bearer admin-token",
        )
        self.assertEqual(accepted.status_code, 200, accepted.content.decode("utf-8"))
        contract.refresh_from_db()
        self.assertEqual(contract.status, "void_reviewing")
        self.assertTrue(WorkflowRecord.objects.filter(order=order, action="submit_contract_void").exists())

        denied_setting = self.client.put(
            "/api/production-order-new/business-settings/payment_methods",
            data={"value": ["伪造方式"]},
            content_type="application/json",
            HTTP_AUTHORIZATION="Bearer regular-token",
        )
        self.assertEqual(denied_setting.status_code, 403)
        self.assertEqual(denied_setting.json()["code"], "SETTING_FORBIDDEN")
        allowed_setting = self.client.put(
            "/api/production-order-new/business-settings/payment_methods",
            data={"value": ["银行转账", "现金"]},
            content_type="application/json",
            HTTP_AUTHORIZATION="Bearer admin-token",
        )
        self.assertEqual(allowed_setting.status_code, 200, allowed_setting.content.decode("utf-8"))
        self.assertEqual(allowed_setting.json()["item"]["value"], ["银行转账", "现金"])

    @patch("platform_auth.middleware.introspect_auth_token")
    @patch("production_order_new_api.api.crm_guards.verify_crm_customer_payload")
    def test_void_endpoints_preserve_legacy_orders_and_reject_mismatched_crm(self, verify_customer, introspect):
        """Void actions keep old records usable without opening a spoofing path."""
        introspect.return_value = {
            "userId": "void-manager",
            "name": "作废管理员",
            "actorUserId": "void-manager",
            "canUseSystemAdmin": False,
            "claims": {"sub": "void-manager", "businessRoles": ["manager"]},
        }

        legacy = self.create_order("VOID-LEGACY", order_type="external")
        legacy_contract = save_contract(
            legacy.order_no,
            self.complete_contract_payload(legacy, contractNo="HT-20260812-91"),
            **self.actor,
        )
        legacy_contract.status = "signed"
        legacy_contract.save(update_fields=["status", "updated_at"])
        response = self.client.post(
            f"/api/production-order-new/orders/{legacy.order_no}/contract/void",
            data={"reason": "历史合同作废"},
            content_type="application/json",
            HTTP_AUTHORIZATION="Bearer void-manager-token",
        )
        self.assertEqual(response.status_code, 200, response.content.decode("utf-8"))
        self.assertFalse(verify_customer.called)

        bound = self.create_order("VOID-BOUND", order_type="external")
        bound.crm_customer_id = "CRM-VOID-1"
        bound.crm_customer_snapshot = {
            "source": "crm",
            "id": "CRM-VOID-1",
            "customerId": "CRM-VOID-1",
            "name": bound.customer,
        }
        bound.save(update_fields=["crm_customer_id", "crm_customer_snapshot", "updated_at"])
        bound_contract = save_contract(
            bound.order_no,
            self.complete_contract_payload(
                bound,
                contractNo="HT-20260812-90",
                crmCustomerId="CRM-VOID-1",
                crmCustomerSnapshot=bound.crm_customer_snapshot,
            ),
            **self.actor,
        )
        bound_contract.status = "signed"
        bound_contract.save(update_fields=["status", "updated_at"])

        def spoofed_verification(payload, *_args, **_kwargs):
            return {
                **payload,
                "crmCustomerId": "CRM-VOID-2",
                "crmCustomerSnapshot": {
                    "source": "crm",
                    "id": "CRM-VOID-2",
                    "customerId": "CRM-VOID-2",
                    "name": "伪造客户",
                },
                "customer": "伪造客户",
                "customerName": "伪造客户",
            }

        verify_customer.side_effect = spoofed_verification
        response = self.client.post(
            f"/api/production-order-new/orders/{bound.order_no}/contract/void",
            data={
                "reason": "不应接受的客户引用",
                "crmCustomerId": "CRM-VOID-2",
                "crmCustomerSnapshot": {"id": "CRM-VOID-2", "name": "伪造客户"},
            },
            content_type="application/json",
            HTTP_AUTHORIZATION="Bearer void-manager-token",
        )
        self.assertEqual(response.status_code, 409, response.content.decode("utf-8"))
        self.assertEqual(response.json()["code"], "CRM_CUSTOMER_MISMATCH")
        bound_contract.refresh_from_db()
        self.assertEqual(bound_contract.status, "signed")

        preorder = self.create_order("PREORDER-VOID-BOUND", order_type="external")
        preorder.crm_customer_id = "CRM-VOID-1"
        preorder.crm_customer_snapshot = bound.crm_customer_snapshot
        preorder.preorder_status = "approved"
        preorder.save(update_fields=["crm_customer_id", "crm_customer_snapshot", "preorder_status", "updated_at"])
        save_contract(
            preorder.order_no,
            self.complete_contract_payload(
                preorder,
                contractNo="HT-20260812-89",
                crmCustomerId="CRM-VOID-1",
                crmCustomerSnapshot=preorder.crm_customer_snapshot,
            ),
            **self.actor,
        )
        response = self.client.post(
            f"/api/production-order-new/orders/{preorder.order_no}/preorder/void",
            data={
                "reason": "预订单客户引用不一致",
                "crmCustomerId": "CRM-VOID-2",
                "crmCustomerSnapshot": {"id": "CRM-VOID-2", "name": "伪造客户"},
            },
            content_type="application/json",
            HTTP_AUTHORIZATION="Bearer void-manager-token",
        )
        self.assertEqual(response.status_code, 409, response.content.decode("utf-8"))
        self.assertEqual(response.json()["code"], "CRM_CUSTOMER_MISMATCH")

    @patch("platform_auth.middleware.introspect_auth_token")
    def test_http_contract_approval_requires_verified_assignee_or_role(self, introspect):
        order = self.create_order("HTTP-APPROVAL", order_type="external")
        save_contract(order.order_no, self.complete_contract_payload(order, contractNo="HT-20260812-92"), **self.actor)
        submit_contract_review(order.order_no, **self.actor)
        task = ContractApprovalTask.objects.filter(
            level__review__contract__order=order,
            level__review__kind="contract",
            level__review__stage_id="type",
        ).order_by("level__sequence").first()
        identities = {
            "regular-token": {
                "userId": "regular-user", "name": "普通用户", "actorUserId": "regular-user",
                "canUseSystemAdmin": False, "claims": {"sub": "regular-user"},
            },
            "handler-token": {
                "userId": "handler-user", "name": "组长审批人", "actorUserId": "handler-user",
                "canUseSystemAdmin": False, "claims": {"sub": "handler-user", "productionOrderRoles": ["handler"]},
            },
        }
        introspect.side_effect = lambda token, **_kwargs: identities[token]
        path = f"/api/production-order-new/contract-approval/tasks/{task.id}"

        denied = self.client.post(
            path,
            data={"decision": "approve", "note": "试图越权审批", "role": "handler"},
            content_type="application/json",
            HTTP_AUTHORIZATION="Bearer regular-token",
        )
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(denied.json()["code"], "APPROVAL_FORBIDDEN")
        task.refresh_from_db()
        self.assertEqual(task.status, "pending")

        accepted = self.client.post(
            path,
            data={"decision": "approve", "note": "组长同意"},
            content_type="application/json",
            HTTP_AUTHORIZATION="Bearer handler-token",
        )
        self.assertEqual(accepted.status_code, 200, accepted.content.decode("utf-8"))
        task.refresh_from_db()
        self.assertEqual(task.status, "approved")
        self.assertEqual(task.action_by, "组长审批人")

    @patch("platform_auth.middleware.introspect_auth_token")
    def test_configured_real_approval_assignee_can_approve_without_token_role(self, introspect):
        ensure_default_settings()
        update_setting("contract_approval", {
            "sameLevelRule": "多人同级时需全部同意",
            "multiLevelRule": "逐级审批，所有级别通过后生效",
            "allowEscalation": True,
            "defaultLevels": [{
                "code": "configured-handler", "name": "指定审批", "approvers": "指定审批人", "mode": "实名审批",
                "assignees": [{"id": "real-approver", "name": "真实审批人"}],
            }],
        }, actor="设置管理员")
        order = self.create_order("REAL-APPROVER", order_type="external")
        save_contract(order.order_no, self.complete_contract_payload(order, contractNo="HT-20260812-93"), **self.actor)
        submit_contract_review(order.order_no, **self.actor)
        task = ContractApprovalTask.objects.filter(
            level__review__contract__order=order,
            level__review__kind="contract",
            level__review__stage_id="type",
        ).get()
        self.assertEqual(task.assignee_id, "real-approver")
        introspect.return_value = {
            "userId": "real-approver", "name": "真实审批人", "actorUserId": "real-approver",
            "canUseSystemAdmin": False, "claims": {"sub": "real-approver"},
        }
        accepted = self.client.post(
            f"/api/production-order-new/contract-approval/tasks/{task.id}",
            data={"decision": "approve", "note": "实名审批同意"},
            content_type="application/json",
            HTTP_AUTHORIZATION="Bearer real-assignee-token",
        )
        self.assertEqual(accepted.status_code, 200, accepted.content.decode("utf-8"))
        task.refresh_from_db()
        self.assertEqual(task.status, "approved")
        self.assertEqual(task.action_by, "真实审批人")

    def test_supplier_owned_contract_fee_without_budget_blocks_submission(self):
        order = self.create_order("FEE-BUDGET", order_type="external")
        payload = self.complete_contract_payload(order, contractNo="HT-20260812-94")
        payload["fees"][0] = {"name": "运输费用", "owner": "我方承担", "amount": None}
        save_contract(order.order_no, payload, **self.actor)
        with self.assertRaisesRegex(DomainError, "运输费用承担方或预算"):
            submit_contract_review(order.order_no, **self.actor)

    def test_contract_stages_all_risks_final_review_and_content_invalidation(self):
        order = self.create_order("CONTRACT-RISK", order_type="external")
        product = order.products.get()
        changed_clauses = {**self.standard_clauses, "breach": "变更后的违约责任，由双方另行确认。"}
        payload = self.complete_contract_payload(
            order,
            contractType="nonstandard",
            proposedSignDate="2026-08-12",
            deliveryDate="2026-08-20",
            paymentTerms="月结30天，验收后付款",
            paymentPlan={"mode": "manual", "manualTerm": "月结30天，验收后付款"},
            clauses=changed_clauses,
            attachments=["external-contract.pdf"],
            fees=[
                {"name": name, "owner": "我方承担" if name == "安装费用" else "客户承担", "amount": 300 if name == "安装费用" else 0}
                for name in ["运输费用", "卸货费用", "搬楼费用", "安装费用", "上门调试费用"]
            ],
            lines=[{
                "productNo": product.product_no,
                "productCode": product.product_no,
                "productName": product.name,
                "productType": "custom",
                "quantity": product.quantity,
                "unit": product.unit,
                "unitPrice": 400,
                "costPrice": 500,
                "taxRate": 13,
                "standardLeadDays": 25,
                "description": "按客户图纸定制",
                "customFiles": ["customer-drawing.pdf"],
            }],
        )
        save_contract(order.order_no, payload, **self.actor)
        submit_contract_review(order.order_no, **self.actor)
        risk_ids = set(ContractReview.objects.filter(contract__order=order, kind="risk").values_list("stage_id", flat=True))
        self.assertEqual(risk_ids, {
            "risk_low_price", "risk_custom_files", "risk_fees", "risk_delivery",
            "risk_payment", "risk_clauses", "risk_profit", "risk_nonstandard",
        })
        final = ContractReview.objects.get(contract__order=order, kind="contract", stage_id="final")
        final_first_task = ContractApprovalTask.objects.filter(level__review=final).order_by("level__sequence").first()
        with self.assertRaisesRegex(DomainError, "前七阶段"):
            decide_approval_task(final_first_task.id, "approve", "试图提前终审", **self.actor)

        self.approve_contract_workflow(order)
        order.contract.refresh_from_db()
        self.assertEqual(order.contract.status, "approved")

        return_contract_stage(order.order_no, "products", "客户调整产品价格", **self.actor)
        changed_payload = {**payload, "lines": [{**payload["lines"][0], "unitPrice": 450}]}
        save_contract(order.order_no, changed_payload, **self.actor)
        product_review = ContractReview.objects.get(contract__order=order, kind="contract", stage_id="products")
        price_review = ContractReview.objects.get(contract__order=order, kind="risk", stage_id="risk_low_price")
        final.refresh_from_db()
        order.contract.refresh_from_db()
        self.assertEqual(product_review.status, "rejected")
        self.assertEqual(price_review.status, "rejected")
        self.assertEqual(final.status, "rejected")
        self.assertEqual(order.contract.status, "rejected")
        self.assertTrue(WorkflowRecord.objects.filter(order=order, action="invalidate_review").exists())

    def test_contract_review_snapshot_covers_product_custom_bom_attachments_and_splits(self):
        """Final and product-stage approvals must include execution content."""
        order = self.create_order("CONTRACT-SNAPSHOT-CONTENT", order_type="external")
        product = order.products.get()
        bom = {
            "bomNo": "BOM-SNAPSHOT-01",
            "treeRows": [{"materialCode": "MAT-SNAPSHOT-01", "quantity": 2}],
        }
        custom_requirements = {
            "size": "1200x600",
            "function": "支持双路输入",
            "files": ["custom-requirement.pdf"],
            "bom": bom,
            "catalogSnapshot": {"code": "CAT-SNAPSHOT-01", "bom": bom},
        }
        payload = self.complete_contract_payload(
            order,
            lines=[{
                "productNo": product.product_no,
                "productCode": product.product_no,
                "productName": product.name,
                "productType": "custom",
                "quantity": product.quantity,
                "unit": product.unit,
                "unitPrice": product.unit_price,
                "costPrice": product.cost_price,
                "taxRate": 13,
                "standardLeadDays": 25,
                "description": "按客户图纸定制",
                "customFiles": ["custom-requirement.pdf"],
                "customRequirements": custom_requirements,
            }],
            attachments=["contract-attachment.pdf"],
        )
        save_contract(order.order_no, payload, **self.actor)
        product.refresh_from_db()
        product.process_hours = {"sheet": 2.0, "wood": 1.5, "assembly": 3.0}
        product.save(update_fields=["process_hours", "updated_at"])
        replace_product_splits(order.order_no, product.product_no, [{
            "splitNo": "CLOSE-SNAPSHOT-SPLIT-01",
            "category": "module",
            "code": "MOD-SNAPSHOT-01",
            "name": "快照部件",
            "source": "BOM 清单",
            "quantity": 1,
            "unit": "件",
            "processHours": {"sheet": 1, "wood": 0, "assembly": 1},
            "drawings": ["split-drawing.pdf"],
        }], **self.actor)
        split = product.split_items.get()
        split.extra = {"bom": bom, "catalogSnapshot": {"code": "MOD-SNAPSHOT-01"}}
        split.save(update_fields=["extra", "updated_at"])

        submit_contract_review(order.order_no, **self.actor)
        product_review = ContractReview.objects.get(
            contract__order=order,
            kind="contract",
            stage_id="products",
        )
        final_review = ContractReview.objects.get(
            contract__order=order,
            kind="contract",
            stage_id="final",
        )
        for review in (product_review, final_review):
            line = review.content_snapshot[0] if review is product_review else review.content_snapshot["lines"][0]
            self.assertEqual(line["customRequirements"]["size"], "1200x600")
            self.assertEqual(line["attachments"], ["custom-requirement.pdf"])
            self.assertEqual(line["bom"], bom)
            self.assertEqual(line["processHours"]["sheet"], 2.0)
            self.assertEqual(line["splitItems"][0]["splitNo"], "CLOSE-SNAPSHOT-SPLIT-01")
            self.assertEqual(line["splitItems"][0]["extra"]["bom"], bom)
        self.assertEqual(final_review.content_snapshot["attachments"], ["contract-attachment.pdf"])

    def test_contract_return_only_unlocks_matching_source_and_internal_change_invalidates_final(self):
        order = self.create_order("CONTRACT-INTERNAL", order_type="external")
        payload = self.complete_contract_payload(order)
        save_contract(order.order_no, payload, **self.actor)
        submit_contract_review(order.order_no, **self.actor)
        self.approve_contract_workflow(order)

        return_contract_stage(order.order_no, "risk_profit", "重新核对内部毛利", **self.actor)
        # Returning the risk stage unlocks its source (internal data) only.
        # A stale/free-text customer name is normalized back to the CRM
        # snapshot and must not become a cross-stage edit.
        save_contract(order.order_no, {**payload, "customerName": "试图跨阶段修改", "internalData": {**payload["internalData"], "grossProfit": "45%"}}, **self.actor)
        order.contract.refresh_from_db()
        self.assertEqual(order.contract.customer_name, order.customer)
        self.assertEqual(order.contract.crm_customer_id, order.crm_customer_id)

        save_contract(order.order_no, {**payload, "internalData": {**payload["internalData"], "grossProfit": "45%"}}, **self.actor)
        profit = ContractReview.objects.get(contract__order=order, kind="risk", stage_id="risk_profit")
        final = ContractReview.objects.get(contract__order=order, kind="contract", stage_id="final")
        self.assertEqual(profit.status, "rejected")
        self.assertEqual(final.status, "rejected")

    def test_settings_drive_order_plans_catalog_bom_and_workshop_completion_threshold(self):
        ensure_default_settings()
        update_setting("internal_order_attributes", ["测试内部属性"], actor="设置测试员")
        with self.assertRaisesRegex(DomainError, "不在当前设置"):
            self.create_order("SETTING-OLD")
        update_setting("workflow_timing", {
            "standardDays": {step: 1 for step in ["contract", "pending", "purchase", "assembly", "quality", "warehouse", "shipping", "invoice", "payment", "expense", "archive"]},
            "reminderDays": [2, 1],
            "statisticalYears": [2026, 2027],
        }, actor="设置测试员")
        update_setting("product_catalog", {
            "categories": [{"id": "cabinet", "label": "柜体", "children": ["定制柜体"]}],
            "products": [{
                "code": "BOM-SETTING-01", "name": "设置 BOM 柜体", "categoryId": "cabinet", "subCategory": "定制柜体", "brand": "迈杰", "unit": "套", "standardLeadDays": 18,
                "processHours": {"sheet": 2, "wood": 3, "assembly": 4},
            }],
        }, actor="设置测试员")
        update_setting("workshop_capacity", {
            "sheet": {"totalStaff": 8, "dailyHours": 8, "continuationDays": 0.5},
            "wood": {"totalStaff": 6, "dailyHours": 8, "continuationDays": 0.5},
            "assembly": {"totalStaff": 10, "dailyHours": 8, "groups": ["装配1组"]},
            "completionRatio": {"minPercent": 95, "maxPercent": 105},
        }, actor="设置测试员")
        order = create_order({
            "orderNo": "CLOSE-SETTING-DRIVEN", "title": "设置驱动订单", "customer": "内部需求", "orderType": "internal", "internalAttribute": "测试内部属性",
            "shipDate": "2026-12-20", "products": [{"productNo": "BOM-SETTING-01", "name": "设置 BOM 柜体", "quantity": 10, "unit": "套"}],
        }, **self.actor)
        product = order.products.get()
        self.assertEqual(product.workshop_tasks.filter(derivation_key__isnull=False).count(), 3)
        self.assertTrue(all(stage.planned_date for stage in order.workflow_stages.all()))
        accept_order(order.order_no, **self.actor)
        set_product_split_mode(order.order_no, product.product_no, "no_split", **self.actor)
        transition_product(order.order_no, product.product_no, {
            "action": "inventory_call", "stepId": "purchase", "quantity": product.quantity,
        }, **self.actor)
        assembly = product.workshop_tasks.get(workshop="assembly")
        resource = create_workshop_resource({"resourceNo": "SETTING-GROUP", "workshop": "assembly", "resourceType": "group", "name": "装配1组", "capacity": 1}, **self.actor)
        reserve_workshop_resource(assembly.task_no, {"resourceNo": resource.resource_no, "plannedStart": "2026-10-01T08:00:00+00:00", "plannedEnd": "2026-10-05T00:00:00+00:00"}, **self.actor)
        advance_workshop_task(assembly.task_no, "start", {}, **self.actor)
        with self.assertRaisesRegex(DomainError, "上限"):
            advance_workshop_task(assembly.task_no, "complete", {"completedQuantity": 10.5}, **self.actor)
        advance_workshop_task(assembly.task_no, "complete", {"completedQuantity": 9.5}, **self.actor)
        assembly.refresh_from_db()
        self.assertEqual(assembly.status, "inspection")
        advance_workshop_task(assembly.task_no, "inspect", {"conclusion": "检验合格", "attachments": ["setting-inspection.pdf"]}, **self.actor)
        assembly.refresh_from_db()
        self.assertEqual(assembly.status, "completed")

    def test_catalog_bom_and_workshop_capacity_keep_authoritative_snapshot_history(self):
        ensure_default_settings()
        update_setting("product_catalog", {
            "categories": [{"id": "settings-catalog", "label": "设置产品", "children": ["柜体"]}],
            "products": [{
                "code": "SETTINGS-CATALOG-01",
                "name": "设置权威柜体",
                "categoryId": "settings-catalog",
                "subCategory": "柜体",
                "brand": "迈杰",
                "unit": "套",
                "standardLeadDays": 16,
                "processHours": {"sheet": 2, "wood": 0, "assembly": 0},
            }],
        }, actor="设置测试员")
        update_setting("workshop_capacity", {
            "sheet": {"totalStaff": 2, "dailyHours": 5, "continuationDays": 0.5},
            "wood": {"totalStaff": 1, "dailyHours": 6, "continuationDays": 0.25},
            "assembly": {"totalStaff": 3, "dailyHours": 7, "groups": ["设置装配组"]},
            "completionRatio": {"minPercent": 100, "maxPercent": 105},
        }, actor="设置测试员")
        with self.assertRaisesRegex(DomainError, "产品库选择"):
            create_order({
                "orderNo": "SETTINGS-CATALOG-INVALID",
                "title": "非法产品库订单",
                "customer": "内部需求",
                "orderType": "internal",
                "internalAttribute": "内部研发",
                "products": [{"productNo": "FORGED-CODE", "name": "伪造产品", "quantity": 1}],
            }, **self.actor)

        order = create_order({
            "orderNo": "SETTINGS-CATALOG-CLOSED",
            "title": "设置权威订单",
            "customer": "内部需求",
            "orderType": "internal",
            "internalAttribute": "内部研发",
            "products": [{
                "productNo": "SETTINGS-CATALOG-01",
                "name": "订单内修改名称",
                "unit": "箱",
                "quantity": 4,
                "processHours": {"sheet": 99, "wood": 99, "assembly": 99},
            }],
        }, **self.actor)
        product = order.products.get()
        task = product.workshop_tasks.get(workshop="sheet")
        self.assertEqual(product.name, "订单内修改名称")
        self.assertEqual(product.unit, "箱")
        self.assertEqual(product.process_hours, {"sheet": 2.0, "wood": 0.0, "assembly": 0.0})
        self.assertEqual(product.custom_requirements["catalogSnapshot"]["standardLeadDays"], 16)
        self.assertEqual(task.detail["capacitySnapshot"], {
            "workshop": "sheet",
            "totalStaff": 2,
            "dailyHours": 5.0,
            "groups": [],
            "continuationDays": 0.5,
            "standardHoursPerUnit": 2.0,
            "quantity": 4.0,
            "estimatedHours": 8.0,
            "productionDays": 0.8,
            "estimatedDays": 1.3,
        })

        first_resource = create_workshop_resource({
            "resourceNo": "SETTINGS-SHEET-01",
            "workshop": "sheet",
            "resourceType": "device",
            "name": "设置钣金设备一",
            "capacity": 2,
        }, **self.actor)
        second_resource = create_workshop_resource({
            "resourceNo": "SETTINGS-SHEET-02",
            "workshop": "sheet",
            "resourceType": "device",
            "name": "设置钣金设备二",
            "capacity": 1,
        }, **self.actor)
        self.assertEqual(first_resource.daily_hours, Decimal("5"))
        accept_order(order.order_no, **self.actor)
        set_product_split_mode(order.order_no, product.product_no, "no_split", **self.actor)
        self.purchase_materials(order, product, suffix="SETTINGS-CAPACITY")
        reserve_workshop_resource(task.task_no, {
            "resourceNo": first_resource.resource_no,
            "plannedStart": "2026-10-01T08:00:00+00:00",
            "plannedEnd": "2026-10-01T10:00:00+00:00",
            "quantity": 2,
        }, **self.actor)
        task.refresh_from_db()
        self.assertFalse(task.detail["capacityPlan"]["fullyScheduled"])
        with self.assertRaisesRegex(DomainError, "尚未覆盖"):
            advance_workshop_task(task.task_no, "start", {}, **self.actor)
        with self.assertRaisesRegex(DomainError, "超过车间设置"):
            reserve_workshop_resource(task.task_no, {
                "resourceNo": second_resource.resource_no,
                "plannedStart": "2026-10-01T09:00:00+00:00",
                "plannedEnd": "2026-10-01T11:00:00+00:00",
                "quantity": 1,
            }, **self.actor)
        reserve_workshop_resource(task.task_no, {
            "resourceNo": first_resource.resource_no,
            "plannedStart": "2026-10-01T10:00:00+00:00",
            "plannedEnd": "2026-10-01T12:00:00+00:00",
            "quantity": 2,
        }, **self.actor)
        task.refresh_from_db()
        self.assertTrue(task.detail["capacityPlan"]["fullyScheduled"])
        self.assertEqual(task.detail["capacityPlan"]["scheduledHours"], 8.0)
        self.assertEqual(task.expected_finish.isoformat(), "2026-10-02T00:00:00+00:00")

        update_setting("product_catalog", {
            "categories": [{"id": "settings-catalog", "label": "设置产品", "children": ["柜体"]}],
            "products": [{
                "code": "SETTINGS-CATALOG-01", "name": "后来改名柜体", "categoryId": "settings-catalog",
                "subCategory": "柜体", "brand": "新品牌", "unit": "件", "standardLeadDays": 30,
                "processHours": {"sheet": 6, "wood": 0, "assembly": 0},
            }],
        }, actor="设置测试员")
        update_setting("workshop_capacity", {
            "sheet": {"totalStaff": 1, "dailyHours": 2, "continuationDays": 1},
            "wood": {"totalStaff": 1, "dailyHours": 2, "continuationDays": 1},
            "assembly": {"totalStaff": 1, "dailyHours": 2, "groups": ["新装配组"]},
            "completionRatio": {"minPercent": 100, "maxPercent": 105},
        }, actor="设置测试员")
        product.refresh_from_db()
        task.refresh_from_db()
        first_resource.refresh_from_db()
        self.assertEqual(product.name, "订单内修改名称")
        self.assertEqual(product.process_hours["sheet"], 2.0)
        self.assertEqual(task.detail["capacitySnapshot"]["estimatedDays"], 1.3)
        self.assertEqual(first_resource.daily_hours, Decimal("5"))
        with self.assertRaisesRegex(DomainError, "当前车间设置"):
            create_workshop_resource({
                "resourceNo": "SETTINGS-OLD-ASSEMBLY-GROUP",
                "workshop": "assembly",
                "resourceType": "group",
                "name": "设置装配组",
            }, **self.actor)
        current_group = create_workshop_resource({
            "resourceNo": "SETTINGS-CURRENT-ASSEMBLY-GROUP",
            "workshop": "assembly",
            "resourceType": "group",
            "name": "新装配组",
        }, **self.actor)
        self.assertEqual(current_group.daily_hours, Decimal("2"))

    def test_internal_orders_reusing_catalog_product_get_distinct_order_line_numbers(self):
        ensure_default_settings()
        update_setting("product_catalog", {
            "categories": [{"id": "reuse-catalog", "label": "可复用产品", "children": ["标准"]}],
            "products": [{
                "code": "REUSE-CATALOG-01",
                "name": "可复用目录产品",
                "categoryId": "reuse-catalog",
                "subCategory": "标准",
                "brand": "迈杰",
                "unit": "套",
                "processHours": {},
            }],
        }, actor="设置测试员")
        first = create_order({
            "orderNo": "REUSE-CATALOG-ORDER-01",
            "title": "复用目录产品订单一",
            "customer": "内部需求",
            "orderType": "internal",
            "internalAttribute": "内部研发",
            "products": [{
                "productNo": "REUSE-CATALOG-ORDER-01-P01",
                "productCode": "REUSE-CATALOG-01",
                "quantity": 1,
            }],
        }, **self.actor)
        second = create_order({
            "orderNo": "REUSE-CATALOG-ORDER-02",
            "title": "复用目录产品订单二",
            "customer": "内部需求",
            "orderType": "internal",
            "internalAttribute": "内部研发",
            "products": [{
                "productNo": "REUSE-CATALOG-ORDER-02-P01",
                "productCode": "REUSE-CATALOG-01",
                "quantity": 2,
            }],
        }, **self.actor)
        first_product = first.products.get()
        second_product = second.products.get()
        self.assertNotEqual(first_product.product_no, second_product.product_no)
        self.assertEqual(first_product.custom_requirements["catalogSnapshot"]["code"], "REUSE-CATALOG-01")
        self.assertEqual(second_product.custom_requirements["catalogSnapshot"]["code"], "REUSE-CATALOG-01")

    def test_removed_setting_option_keeps_historical_value_and_rejects_new_records(self):
        ensure_default_settings()
        historical = create_finance_task("invoice", {
            "nonOrder": True,
            "customer": "历史属性客户",
            **self.crm_customer_payload("历史属性客户", "CRM-HISTORICAL-ATTRIBUTE"),
            "businessDate": "2026-08-12",
            "invoiceType": "电子发票",
            "invoiceAttribute": "服务费",
            "items": [{
                "name": "历史服务项目",
                "quantity": 1,
                "unit": "项",
                "unitPrice": 200,
                "amount": 200,
                "taxRate": 6,
            }],
        }, **self.actor)

        update_setting("invoice_attributes", ["材料费", "其他"], actor="设置测试员")
        historical.refresh_from_db()
        self.assertEqual(historical.invoice_attribute, "服务费")

        with self.assertRaises(DomainError) as caught:
            create_finance_task("invoice", {
                "nonOrder": True,
                "customer": "新属性客户",
                **self.crm_customer_payload("新属性客户", "CRM-NEW-ATTRIBUTE"),
                "businessDate": "2026-08-12",
                "invoiceType": "电子发票",
                "invoiceAttribute": "服务费",
                "items": [{
                    "name": "新服务项目",
                    "quantity": 1,
                    "unit": "项",
                    "unitPrice": 200,
                    "amount": 200,
                    "taxRate": 6,
                }],
            }, **self.actor)
        self.assertEqual(caught.exception.code, "INVALID_INVOICE_ATTRIBUTE")
        self.assertEqual(FinanceTask.objects.filter(customer="新属性客户").count(), 0)

    def test_order_and_contract_option_consumers_preserve_history_and_reject_removed_values(self):
        order = self.create_order("OPTION-CONSUMERS", order_type="external")
        late_contract_order = self.create_order("OPTION-LATE-CONTRACT", order_type="external")
        payload = self.complete_contract_payload(
            order,
            signingUnit="迈杰教育",
            paymentTerms="款到发货",
            paymentPlan={"mode": "preset", "source": "preset", "presetTerm": "款到发货"},
        )
        payload["lines"][0]["productType"] = "standard"
        payload["fees"][0].update({"owner": "我方承担", "amount": 100})
        save_contract(order.order_no, payload, **self.actor)

        update_setting("payment_terms", ["月结30天"], actor="设置测试员")
        update_setting("contract_signing_units", ["宝诺智能"], actor="设置测试员")
        update_setting("contract_product_types", ["定制产品"], actor="设置测试员")
        update_setting("contract_fee_owners", ["客户承担", "费用暂不确定"], actor="设置测试员")
        update_setting("contract_payment_terms", ["月结30天"], actor="设置测试员")

        update_order(order.order_no, {"note": "只修改备注，保留历史付款方式"}, **self.actor)
        order.refresh_from_db()
        self.assertEqual(order.payment_terms, "按合同节点付款")

        historical_payload = deepcopy(payload)
        historical_payload["projectName"] = "仅修改项目名称"
        contract = save_contract(order.order_no, historical_payload, **self.actor)
        self.assertEqual(contract.signing_unit, "迈杰教育")
        self.assertEqual(contract.payment_terms, "款到发货")
        self.assertEqual(contract.lines.get().product_type, "standard")
        self.assertEqual(contract.fees.get(name="运输费用").owner, "我方承担")

        invalid_signing = deepcopy(historical_payload)
        invalid_signing["signingUnit"] = "优学时代"
        with self.assertRaises(DomainError) as caught:
            save_contract(order.order_no, invalid_signing, **self.actor)
        self.assertEqual(caught.exception.code, "INVALID_CONTRACT_SIGNING_UNIT")

        invalid_payment = deepcopy(historical_payload)
        invalid_payment["paymentTerms"] = "按合同节点付款"
        invalid_payment["paymentPlan"] = {"mode": "preset", "source": "preset", "presetTerm": "按合同节点付款"}
        with self.assertRaises(DomainError) as caught:
            save_contract(order.order_no, invalid_payment, **self.actor)
        self.assertEqual(caught.exception.code, "INVALID_CONTRACT_PAYMENT_TERMS")

        late_payload = self.complete_contract_payload(
            late_contract_order,
            contractNo="HT-20260812-98",
            signingUnit="宝诺智能",
        )
        late_payload["lines"][0]["productType"] = "standard"
        with self.assertRaises(DomainError) as caught:
            save_contract(late_contract_order.order_no, late_payload, **self.actor)
        self.assertEqual(caught.exception.code, "INVALID_CONTRACT_PRODUCT_TYPE")
        self.assertFalse(hasattr(late_contract_order, "contract"))

        with self.assertRaises(DomainError) as caught:
            create_order({
                "orderNo": "CLOSE-OPTION-REMOVED",
                "title": "已移除付款方式",
                "customer": "闭环测试客户",
                "orderType": "external",
                **self.crm_customer_payload("闭环测试客户", "CRM-CLOSURE-OPTION-REMOVED"),
                "paymentTerms": "款到发货",
                "products": [{"name": "测试产品", "quantity": 1, "unit": "件"}],
            }, **self.actor)
        self.assertEqual(caught.exception.code, "INVALID_PAYMENT_TERMS")
        self.assertFalse(ProductionOrder.objects.filter(order_no="CLOSE-OPTION-REMOVED").exists())

        with self.assertRaises(DomainError) as caught:
            update_setting("contract_product_types", ["服务产品"], actor="设置测试员")
        self.assertEqual(caught.exception.code, "INVALID_SETTING_VALUE")

        defaulted = create_order({
            "orderNo": "CLOSE-OPTION-DEFAULT",
            "title": "默认当前付款方式",
            "customer": "闭环测试客户",
            "orderType": "external",
            **self.crm_customer_payload("闭环测试客户", "CRM-CLOSURE-OPTION-DEFAULT"),
            "products": [{"name": "测试产品", "quantity": 1, "unit": "件", "productType": "custom"}],
        }, **self.actor)
        self.assertEqual(defaulted.payment_terms, "月结30天")

    def test_non_order_shipment_content_mode_uses_settings_and_persists_history(self):
        shipment = create_shipment({
            "kind": "non_order",
            "customer": "内容类型客户",
            **self.crm_customer_payload("内容类型客户", "CRM-CONTENT-LEGACY"),
            "shippingAddress": "内容类型收货地址",
            "contentMode": "售后补寄",
            "items": [{"productName": "补寄配件", "quantity": 2, "unit": "件"}],
        }, **self.actor)
        self.assertEqual(shipment.items.get().content_mode, "售后补寄")

        update_setting("non_order_shipment_content_modes", ["样品寄送"], actor="设置测试员")
        shipment.refresh_from_db()
        self.assertEqual(shipment.items.get().content_mode, "售后补寄")

        with self.assertRaises(DomainError) as caught:
            create_shipment({
                "kind": "non_order",
                "customer": "新内容类型客户",
                **self.crm_customer_payload("新内容类型客户", "CRM-CONTENT-NEW"),
                "shippingAddress": "新内容类型收货地址",
                "contentMode": "售后补寄",
                "items": [{"productName": "补寄配件", "quantity": 1, "unit": "件"}],
            }, **self.actor)
        self.assertEqual(caught.exception.code, "INVALID_NON_ORDER_CONTENT_MODE")
        self.assertFalse(Shipment.objects.filter(customer="新内容类型客户").exists())

        current = create_shipment({
            "kind": "non_order",
            "customer": "当前内容类型客户",
            **self.crm_customer_payload("当前内容类型客户", "CRM-CONTENT-CURRENT"),
            "shippingAddress": "当前内容类型收货地址",
            "contentMode": "样品寄送",
            "items": [{"productName": "演示样品", "quantity": 1, "unit": "套"}],
        }, **self.actor)
        self.assertEqual(current.items.get().content_mode, "样品寄送")

    @patch("platform_auth.middleware.introspect_auth_token")
    @patch("production_order_new_api.api.crm_guards.verify_crm_customer_payload")
    def test_non_order_shipment_content_mode_http_create_and_reload_round_trip(self, verify_customer, introspect):
        introspect.return_value = {
            "userId": "shipment-http-user",
            "name": "发货接口员",
            "actorUserId": "shipment-http-user",
            "actorName": "发货接口员",
            "canUseSystemAdmin": True,
            "claims": {"sub": "shipment-http-user", "businessRoles": ["manager"]},
        }
        headers = {"HTTP_AUTHORIZATION": "Bearer shipment-http-token"}
        crm_snapshot = {
            "source": "crm",
            "id": "CRM-HTTP-SHIPMENT",
            "customerId": "CRM-HTTP-SHIPMENT",
            "name": "接口内容类型客户",
        }

        def verify(payload, *_args, **_kwargs):
            if not str(payload.get("crmCustomerId") or "").strip():
                raise CrmProjectClientError("请选择CRM客户", 400, "CRM_CUSTOMER_REQUIRED")
            return {
                **payload,
                "crmCustomerId": "CRM-HTTP-SHIPMENT",
                "crmCustomerSnapshot": crm_snapshot,
                "customer": "接口内容类型客户",
                "customerName": "接口内容类型客户",
            }

        verify_customer.side_effect = verify
        missing = self.client.post(
            "/api/production-order-new/shipments",
            data={
                "kind": "non_order",
                "customer": "缺少CRM的发货客户",
                "shippingAddress": "缺少CRM的收货地址",
                "contentMode": "样品寄送",
                "items": [{"productName": "接口演示样品", "quantity": 1, "unit": "套"}],
            },
            content_type="application/json",
            **headers,
        )
        self.assertEqual(missing.status_code, 400)
        self.assertEqual(missing.json()["code"], "CRM_CUSTOMER_REQUIRED")
        created = self.client.post(
            "/api/production-order-new/shipments",
            data={
                "kind": "non_order",
                "customer": "接口内容类型客户",
                "crmCustomerId": "CRM-HTTP-SHIPMENT",
                "crmCustomerSnapshot": crm_snapshot,
                "shippingAddress": "接口内容类型收货地址",
                "contentMode": "样品寄送",
                "logisticsMode": "快递寄送",
                "feeOwner": "客户承担",
                "items": [{
                    "productName": "接口演示样品",
                    "quantity": 2,
                    "unit": "套",
                    "note": "用于客户演示",
                }],
            },
            content_type="application/json",
            **headers,
        )
        self.assertEqual(created.status_code, 201, created.content.decode("utf-8"))
        created_item = created.json()["item"]
        self.assertEqual(created_item["ownerId"], "shipment-http-user")
        self.assertEqual(created_item["items"][0]["contentMode"], "样品寄送")

        listing = self.client.get(
            "/api/production-order-new/shipments?kind=non_order&q=接口内容类型客户",
            **headers,
        )
        self.assertEqual(listing.status_code, 200, listing.content.decode("utf-8"))
        self.assertEqual(listing.json()["total"], 1)
        reloaded = listing.json()["items"][0]
        self.assertEqual(reloaded["shipmentNo"], created_item["shipmentNo"])
        self.assertEqual(reloaded["items"][0]["contentMode"], "样品寄送")

    def test_order_information_update_is_audited_and_basis_locks_after_acceptance(self):
        order = create_order({
            "orderNo": "CLOSE-ORDER-INFO", "title": "订单资料维护", "customer": "内部需求", "orderType": "internal", "internalAttribute": "内部研发",
            "shipDate": "2026-12-20", "products": [{"name": "内部测试产品", "quantity": 1, "unit": "套"}],
        }, **self.actor)
        update_order(order.order_no, {
            "version": order.version, "owner": "新经办人", "shippingRequirements": {"logisticsUnit": "物流发货", "unload": "无需卸货", "upstairs": "无需上楼", "installation": "无需安装", "feeOwner": "客户承担", "feeAmount": 100},
        }, **self.actor)
        order.refresh_from_db()
        self.assertEqual(order.owner, "新经办人")
        self.assertEqual(order.shipping_requirements["feeAmount"], 100.0)
        accept_order(order.order_no, **self.actor)
        with self.assertRaisesRegex(DomainError, "不能直接修改"):
            update_order(order.order_no, {"customer": "变更客户"}, **self.actor)
        self.assertTrue(WorkflowRecord.objects.filter(order=order, action="update", after_state__shippingRequirements__feeAmount=100.0).exists())

    def test_partial_execution_rejects_excess_and_reinspection_preserves_history(self):
        order = self.create_order("BATCH", quantity=3)
        accept_order(order.order_no, **self.actor)
        product = order.products.get()
        set_product_split_mode(order.order_no, product.product_no, "no_split", **self.actor)
        transition_product(order.order_no, product.product_no, {"action": "inventory_call", "stepId": "purchase", "quantity": 1}, **self.actor)
        with self.assertRaisesRegex(DomainError, "超过当前剩余数量"):
            transition_product(order.order_no, product.product_no, {"action": "inventory_call", "stepId": "purchase", "quantity": 3}, **self.actor)
        transition_product(order.order_no, product.product_no, {"action": "inventory_call", "stepId": "purchase", "quantity": 2}, **self.actor)
        transition_product(order.order_no, product.product_no, {"action": "assembly_delivery", "stepId": "assembly", "quantity": 3}, **self.actor)
        transition_product(order.order_no, product.product_no, {
            "action": "inspection", "stepId": "quality", "quantity": 3,
            "conclusion": "检验不合格，返工处理", "attachments": ["failed.pdf"],
        }, **self.actor)
        transition_product(order.order_no, product.product_no, {"action": "assembly_delivery", "stepId": "assembly", "quantity": 3}, **self.actor)
        transition_product(order.order_no, product.product_no, {
            "action": "inspection", "stepId": "quality", "quantity": 3,
            "conclusion": "检验合格", "attachments": ["passed.pdf"],
        }, **self.actor)
        product.refresh_from_db()
        self.assertEqual(product.current_step, "warehouse")
        self.assertEqual(StageExecutionBatch.objects.filter(product=product, action="inspection", status="failed").count(), 1)
        self.assertEqual(StageExecutionBatch.objects.filter(product=product, action="inspection", status="completed").count(), 1)

    def test_purchase_order_partial_arrival_and_replenishment_form_closed_loop(self):
        order = self.create_order("PURCHASE-CLOSURE", quantity=5)
        accept_order(order.order_no, **self.actor)
        product = order.products.get()
        set_product_split_mode(order.order_no, product.product_no, "no_split", **self.actor)
        with self.assertRaisesRegex(DomainError, "采购单号、供应商"):
            transition_product(order.order_no, product.product_no, {
                "action": "purchase_order", "stepId": "purchase", "quantity": 5,
            }, **self.actor)
        transition_product(order.order_no, product.product_no, {
            "action": "purchase_order", "stepId": "purchase", "quantity": 5,
            "purchaseOrderNo": "CG-CLOSE-001", "purchaseKind": "part", "supplier": "供应商甲",
            "requiredDate": "2026-09-01", "unitPrice": 120,
            "supplierQuotes": [{"supplier": "供应商甲", "unitPrice": 120}, {"supplier": "供应商乙", "unitPrice": 125}],
            "attachments": ["purchase-order.pdf"],
        }, **self.actor)
        product.refresh_from_db()
        self.assertEqual(product.current_step, "purchase")
        purchase_batch = product.execution_batches.get(action="purchase_order")
        self.assertEqual(len(purchase_batch.detail["supplierQuotes"]), 2)
        with self.assertRaisesRegex(DomainError, "选择采购单"):
            transition_product(order.order_no, product.product_no, {
                "action": "purchase_arrival", "stepId": "purchase", "quantity": 2,
                "purchaseInspection": "到货检验合格", "attachments": ["arrival.pdf"],
            }, **self.actor)
        transition_product(order.order_no, product.product_no, {
            "action": "purchase_arrival", "stepId": "purchase", "purchaseBatchId": purchase_batch.id,
            "quantity": 3, "purchaseInspection": "部分合格，需补货", "acceptedQuantity": 2,
            "attachments": ["arrival-partial.pdf"],
        }, **self.actor)
        with self.assertRaisesRegex(DomainError, "剩余数量"):
            transition_product(order.order_no, product.product_no, {
                "action": "purchase_arrival", "stepId": "purchase", "purchaseBatchId": purchase_batch.id,
                "quantity": 3, "purchaseInspection": "到货检验合格", "attachments": ["arrival-over.pdf"],
            }, **self.actor)
        transition_product(order.order_no, product.product_no, {
            "action": "purchase_arrival", "stepId": "purchase", "purchaseBatchId": purchase_batch.id,
            "quantity": 2, "purchaseInspection": "到货检验合格", "attachments": ["arrival-last.pdf"],
        }, **self.actor)
        product.refresh_from_db()
        self.assertEqual(product.current_step, "purchase")
        transition_product(order.order_no, product.product_no, {
            "action": "purchase_order", "stepId": "purchase", "quantity": 1,
            "purchaseOrderNo": "CG-CLOSE-002", "supplier": "供应商乙", "requiredDate": "2026-09-03",
            "comparisonNote": "原供应商本批不合格，指定备选供应商补采",
            "attachments": ["replacement-order.pdf"],
        }, **self.actor)
        replacement_batch = product.execution_batches.get(action="purchase_order", detail__purchaseOrderNo="CG-CLOSE-002")
        transition_product(order.order_no, product.product_no, {
            "action": "purchase_arrival", "stepId": "purchase", "purchaseBatchId": replacement_batch.id,
            "quantity": 1, "purchaseInspection": "到货检验合格", "attachments": ["replacement-arrival.pdf"],
        }, **self.actor)
        product.refresh_from_db()
        self.assertEqual(product.current_step, "assembly")
        self.assertTrue(WorkflowRecord.objects.filter(order=order, action="purchase_order").exists())
        self.assertTrue(WorkflowRecord.objects.filter(order=order, action="purchase_arrival").exists())

    def test_finished_purchase_routes_directly_to_quality(self):
        """A purchased finished good must bypass assembly and remain inspectable."""
        order = self.create_order("FINISHED-PURCHASE", quantity=2)
        accept_order(order.order_no, **self.actor)
        product = order.products.get()
        set_product_split_mode(order.order_no, product.product_no, "no_split", **self.actor)
        transition_product(order.order_no, product.product_no, {
            "action": "purchase_order", "stepId": "purchase", "quantity": 2,
            "purchaseOrderNo": "CG-FINISHED-001", "purchaseKind": "finished",
            "supplier": "成品供应商", "requiredDate": "2026-09-01", "unitPrice": 260,
            "supplierQuotes": [{"supplier": "成品供应商", "unitPrice": 260}, {"supplier": "备选供应商", "unitPrice": 265}],
            "attachments": ["finished-purchase-order.pdf"],
        }, **self.actor)
        purchase = product.execution_batches.get(action="purchase_order")
        transition_product(order.order_no, product.product_no, {
            "action": "purchase_arrival", "stepId": "purchase",
            "purchaseBatchId": purchase.id, "quantity": 2,
            "purchaseInspection": "到货检验合格",
            "attachments": ["finished-arrival.pdf"],
        }, **self.actor)
        product.refresh_from_db()
        self.assertEqual(product.current_step, "quality")
        assembly = product.workflow_stages.get(step_id="assembly")
        self.assertEqual(assembly.status, "completed")
        self.assertTrue(assembly.detail.get("skipped"))
        transition_product(order.order_no, product.product_no, {
            "action": "inspection", "stepId": "quality", "quantity": 2,
            "conclusion": "检验合格", "attachments": ["finished-inspection.pdf"],
        }, **self.actor)
        product.refresh_from_db()
        self.assertEqual(product.current_step, "warehouse")

    def test_warehouse_requires_location_receipt_and_file(self):
        order = self.create_order("WAREHOUSE-EVIDENCE")
        accept_order(order.order_no, **self.actor)
        product = order.products.get()
        set_product_split_mode(order.order_no, product.product_no, "no_split", **self.actor)
        transition_product(order.order_no, product.product_no, {"action": "inventory_call", "stepId": "purchase", "quantity": 2}, **self.actor)
        transition_product(order.order_no, product.product_no, {"action": "assembly_delivery", "stepId": "assembly", "quantity": 2}, **self.actor)
        transition_product(order.order_no, product.product_no, {"action": "inspection", "stepId": "quality", "quantity": 2, "conclusion": "检验合格", "attachments": ["inspection.pdf"]}, **self.actor)
        base = {"action": "warehouse_entry", "stepId": "warehouse", "quantity": 2}
        with self.assertRaisesRegex(DomainError, "库位"):
            transition_product(order.order_no, product.product_no, base, **self.actor)
        with self.assertRaisesRegex(DomainError, "入库单号"):
            transition_product(order.order_no, product.product_no, {**base, "warehouse": "A-01"}, **self.actor)
        with self.assertRaisesRegex(DomainError, "附件"):
            transition_product(order.order_no, product.product_no, {**base, "warehouse": "A-01", "receiptNo": "RK-001"}, **self.actor)

    def test_shipment_cannot_exceed_quantity_documented_in_warehouse(self):
        order = self.create_order("WAREHOUSE-SHIPMENT-LIMIT", quantity=5)
        accept_order(order.order_no, **self.actor)
        product = order.products.get()
        set_product_split_mode(order.order_no, product.product_no, "no_split", **self.actor)
        transition_product(order.order_no, product.product_no, {
            "action": "inventory_call", "stepId": "purchase", "quantity": 5,
        }, **self.actor)
        transition_product(order.order_no, product.product_no, {
            "action": "assembly_delivery", "stepId": "assembly", "quantity": 5,
        }, **self.actor)
        transition_product(order.order_no, product.product_no, {
            "action": "inspection", "stepId": "quality", "quantity": 5,
            "conclusion": "检验合格", "attachments": ["warehouse-limit-inspection.pdf"],
        }, **self.actor)
        transition_product(order.order_no, product.product_no, {
            "action": "warehouse_entry", "stepId": "warehouse", "quantity": 2,
            "warehouse": "成品库 A-01", "receiptNo": "RK-WAREHOUSE-LIMIT",
            "attachments": ["warehouse-limit-entry.pdf"],
        }, **self.actor)
        with self.assertRaises(DomainError) as caught:
            create_shipment({
                "orderNo": order.order_no,
                "shippingAddress": "闭环测试客户收货点",
                "items": [{"productNo": product.product_no, "quantity": 3}],
            }, **self.actor)
        self.assertEqual(caught.exception.code, "SHIPMENT_WAREHOUSE_QUANTITY_EXCEEDED")

    def test_workshop_requires_independent_inspection_rework_and_reinspection(self):
        order = self.create_order("WORKSHOP-REINSPECTION", quantity=2)
        accept_order(order.order_no, **self.actor)
        product = order.products.get()
        set_product_split_mode(order.order_no, product.product_no, "no_split", **self.actor)
        transition_product(order.order_no, product.product_no, {
            "action": "inventory_call", "stepId": "purchase", "quantity": 2,
        }, **self.actor)
        task = create_workshop_task({"orderNo": order.order_no, "productNo": product.product_no, "workshop": "assembly", "processName": "返工复检总装", "quantity": 2}, **self.actor)
        resource = create_workshop_resource({"resourceNo": "WS-REINSPECT", "workshop": "assembly", "resourceType": "group", "name": "装配1组", "capacity": 1}, **self.actor)
        reserve_workshop_resource(task.task_no, {"resourceNo": resource.resource_no, "plannedStart": "2026-09-01T08:00:00+00:00", "plannedEnd": "2026-09-01T12:00:00+00:00"}, **self.actor)
        advance_workshop_task(task.task_no, "start", {}, **self.actor)
        advance_workshop_task(task.task_no, "complete", {"completedQuantity": 2}, **self.actor)
        task.refresh_from_db()
        self.assertEqual(task.status, "inspection")
        with self.assertRaisesRegex(DomainError, "照片或报告"):
            advance_workshop_task(task.task_no, "inspect", {"conclusion": "检验合格"}, **self.actor)
        advance_workshop_task(task.task_no, "inspect", {"conclusion": "检验不合格，返工处理", "note": "柜门缝隙超标", "attachments": ["failed.jpg"]}, **self.actor)
        task.refresh_from_db()
        self.assertEqual(task.status, "rework")
        advance_workshop_task(task.task_no, "rework", {"note": "重新校正"}, **self.actor)
        advance_workshop_task(task.task_no, "complete", {"completedQuantity": 2}, **self.actor)
        advance_workshop_task(task.task_no, "inspect", {"conclusion": "检验合格", "attachments": ["passed.jpg"]}, **self.actor)
        advance_workshop_task(task.task_no, "handoff", {}, **self.actor)
        task.refresh_from_db()
        self.assertEqual(task.status, "handoff")
        self.assertEqual(len(task.detail["inspectionRecords"]), 2)
        self.assertTrue(WorkflowRecord.objects.filter(order=order, action="workshop_rework").exists())

    def test_workshop_handoffs_are_the_only_authoritative_production_completion(self):
        order = create_order({
            "orderNo": "CLOSE-WORKSHOP-SYNC",
            "title": "车间交接回写订单",
            "customer": "内部需求",
            "orderType": "internal",
            "internalAttribute": "内部研发",
            "products": [{
                "productNo": "CLOSE-P-WORKSHOP-SYNC",
                "name": "钣金木工组合件",
                "quantity": 2,
                "unit": "套",
                "processHours": {"sheet": 2, "wood": 3, "assembly": 0},
            }],
        }, **self.actor)
        accept_order(order.order_no, **self.actor)
        product = order.products.get()
        set_product_split_mode(order.order_no, product.product_no, "no_split", **self.actor)
        tasks = list(product.workshop_tasks.filter(workshop__in=["sheet", "wood"]).order_by("workshop"))
        self.assertEqual(len(tasks), 2)

        with self.assertRaisesRegex(DomainError, "车间排单"):
            transition_product(order.order_no, product.product_no, {
                "action": "workshop_production", "stepId": "purchase", "quantity": 2,
            }, **self.actor)
        resource = create_workshop_resource({
            "resourceNo": "WS-SYNC-BLOCKED",
            "workshop": tasks[0].workshop,
            "resourceType": "device",
            "name": "齐料校验设备",
            "capacity": 1,
        }, **self.actor)
        reserve_workshop_resource(tasks[0].task_no, {
            "resourceNo": resource.resource_no,
            "plannedStart": "2026-10-01T08:00:00+00:00",
            "plannedEnd": "2026-10-01T12:00:00+00:00",
        }, **self.actor)
        with self.assertRaisesRegex(DomainError, "尚未全部合格到货"):
            advance_workshop_task(tasks[0].task_no, "start", {}, **self.actor)

        self.purchase_materials(order, product, suffix="WORKSHOP-SYNC")
        product.refresh_from_db()
        self.assertEqual(product.current_step, "purchase")
        self.complete_workshop_task(tasks[0], resource_suffix="SYNC-FIRST")
        product.refresh_from_db()
        self.assertEqual(product.current_step, "purchase")
        first_batch = product.execution_batches.filter(action="workshop_production").latest("id")
        self.assertEqual(first_batch.status, "partial")
        self.assertEqual(first_batch.cumulative_quantity, Decimal("0"))

        self.complete_workshop_task(tasks[1], resource_suffix="SYNC-LAST")
        product.refresh_from_db()
        self.assertEqual(product.current_step, "assembly")
        completed_batch = product.execution_batches.filter(action="workshop_production").latest("id")
        self.assertEqual(completed_batch.status, "completed")
        self.assertEqual(completed_batch.cumulative_quantity, product.quantity)
        self.assertEqual(set(completed_batch.detail["handedOffTaskNos"]), {task.task_no for task in tasks})
        self.assertTrue(WorkflowRecord.objects.filter(order=order, action="workshop_handoff", after_state__orderSynchronization__advancedParent=True).exists())

    def test_workshop_rework_and_uninspected_task_cannot_advance_order(self):
        order = create_order({
            "orderNo": "CLOSE-WORKSHOP-REWORK-GATE",
            "title": "车间返工阻断订单",
            "customer": "内部需求",
            "orderType": "internal",
            "internalAttribute": "内部研发",
            "products": [{
                "productNo": "CLOSE-P-WORKSHOP-REWORK-GATE",
                "name": "钣金返工件",
                "quantity": 1,
                "unit": "件",
                "processHours": {"sheet": 1, "wood": 0, "assembly": 0},
            }],
        }, **self.actor)
        accept_order(order.order_no, **self.actor)
        product = order.products.get()
        set_product_split_mode(order.order_no, product.product_no, "no_split", **self.actor)
        task = product.workshop_tasks.get(workshop="sheet")
        self.purchase_materials(order, product, suffix="REWORK-GATE")
        resource = create_workshop_resource({
            "resourceNo": "WS-REWORK-GATE",
            "workshop": "sheet",
            "resourceType": "device",
            "name": "返工校验设备",
            "capacity": 1,
        }, **self.actor)
        reserve_workshop_resource(task.task_no, {
            "resourceNo": resource.resource_no,
            "plannedStart": "2026-10-03T08:00:00+00:00",
            "plannedEnd": "2026-10-03T12:00:00+00:00",
        }, **self.actor)
        advance_workshop_task(task.task_no, "start", {}, **self.actor)
        advance_workshop_task(task.task_no, "complete", {"completedQuantity": 1}, **self.actor)
        with self.assertRaisesRegex(DomainError, "当前不能执行"):
            advance_workshop_task(task.task_no, "handoff", {}, **self.actor)
        advance_workshop_task(task.task_no, "inspect", {
            "conclusion": "检验不合格，返工处理",
            "note": "折弯角度不合格",
            "attachments": ["rework-failed.pdf"],
        }, **self.actor)
        product.refresh_from_db()
        self.assertEqual(product.current_step, "purchase")
        with self.assertRaisesRegex(DomainError, "当前不能执行"):
            advance_workshop_task(task.task_no, "handoff", {}, **self.actor)
        advance_workshop_task(task.task_no, "rework", {"note": "重新折弯"}, **self.actor)
        advance_workshop_task(task.task_no, "complete", {"completedQuantity": 1}, **self.actor)
        advance_workshop_task(task.task_no, "inspect", {
            "conclusion": "检验合格", "attachments": ["rework-passed.pdf"],
        }, **self.actor)
        advance_workshop_task(task.task_no, "handoff", {"attachments": ["rework-handoff.pdf"]}, **self.actor)
        product.refresh_from_db()
        self.assertEqual(product.current_step, "assembly")

    def test_split_workshop_handoffs_advance_each_split_before_parent(self):
        order = self.create_order("WORKSHOP-SPLIT", quantity=2)
        product = order.products.get()
        replace_product_splits(order.order_no, product.product_no, [
            {
                "splitNo": "CLOSE-SPLIT-WORKSHOP-01",
                "category": "part",
                "name": "左侧板",
                "source": "内部产品库",
                "quantity": 1,
                "unit": "件",
                "processHours": {"sheet": 1, "wood": 0, "assembly": 0},
            },
            {
                "splitNo": "CLOSE-SPLIT-WORKSHOP-02",
                "category": "part",
                "name": "右侧板",
                "source": "内部产品库",
                "quantity": 1,
                "unit": "件",
                "processHours": {"sheet": 1, "wood": 0, "assembly": 0},
            },
        ], **self.actor)
        accept_order(order.order_no, **self.actor)
        product.refresh_from_db()
        splits = list(product.split_items.order_by("sequence"))
        self.assertTrue(all(item.current_step == "purchase" for item in splits))

        self.purchase_materials(order, product, split_item=splits[0], suffix="SPLIT-FIRST")
        first_task = product.workshop_tasks.get(split_item=splits[0], workshop="sheet")
        self.complete_workshop_task(first_task, resource_suffix="SPLIT-FIRST")
        splits[0].refresh_from_db()
        product.refresh_from_db()
        self.assertEqual(splits[0].current_step, "assembly")
        self.assertEqual(product.current_step, "purchase")

        self.purchase_materials(order, product, split_item=splits[1], suffix="SPLIT-SECOND")
        second_task = product.workshop_tasks.get(split_item=splits[1], workshop="sheet")
        self.complete_workshop_task(second_task, resource_suffix="SPLIT-SECOND")
        splits[1].refresh_from_db()
        product.refresh_from_db()
        self.assertEqual(splits[1].current_step, "assembly")
        self.assertEqual(product.current_step, "assembly")

    def test_assembly_task_handoff_automatically_submits_product_to_quality(self):
        order = self.create_order("ASSEMBLY-SYNC", quantity=2)
        accept_order(order.order_no, **self.actor)
        product = order.products.get()
        set_product_split_mode(order.order_no, product.product_no, "no_split", **self.actor)
        transition_product(order.order_no, product.product_no, {
            "action": "inventory_call", "stepId": "purchase", "quantity": 2,
        }, **self.actor)
        task = create_workshop_task({
            "orderNo": order.order_no,
            "productNo": product.product_no,
            "workshop": "assembly",
            "processName": "整机装配",
            "quantity": 2,
        }, **self.actor)
        with self.assertRaisesRegex(DomainError, "自动回写"):
            transition_product(order.order_no, product.product_no, {
                "action": "assembly_delivery", "stepId": "assembly", "quantity": 2,
            }, **self.actor)
        self.complete_workshop_task(task, resource_suffix="ASSEMBLY-SYNC")
        product.refresh_from_db()
        self.assertEqual(product.current_step, "quality")
        batch = product.execution_batches.get(action="assembly_delivery")
        self.assertEqual(batch.detail["taskNo"], task.task_no)
        self.assertEqual(batch.status, "completed")

    def test_inventory_call_cancels_only_unstarted_workshop_tasks(self):
        order = create_order({
            "orderNo": "CLOSE-INVENTORY-CANCEL",
            "title": "库存切换车间任务",
            "customer": "内部需求",
            "orderType": "internal",
            "internalAttribute": "内部研发",
            "products": [{
                "productNo": "CLOSE-P-INVENTORY-CANCEL",
                "name": "库存可替代件",
                "quantity": 1,
                "unit": "件",
                "processHours": {"sheet": 1, "wood": 0, "assembly": 0},
            }],
        }, **self.actor)
        accept_order(order.order_no, **self.actor)
        product = order.products.get()
        set_product_split_mode(order.order_no, product.product_no, "no_split", **self.actor)
        task = product.workshop_tasks.get(workshop="sheet")
        transition_product(order.order_no, product.product_no, {
            "action": "inventory_call", "stepId": "purchase", "quantity": 1,
        }, **self.actor)
        task.refresh_from_db()
        product.refresh_from_db()
        self.assertEqual(task.status, "cancelled")
        self.assertEqual(product.current_step, "assembly")
        self.assertTrue(WorkflowRecord.objects.filter(order=order, action="workshop_cancel").exists())

        blocked_order = create_order({
            "orderNo": "CLOSE-INVENTORY-CANCEL-BLOCKED",
            "title": "已预约任务不可切库存",
            "customer": "内部需求",
            "orderType": "internal",
            "internalAttribute": "内部研发",
            "products": [{
                "productNo": "CLOSE-P-INVENTORY-CANCEL-BLOCKED",
                "name": "已预约生产件",
                "quantity": 1,
                "unit": "件",
                "processHours": {"sheet": 1, "wood": 0, "assembly": 0},
            }],
        }, **self.actor)
        accept_order(blocked_order.order_no, **self.actor)
        blocked_product = blocked_order.products.get()
        set_product_split_mode(blocked_order.order_no, blocked_product.product_no, "no_split", **self.actor)
        blocked_task = blocked_product.workshop_tasks.get(workshop="sheet")
        resource = create_workshop_resource({
            "resourceNo": "WS-INVENTORY-CANCEL-BLOCKED",
            "workshop": "sheet",
            "resourceType": "device",
            "name": "已预约设备",
            "capacity": 1,
        }, **self.actor)
        reserve_workshop_resource(blocked_task.task_no, {
            "resourceNo": resource.resource_no,
            "plannedStart": "2026-10-04T08:00:00+00:00",
            "plannedEnd": "2026-10-04T12:00:00+00:00",
        }, **self.actor)
        with self.assertRaisesRegex(DomainError, "已预约或已开始"):
            transition_product(blocked_order.order_no, blocked_product.product_no, {
                "action": "inventory_call", "stepId": "purchase", "quantity": 1,
            }, **self.actor)
        blocked_task.refresh_from_db()
        blocked_product.refresh_from_db()
        self.assertEqual(blocked_task.status, "queued")
        self.assertEqual(blocked_product.current_step, "purchase")

    @patch("platform_auth.middleware.introspect_auth_token")
    def test_workshop_http_api_chain_returns_authoritative_order_state(self, introspect):
        introspect.return_value = {
            "userId": "workshop-api-user",
            "name": "车间接口员",
            "actorUserId": "workshop-api-user",
            "actorName": "车间接口员",
            "canUseSystemAdmin": True,
            "claims": {"sub": "workshop-api-user", "businessRoles": ["production"]},
        }
        headers = {"HTTP_AUTHORIZATION": "Bearer workshop-api-token"}
        order = create_order({
            "orderNo": "CLOSE-WORKSHOP-HTTP",
            "title": "车间接口闭环订单",
            "customer": "内部需求",
            "orderType": "internal",
            "internalAttribute": "内部研发",
            "products": [{
                "productNo": "CLOSE-P-WORKSHOP-HTTP",
                "name": "接口钣金件",
                "quantity": 1,
                "unit": "件",
                "processHours": {"sheet": 1, "wood": 0, "assembly": 0},
            }],
        }, **self.actor)
        accept_order(order.order_no, **self.actor)
        product = order.products.get()
        set_product_split_mode(order.order_no, product.product_no, "no_split", **self.actor)
        task = product.workshop_tasks.get(workshop="sheet")
        transition_url = f"/api/production-order-new/orders/{order.order_no}/products/{product.product_no}/transition"

        detail = self.client.get(f"/api/production-order-new/orders/{order.order_no}?role=manager", **headers)
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.json()["item"]["products"][0]["workshopTasks"][0]["taskNo"], task.task_no)
        manual = self.client.post(
            transition_url,
            data={"action": "workshop_production", "stepId": "purchase", "quantity": 1},
            content_type="application/json",
            **headers,
        )
        self.assertEqual(manual.status_code, 409)
        self.assertEqual(manual.json()["code"], "USE_WORKSHOP_TASK_FLOW")

        purchase = self.client.post(
            transition_url,
            data={
                "action": "purchase_order", "stepId": "purchase", "quantity": 1,
                "purchaseOrderNo": "CG-WORKSHOP-HTTP", "purchaseKind": "part",
                "supplier": "接口供应商甲", "requiredDate": "2026-10-05", "unitPrice": 100,
                "supplierQuotes": [{"supplier": "接口供应商甲", "unitPrice": 100}, {"supplier": "接口供应商乙", "unitPrice": 105}],
                "attachments": ["http-purchase.pdf"],
            },
            content_type="application/json",
            **headers,
        )
        self.assertEqual(purchase.status_code, 200, purchase.content.decode("utf-8"))
        purchase_batch = next(item for item in purchase.json()["item"]["executionBatches"] if item["action"] == "purchase_order")
        arrival = self.client.post(
            transition_url,
            data={
                "action": "purchase_arrival", "stepId": "purchase", "purchaseBatchId": purchase_batch["id"],
                "quantity": 1, "purchaseInspection": "到货检验合格", "attachments": ["http-arrival.pdf"],
            },
            content_type="application/json",
            **headers,
        )
        self.assertEqual(arrival.status_code, 200, arrival.content.decode("utf-8"))
        self.assertEqual(arrival.json()["item"]["currentStep"], "purchase")

        resource = self.client.post(
            "/api/production-order-new/workshop-resources",
            data={"resourceNo": "WS-HTTP-RESOURCE", "workshop": "sheet", "resourceType": "device", "name": "接口折弯设备", "capacity": 1},
            content_type="application/json",
            **headers,
        )
        self.assertEqual(resource.status_code, 201, resource.content.decode("utf-8"))
        reservation = self.client.post(
            f"/api/production-order-new/workshop-tasks/{task.task_no}/reservations",
            data={
                "resourceNo": "WS-HTTP-RESOURCE",
                "plannedStart": "2026-10-05T08:00:00+00:00",
                "plannedEnd": "2026-10-05T12:00:00+00:00",
            },
            content_type="application/json",
            **headers,
        )
        self.assertEqual(reservation.status_code, 201, reservation.content.decode("utf-8"))
        for action, payload in [
            ("start", {}),
            ("complete", {"completedQuantity": 1}),
        ]:
            response = self.client.post(
                f"/api/production-order-new/workshop-tasks/{task.task_no}/{action}",
                data=payload,
                content_type="application/json",
                **headers,
            )
            self.assertEqual(response.status_code, 200, response.content.decode("utf-8"))
        early_handoff = self.client.post(
            f"/api/production-order-new/workshop-tasks/{task.task_no}/handoff",
            data={}, content_type="application/json", **headers,
        )
        self.assertEqual(early_handoff.status_code, 409)
        inspected = self.client.post(
            f"/api/production-order-new/workshop-tasks/{task.task_no}/inspect",
            data={"conclusion": "检验合格", "attachments": ["http-inspection.pdf"]},
            content_type="application/json",
            **headers,
        )
        self.assertEqual(inspected.status_code, 200, inspected.content.decode("utf-8"))
        handed_off = self.client.post(
            f"/api/production-order-new/workshop-tasks/{task.task_no}/handoff",
            data={"note": "接口交接完成", "attachments": ["http-handoff.pdf"]},
            content_type="application/json",
            **headers,
        )
        self.assertEqual(handed_off.status_code, 200, handed_off.content.decode("utf-8"))

        refreshed = self.client.get(f"/api/production-order-new/orders/{order.order_no}?role=manager", **headers).json()["item"]
        refreshed_product = refreshed["products"][0]
        self.assertEqual(refreshed_product["currentStep"], "assembly")
        synchronized = next(item for item in refreshed_product["executionBatches"] if item["action"] == "workshop_production")
        self.assertEqual(synchronized["detail"]["taskNo"], task.task_no)
        self.assertEqual(synchronized["attachments"], ["http-inspection.pdf", "http-handoff.pdf"])
        handoff_record = next(item for item in refreshed["records"] if item["action"] == "workshop_handoff")
        self.assertTrue(handoff_record["after"]["orderSynchronization"]["advancedParent"])

    def test_partial_arrival_blocks_close_until_every_line_is_received(self):
        order = self.create_order("ARRIVAL")
        accept_order(order.order_no, **self.actor)
        product = self.execute_to_warehouse(order)
        shipment = create_shipment({
            "orderNo": order.order_no,
            "shippingAddress": "客户仓库",
            "attachments": ["shipping-order.pdf"],
            "items": [{"productNo": product.product_no, "quantity": 2}],
        }, **self.actor)
        item = shipment.items.get()
        confirm_arrival(shipment.shipment_no, {
            "receiptFiles": ["partial-receipt.pdf"],
            "items": [{"id": item.id, "deliveredQuantity": 1, "packageStatus": "包装完整"}],
        }, **self.actor)
        with self.assertRaisesRegex(DomainError, "登记签收"):
            close_shipment(shipment.shipment_no, **self.actor)
        confirm_arrival(shipment.shipment_no, {
            "receiptFiles": ["full-receipt.pdf"],
            "items": [{"id": item.id, "deliveredQuantity": 2, "packageStatus": "包装完整"}],
        }, **self.actor)
        close_shipment(shipment.shipment_no, **self.actor)
        shipment.refresh_from_db()
        product.refresh_from_db()
        self.assertEqual(shipment.status, "closed")
        self.assertEqual(product.current_step, "delivered")

    def test_product_finance_partial_execution_and_refund_reopen_receivable(self):
        order = self.create_order("FINANCE")
        product = order.products.get()
        with self.assertRaisesRegex(DomainError, "具体产品"):
            create_finance_task("invoice", {"items": [{"orderNo": order.order_no, "amount": 100}]}, **self.actor)
        task = create_finance_task("invoice", {
            "items": [{"orderNo": order.order_no, "productNo": product.product_no, "amount": 1000}],
        }, **self.actor)
        advance_finance_task(task.task_no, "start", {}, **self.actor)
        item = task.items.get()
        advance_finance_task(task.task_no, "execute", {
            "attachments": ["invoice-part-1.pdf"], "items": [{"id": item.id, "completedAmount": 400}],
            "detail": {"invoiceNo": "FP-PARTIAL-001", "invoiceDate": "2026-08-12"},
        }, **self.actor)
        task.refresh_from_db()
        self.assertEqual(task.phase, "execution")
        advance_finance_task(task.task_no, "execute", {
            "attachments": ["invoice-part-2.pdf"], "items": [{"id": item.id, "completedAmount": 600}],
            "detail": {"invoiceNo": "FP-PARTIAL-001", "invoiceDate": "2026-08-12"},
        }, **self.actor)
        with self.assertRaisesRegex(DomainError, "交接凭证"):
            advance_finance_task(task.task_no, "handoff", {}, **self.actor)
        advance_finance_task(task.task_no, "handoff", {"attachments": ["handoff.pdf"]}, **self.actor)

        receipt = create_receipt({"customer": order.customer, "amount": 1000}, **self.actor)
        allocate_receipt(receipt.receipt_no, [{"orderNo": order.order_no, "productNo": product.product_no, "amount": 1000}], **self.actor)
        allocation = receipt.allocations.get()
        refund_payment_allocation(allocation.id, {"amount": 250, "note": "客户退货退款"}, **self.actor)
        product.refresh_from_db()
        receipt.refresh_from_db()
        self.assertEqual(product.payment_completed_amount, Decimal("750"))
        self.assertEqual(receipt.allocated_amount, Decimal("750"))

    def test_order_level_payment_refund_supports_nullable_product(self):
        order = self.create_order("FINANCE-ORDER-LEVEL")
        product = order.products.get()
        receipt = create_receipt({"customer": order.customer, "amount": 1000}, **self.actor)
        allocate_receipt(receipt.receipt_no, [{"orderNo": order.order_no, "amount": 1000}], **self.actor)
        allocation = receipt.allocations.get()
        self.assertIsNone(allocation.product_id)

        refund_payment_allocation(allocation.id, {"amount": 250, "note": "订单级退款"}, **self.actor)

        allocation.refresh_from_db()
        product.refresh_from_db()
        receipt.refresh_from_db()
        self.assertEqual(allocation.refunded_amount, Decimal("250"))
        self.assertEqual(product.payment_completed_amount, Decimal("750"))
        self.assertEqual(receipt.allocated_amount, Decimal("750"))

    def test_strict_archive_blocks_missing_evidence_then_completes(self):
        order = self.create_order("STRICT")
        accept_order(order.order_no, **self.actor)
        product = self.execute_to_warehouse(order)
        self.close_delivery(order, product)
        self.complete_finance(order, product)
        confirm_order_expenses(order.order_no, **self.actor)
        with self.assertRaisesRegex(DomainError, "归档凭证不完整"):
            archive_order(order.order_no, evidence={"contract": "contract.pdf"}, **self.actor)
        evidence = {key: f"{key}.pdf" for key in ["contract", "inspection", "logistics", "invoice", "payment", "acceptance"]}
        archive_order(order.order_no, evidence=evidence, **self.actor)
        order.refresh_from_db()
        self.assertEqual(order.stage, "done")
        self.assertEqual(order.archive_evidence, evidence)

    def test_finance_request_rejects_duplicate_rows_that_overbook_a_product(self):
        order = self.create_order("FINANCE-DUPLICATE-ROWS", quantity=2)
        product = order.products.get()
        with self.assertRaisesRegex(DomainError, "申请金额超过剩余可申请金额"):
            create_finance_task("invoice", {
                "customer": order.customer,
                "invoiceType": "电子发票",
                "invoiceAttribute": "材料费",
                "items": [
                    {"orderNo": order.order_no, "productNo": product.product_no, "amount": 1500},
                    {"orderNo": order.order_no, "productNo": product.product_no, "amount": 1500},
                ],
            }, **self.actor)
        self.assertFalse(FinanceTask.objects.filter(customer=order.customer).exists())

    def test_receipt_request_reserves_duplicate_product_rows_atomically(self):
        """Repeated receipt rows must share one product balance reservation."""
        order = self.create_order("RECEIPT-DUPLICATE-ROWS", quantity=2)
        product = order.products.get()
        receipt = create_receipt({"customer": order.customer, "amount": 3000}, **self.actor)

        with self.assertRaisesRegex(DomainError, "超过产品或订单剩余应收金额"):
            allocate_receipt(receipt.receipt_no, [
                {"orderNo": order.order_no, "productNo": product.product_no, "amount": 1500},
                {"orderNo": order.order_no, "productNo": product.product_no, "amount": 1500},
            ], **self.actor)

        product.refresh_from_db()
        receipt.refresh_from_db()
        self.assertEqual(product.payment_completed_amount, Decimal("0"))
        self.assertEqual(receipt.allocated_amount, Decimal("0"))
        self.assertFalse(receipt.allocations.exists())

    def test_receipt_request_applies_duplicate_product_rows_without_lost_update(self):
        """Valid split rows are accumulated in both the allocation and product."""
        order = self.create_order("RECEIPT-DUPLICATE-VALID", quantity=2)
        product = order.products.get()
        receipt = create_receipt({"customer": order.customer, "amount": 2000}, **self.actor)

        allocate_receipt(receipt.receipt_no, [
            {"orderNo": order.order_no, "productNo": product.product_no, "amount": 1000},
            {"orderNo": order.order_no, "productNo": product.product_no, "amount": 1000},
        ], **self.actor)

        product.refresh_from_db()
        receipt.refresh_from_db()
        allocation = receipt.allocations.get()
        self.assertEqual(product.payment_completed_amount, Decimal("2000"))
        self.assertEqual(allocation.amount, Decimal("2000"))
        self.assertEqual(receipt.allocated_amount, Decimal("2000"))

    def test_receipt_request_mixes_product_and_order_scope_using_remaining_capacity(self):
        """An order-level row cannot consume capacity reserved by a product row."""
        order = self.create_order("RECEIPT-MIXED-SCOPE", quantity=1)
        second_product = OrderProduct.objects.create(
            order=order,
            product_no="CLOSE-P-RECEIPT-MIXED-SCOPE-02",
            sequence=1,
            name="闭环测试产品二",
            quantity=1,
            unit="套",
            unit_price=1000,
            cost_price=500,
            due_date="2026-12-20",
        )
        first_product = order.products.get(product_no="CLOSE-P-RECEIPT-MIXED-SCOPE")
        receipt = create_receipt({"customer": order.customer, "amount": 1500}, **self.actor)

        allocate_receipt(receipt.receipt_no, [
            {"orderNo": order.order_no, "productNo": first_product.product_no, "amount": 800},
            {"orderNo": order.order_no, "amount": 700},
        ], **self.actor)

        first_product.refresh_from_db()
        second_product.refresh_from_db()
        receipt.refresh_from_db()
        self.assertEqual(first_product.payment_completed_amount, Decimal("800"))
        self.assertEqual(second_product.payment_completed_amount, Decimal("700"))
        self.assertEqual(receipt.allocations.count(), 2)
        self.assertEqual(receipt.allocated_amount, Decimal("1500"))

    def test_bonus_settlement_cannot_repeat_and_payment_requires_reference(self):
        order = self.fully_archive_internal_order("BONUS")
        settlement = create_bonus_settlement({
            "sales": order.sales,
            "reviewer": "财务主管",
            "periodStart": "2026-01-01",
            "periodEnd": "2026-12-31",
            "orderNos": [order.order_no],
        }, **self.actor)
        with self.assertRaisesRegex(DomainError, "不可结算"):
            create_bonus_settlement({
                "sales": order.sales,
                "reviewer": "财务主管",
                "periodStart": "2026-01-01",
                "periodEnd": "2026-12-31",
                "orderNos": [order.order_no],
            }, **self.actor)
        with self.assertRaisesRegex(DomainError, "凭证"):
            pay_bonus_settlement(settlement.settlement_no, {}, **self.actor)
        pay_bonus_settlement(settlement.settlement_no, {"paymentReference": "PAY-BONUS-CLOSE"}, **self.actor)
        settlement.refresh_from_db()
        self.assertEqual(settlement.status, "paid")
        self.assertEqual(settlement.paid_by, self.actor["actor_name"])

    def test_bonus_settlement_freezes_rates_and_order_calculation_inputs(self):
        order = self.fully_archive_internal_order("BONUS-SNAPSHOT")
        update_setting("reward_rates", {
            "sales": 3,
            "ownProduct": 4,
            "netProfit": 6,
        }, actor=self.actor["actor_name"])
        settlement = create_bonus_settlement({
            "sales": order.sales,
            "reviewer": "财务主管",
            "periodStart": "2026-01-01",
            "periodEnd": "2026-12-31",
            "orderNos": [order.order_no],
        }, **self.actor)
        item = settlement.items.get()
        self.assertEqual(settlement.rate_snapshot, {
            "salesRate": 3.0,
            "ownRate": 4.0,
            "profitRate": 6.0,
        })
        expected_sales = sum((product.amount for product in order.products.all()), Decimal("0"))
        self.assertEqual(item.amount, expected_sales)
        self.assertGreater(item.cost_amount, 0)
        self.assertGreater(item.own_factory_amount, 0)
        expected_profit = max(
            Decimal("0"),
            item.amount / Decimal("1.13") - item.cost_amount / Decimal("1.13") - item.expense_amount,
        ).quantize(Decimal("0.01"))
        self.assertEqual(item.net_profit_amount, expected_profit)

        update_setting("reward_rates", {
            "sales": 9,
            "ownProduct": 8,
            "netProfit": 7,
        }, actor=self.actor["actor_name"])
        settlement.refresh_from_db()
        item.refresh_from_db()
        self.assertEqual(settlement.rate_snapshot["salesRate"], 3.0)
        expected_bonus = (item.amount / Decimal("1.13") * Decimal("0.03")).quantize(Decimal("0.01"))
        self.assertEqual(item.sales_bonus, expected_bonus)

    def test_workshop_reservation_fault_and_wage_lock_form_closed_loop(self):
        order = self.create_order("WORKSHOP")
        accept_order(order.order_no, **self.actor)
        product = order.products.get()
        set_product_split_mode(order.order_no, product.product_no, "no_split", **self.actor)
        transition_product(order.order_no, product.product_no, {
            "action": "inventory_call", "stepId": "purchase", "quantity": 2,
        }, **self.actor)
        first = create_workshop_task({
            "orderNo": order.order_no, "productNo": product.product_no,
            "workshop": "assembly", "processName": "总装", "quantity": 2,
        }, **self.actor)
        second = create_workshop_task({
            "orderNo": order.order_no, "productNo": product.product_no,
            "workshop": "assembly", "processName": "复装", "quantity": 2,
        }, **self.actor)
        resource = create_workshop_resource({
            "resourceNo": "CLOSE-RESOURCE", "workshop": "assembly",
            "resourceType": "group", "name": "装配1组", "capacity": 1,
        }, **self.actor)
        with self.assertRaisesRegex(DomainError, "预约未锁定"):
            advance_workshop_task(first.task_no, "start", {}, **self.actor)
        reservation = reserve_workshop_resource(first.task_no, {
            "resourceNo": resource.resource_no,
            "plannedStart": "2026-09-01T08:00:00+00:00",
            "plannedEnd": "2026-09-01T12:00:00+00:00",
        }, **self.actor)
        with self.assertRaisesRegex(DomainError, "容量已满"):
            reserve_workshop_resource(second.task_no, {
                "resourceNo": resource.resource_no,
                "plannedStart": "2026-09-01T09:00:00+00:00",
                "plannedEnd": "2026-09-01T11:00:00+00:00",
            }, **self.actor)
        fault = create_workshop_fault({
            "resourceNo": resource.resource_no,
            "reason": "传动组件故障",
            "startedAt": "2026-09-01T07:30:00+00:00",
            "impactAction": "delay",
            "delayHours": 2,
        }, **self.actor)
        reservation.refresh_from_db()
        first.refresh_from_db()
        self.assertEqual(reservation.status, "delayed")
        self.assertEqual(first.status, "blocked")
        recover_workshop_fault(fault.id, "维修完成", **self.actor)
        advance_workshop_task(first.task_no, "start", {}, **self.actor)
        advance_workshop_task(first.task_no, "complete", {"completedQuantity": 1}, **self.actor)
        first.refresh_from_db()
        self.assertEqual(first.status, "in_progress")
        advance_workshop_task(first.task_no, "complete", {"completedQuantity": 2}, **self.actor)
        advance_workshop_task(first.task_no, "inspect", {"conclusion": "检验合格", "attachments": ["workshop-inspection.pdf"]}, **self.actor)
        advance_workshop_task(first.task_no, "set_wage", {"method": "计件", "value": 200}, **self.actor)
        first.refresh_from_db()
        first.detail["wage"]["enteredAt"] = (timezone.now() - timedelta(hours=25)).isoformat()
        first.save(update_fields=["detail", "updated_at"])
        with self.assertRaisesRegex(DomainError, "工资已锁定"):
            advance_workshop_task(first.task_no, "set_wage", {"method": "计件", "value": 240}, **self.actor)
        advance_workshop_task(first.task_no, "request_wage_change", {"reason": "补充返工工时"}, **self.actor)
        with self.assertRaisesRegex(DomainError, "申请人自己审批"):
            advance_workshop_task(first.task_no, "approve_wage_change", {}, **self.actor)
        advance_workshop_task(
            first.task_no,
            "approve_wage_change",
            {},
            actor_id="wage-manager",
            actor_name="工资审批人",
        )
        advance_workshop_task(first.task_no, "set_wage", {"method": "计件", "value": 240}, **self.actor)
        first.refresh_from_db()
        self.assertEqual(first.detail["wage"]["value"], 240.0)

    @patch("platform_auth.middleware.introspect_auth_token")
    def test_wage_change_approval_requires_manager_and_rejects_self_approval(self, introspect):
        identities = {
            "production-token": {
                "userId": "wage-production", "name": "工资申请人",
                "actorUserId": "wage-production", "actorName": "工资申请人",
                "canUseSystemAdmin": False,
                "claims": {"sub": "wage-production", "businessRoles": ["production"]},
            },
            "self-manager-token": {
                "userId": "wage-production", "name": "工资申请人",
                "actorUserId": "wage-production", "actorName": "工资申请人",
                "canUseSystemAdmin": False,
                "claims": {"sub": "wage-production", "businessRoles": ["manager"]},
            },
            "manager-token": {
                "userId": "wage-manager", "name": "工资审批人",
                "actorUserId": "wage-manager", "actorName": "工资审批人",
                "canUseSystemAdmin": False,
                "claims": {"sub": "wage-manager", "businessRoles": ["manager"]},
            },
        }
        introspect.side_effect = lambda token, **_kwargs: identities[token]
        order = self.create_order("WAGE-APPROVAL")
        task = create_workshop_task({
            "orderNo": order.order_no,
            "productNo": order.products.get().product_no,
            "workshop": "sheet",
            "processName": "工资审批验证",
            "quantity": 2,
        }, **self.actor)
        task.detail = {
            **task.detail,
            "wage": {
                "method": "计件",
                "value": 200.0,
                "enteredAt": (timezone.now() - timedelta(hours=25)).isoformat(),
                "enteredBy": "工资申请人",
            },
        }
        task.save(update_fields=["detail", "updated_at"])
        path = f"/api/production-order-new/workshop-tasks/{task.task_no}"

        requested = self.client.post(
            f"{path}/request_wage_change",
            data={"reason": "补充加工工时"},
            content_type="application/json",
            HTTP_AUTHORIZATION="Bearer production-token",
        )
        self.assertEqual(requested.status_code, 200, requested.content.decode("utf-8"))
        production_approval = self.client.post(
            f"{path}/approve_wage_change",
            data={},
            content_type="application/json",
            HTTP_AUTHORIZATION="Bearer production-token",
        )
        self.assertEqual(production_approval.status_code, 403)
        self.assertEqual(production_approval.json()["code"], "BUSINESS_ACTION_FORBIDDEN")
        self_approval = self.client.post(
            f"{path}/approve_wage_change",
            data={},
            content_type="application/json",
            HTTP_AUTHORIZATION="Bearer self-manager-token",
        )
        self.assertEqual(self_approval.status_code, 403)
        self.assertEqual(self_approval.json()["code"], "WAGE_CHANGE_SELF_APPROVAL")
        approved = self.client.post(
            f"{path}/approve_wage_change",
            data={},
            content_type="application/json",
            HTTP_AUTHORIZATION="Bearer manager-token",
        )
        self.assertEqual(approved.status_code, 200, approved.content.decode("utf-8"))
        request = approved.json()["item"]["detail"]["wageChangeRequest"]
        self.assertEqual(request["status"], "approved")
        self.assertEqual(request["requestedById"], "wage-production")
        self.assertEqual(request["approvedBy"], "工资审批人")

    def test_split_process_hours_derive_workshop_tasks_without_duplicates_and_lock_started_work(self):
        order = self.create_order("DERIVED-WORKSHOP")
        product = order.products.get()
        items = [{
            "splitNo": "CLOSE-SPLIT-DERIVED-01",
            "category": "part",
            "name": "定制柜体",
            "quantity": 2,
            "unit": "套",
            "owner": "车间经办",
            "processHours": {"sheet": 3, "wood": 4, "assembly": 2},
            "drawings": ["cabinet-drawing.pdf"],
        }]
        replace_product_splits(order.order_no, product.product_no, items, **self.actor)
        tasks = product.workshop_tasks.filter(derivation_key__isnull=False)
        self.assertEqual(tasks.count(), 3)
        self.assertEqual(set(tasks.values_list("workshop", flat=True)), {"sheet", "wood", "assembly"})

        replace_product_splits(order.order_no, product.product_no, items, **self.actor)
        self.assertEqual(product.workshop_tasks.filter(derivation_key__isnull=False).count(), 3)
        assembly = product.workshop_tasks.get(workshop="assembly", derivation_key__isnull=False)
        self.assertEqual(assembly.standard_hours, Decimal("2"))

        changed = [{**items[0], "processHours": {"sheet": 3, "wood": 4, "assembly": 3}}]
        replace_product_splits(order.order_no, product.product_no, changed, **self.actor)
        assembly.refresh_from_db()
        self.assertEqual(assembly.standard_hours, Decimal("3"))

        self.assertEqual(assembly.detail["capacitySnapshot"]["standardHoursPerUnit"], 3.0)
        self.assertEqual(assembly.detail["capacitySnapshot"]["estimatedHours"], 6.0)
        self.assertEqual(
            assembly.detail["capacitySnapshot"]["estimatedDays"],
            round(6 / (
                assembly.detail["capacitySnapshot"]["totalStaff"]
                * assembly.detail["capacitySnapshot"]["dailyHours"]
            ), 4),
        )

        resource = create_workshop_resource({
            "resourceNo": "DERIVED-ASSEMBLY-GROUP", "workshop": "assembly",
            "resourceType": "group", "name": "装配1组", "capacity": 1,
        }, **self.actor)
        # Derived tasks are visible during order preparation, but resource
        # reservations become operational only after the order is accepted.
        accept_order(order.order_no, **self.actor)
        reserve_workshop_resource(assembly.task_no, {
            "resourceNo": resource.resource_no,
            "plannedStart": "2026-10-01T08:00:00+00:00",
            "plannedEnd": "2026-10-01T12:00:00+00:00",
        }, **self.actor)
        with self.assertRaisesRegex(DomainError, "已有执行、预约或车间历史"):
            replace_product_splits(order.order_no, product.product_no, [{**items[0], "processHours": {"sheet": 3, "wood": 4, "assembly": 5}}], **self.actor)
        assembly.refresh_from_db()
        self.assertEqual(assembly.standard_hours, Decimal("3"))

    def test_external_supply_source_does_not_derive_or_retain_workshop_tasks(self):
        order = create_order({
            "orderNo": "CLOSE-EXTERNAL-SOURCE-TASK",
            "title": "外购来源任务门禁",
            "customer": "内部测试客户",
            "orderType": "internal",
            "internalAttribute": "内部研发",
            "sales": "闭环销售",
            "owner": "闭环经办",
            "shipDate": "2026-12-20",
            "paymentTerms": "按合同节点付款",
            "products": [{
                "productNo": "CLOSE-P-EXTERNAL-SOURCE-TASK",
                "name": "外购整机",
                "quantity": 1,
                "unit": "套",
                "unitPrice": 1000,
                "costPrice": 500,
                "dueDate": "2026-12-15",
                "customRequirements": {"makeBuy": "外购"},
                "processHours": {"sheet": 2, "wood": 1, "assembly": 1},
            }],
        }, **self.actor)
        product = order.products.get()
        self.assertFalse(product.workshop_tasks.filter(derivation_key__isnull=False).exists())
        with self.assertRaisesRegex(DomainError, "外购或库存产品"):
            create_workshop_task({
                "orderNo": order.order_no,
                "productNo": product.product_no,
                "workshop": "sheet",
                "processName": "不应创建的自制任务",
                "quantity": product.quantity,
                "unit": product.unit,
            }, **self.actor)

        # A source change before acceptance must also remove a task that was
        # derived while the product was previously marked self-made.
        update_product(order.order_no, product.product_no, {
            "customRequirements": {"makeBuy": "自制"},
            "processHours": {"sheet": 2, "wood": 0, "assembly": 0},
        }, **self.actor)
        product.refresh_from_db()
        self.assertEqual(product.workshop_tasks.filter(derivation_key__isnull=False).count(), 1)
        update_product(order.order_no, product.product_no, {
            "customRequirements": {"makeBuy": "外购"},
            "processHours": {"sheet": 2, "wood": 0, "assembly": 0},
        }, **self.actor)
        self.assertFalse(product.workshop_tasks.filter(derivation_key__isnull=False).exists())

    def test_split_catalog_and_bom_snapshots_are_persisted_and_merged(self):
        order = self.create_order("SPLIT-SNAPSHOT-PERSIST")
        product = order.products.get()
        bom = {
            "bomNo": "BOM-SPLIT-PERSIST-01",
            "treeRows": [{"materialCode": "MAT-SPLIT-PERSIST-01", "quantity": 2}],
        }
        first = {
            "splitNo": "CLOSE-SPLIT-SNAPSHOT-PERSIST-01",
            "category": "module",
            "name": "快照部件",
            "quantity": 1,
            "unit": "件",
            "source": "内部产品库",
            "catalogSnapshot": {"code": "CAT-SPLIT-PERSIST-01", "name": "目录部件", "bom": bom},
            "extra": {"customField": "保留字段"},
        }
        replace_product_splits(order.order_no, product.product_no, [first], **self.actor)
        split = product.split_items.get()
        self.assertEqual(split.extra["catalogSnapshot"]["code"], "CAT-SPLIT-PERSIST-01")
        self.assertEqual(split.extra["bom"], bom)
        self.assertEqual(split.extra["customField"], "保留字段")

        # An edit that changes only the visible split fields must retain the
        # execution snapshots and arbitrary extra keys from the prior row.
        second = {**first, "name": "快照部件（修订）", "extra": {"newField": "本次补充"}}
        second.pop("catalogSnapshot")
        replace_product_splits(order.order_no, product.product_no, [second], **self.actor)
        split = product.split_items.get()
        self.assertEqual(split.name, "快照部件（修订）")
        self.assertEqual(split.extra["catalogSnapshot"]["code"], "CAT-SPLIT-PERSIST-01")
        self.assertEqual(split.extra["bom"], bom)
        self.assertEqual(split.extra["customField"], "保留字段")
        self.assertEqual(split.extra["newField"], "本次补充")

    def test_non_order_shipping_and_finance_are_persisted_without_empty_order_audit(self):
        with self.assertRaisesRegex(DomainError, "内容名称"):
            create_shipment({
                "kind": "non_order",
                "customer": "临时往来客户",
                **self.crm_customer_payload("临时往来客户", "CRM-TEMP-RELATION"),
                "shippingAddress": "临时收货地址",
                "items": [{"productName": "", "quantity": 1, "unit": "件"}],
            }, **self.actor)
        self.assertFalse(Shipment.objects.filter(customer="临时往来客户").exists())

        shipment = create_shipment({
            "kind": "non_order",
            "customer": "临时往来客户",
            **self.crm_customer_payload("临时往来客户", "CRM-TEMP-RELATION"),
            "shippingAddress": "临时收货地址",
            "attachments": ["dispatch.pdf"],
            "items": [{"productName": "样品展示架", "quantity": 2, "unit": "套", "note": "展会借用"}],
        }, **self.actor)
        shipment_item = shipment.items.get()
        confirm_arrival(shipment.shipment_no, {
            "receivedBy": "临时签收人",
            "receiptFiles": ["non-order-receipt.pdf"],
            "items": [{"id": shipment_item.id, "deliveredQuantity": 2, "packageStatus": "包装完整"}],
        }, **self.actor)
        close_shipment(shipment.shipment_no, **self.actor)
        shipment.refresh_from_db()
        self.assertEqual(shipment.status, "closed")

        before_records = WorkflowRecord.objects.count()
        task = create_finance_task("invoice", {
            "nonOrder": True,
            "customer": "临时往来客户",
            **self.crm_customer_payload("临时往来客户", "CRM-TEMP-RELATION"),
            "owner": "闭环经办",
            "title": "临时往来客户发票抬头",
            "businessDate": "2026-08-12",
            "invoiceDate": "2026-08-13",
            "invoiceType": "电子发票",
            "invoiceAttribute": "服务费",
            "invoiceNo": "NO-INV-001",
            "invoiceFiles": ["invoice.pdf"],
            "signFiles": ["invoice-handoff.pdf"],
            "signRecord": "客户确认电子发票无误",
            "items": [{
                "name": "现场技术服务",
                "code": "SERVICE-001",
                "quantity": 2,
                "unit": "次",
                "unitPrice": 300,
                "amount": 600,
                "taxRate": 6,
                "note": "非订单服务",
            }],
        }, **self.actor)
        self.assertEqual(WorkflowRecord.objects.count(), before_records)
        self.assertTrue(task.detail["nonOrder"])
        self.assertEqual(task.detail["contents"][0]["name"], "现场技术服务")
        task.refresh_from_db()
        self.assertEqual(task.status, "completed")
        self.assertEqual(task.phase, "handoff")
        self.assertEqual(task.items.get().completed_amount, Decimal("600"))
        self.assertEqual(task.detail["title"], "临时往来客户发票抬头")
        self.assertEqual(task.detail["invoiceNo"], "NO-INV-001")
        self.assertEqual(task.detail["invoiceDate"], "2026-08-13")
        self.assertEqual(task.detail["signRecord"], "客户确认电子发票无误")
        self.assertEqual(task.attachments, ["invoice.pdf", "invoice-handoff.pdf"])
        self.assertEqual(WorkflowRecord.objects.count(), before_records)

        with self.assertRaises(DomainError) as caught:
            create_finance_task("payment", {
                "nonOrder": True,
                "customer": "临时往来客户",
                **self.crm_customer_payload("临时往来客户", "CRM-TEMP-RELATION"),
                "paymentAttribute": "服务费",
                "paymentMethod": "银行转账",
                "items": [{
                    "name": "金额不匹配记录", "quantity": 2, "unit": "次",
                    "unitPrice": 100, "amount": 199,
                }],
            }, **self.actor)
        self.assertEqual(caught.exception.code, "NON_ORDER_AMOUNT_MISMATCH")

    @patch("production_order_new_api.org_client.get_auth_organization_snapshot")
    @patch("platform_auth.middleware.introspect_auth_token")
    @patch("production_order_new_api.api.crm_guards.verify_crm_customer_payload")
    def test_non_order_shipment_edit_preserves_number_and_writes_revision_history(self, verify_customer, introspect, directory):
        introspect.return_value = {
            "userId": "shipment-manager", "name": "发货管理员", "actorUserId": "shipment-manager",
            "actorName": "发货管理员", "canUseSystemAdmin": True,
            "claims": {"sub": "shipment-manager"},
        }
        directory.return_value = ([], [{
            "userId": "shipment-manager", "rawName": "发货管理员",
            "status": "active", "accountStatus": "enabled",
        }], 1)
        crm_edit_snapshot = {
            "source": "crm",
            "id": "CRM-EDIT-BEFORE",
            "customerId": "CRM-EDIT-BEFORE",
            "name": "编辑后客户",
        }

        def verify(payload, *_args, **_kwargs):
            return {
                **payload,
                "crmCustomerId": "CRM-EDIT-BEFORE",
                "crmCustomerSnapshot": crm_edit_snapshot,
                "customer": "编辑后客户",
                "customerName": "编辑后客户",
            }

        verify_customer.side_effect = verify
        headers = {"HTTP_AUTHORIZATION": "Bearer shipment-manager-token"}
        shipment = create_shipment({
            "kind": "non_order",
            "customer": "编辑前客户",
            **self.crm_customer_payload("编辑前客户", "CRM-EDIT-BEFORE"),
            "shippingAddress": "编辑前地址",
            "logisticsMode": "物流发货",
            "feeOwner": "客户承担",
            "items": [{"productName": "补寄配件", "quantity": 2, "unit": "件"}],
        }, **self.actor)

        response = self.client.patch(
            f"/api/production-order-new/shipments/{shipment.shipment_no}",
            data={
                "customer": "编辑后客户",
                "crmCustomerId": "CRM-EDIT-BEFORE",
                "crmCustomerSnapshot": crm_edit_snapshot,
                "ownerId": "shipment-manager",
                "owner": "发货管理员",
                "shippingAddress": "编辑后地址",
                "logisticsMode": "快递寄送",
                "carrier": "顺丰速运",
                "trackingNo": "SF-BROWSER-001",
                "feeOwner": "供方承担",
                "freightAmount": 88,
                "note": "补充完整物流资料",
                "attachments": ["shipment-edit.pdf"],
            },
            content_type="application/json",
            **headers,
        )
        self.assertEqual(response.status_code, 200, response.content.decode("utf-8"))
        item = response.json()["item"]
        self.assertEqual(item["shipmentNo"], shipment.shipment_no)
        self.assertEqual(item["customer"], "编辑后客户")
        self.assertEqual(item["trackingNo"], "SF-BROWSER-001")
        self.assertEqual(item["items"][0]["quantity"], 2.0)
        self.assertEqual(len(item["revisions"]), 1)
        self.assertEqual(item["revisions"][0]["actorName"], "发货管理员")
        self.assertEqual(item["revisions"][0]["beforeState"]["customer"], "编辑前客户")
        self.assertEqual(item["revisions"][0]["afterState"]["customer"], "编辑后客户")
        freight_expense_no = f"FREIGHT-{shipment.shipment_no}"[:64]
        self.assertTrue(Expense.objects.filter(pk=freight_expense_no, amount=88).exists())

        customer_paid = self.client.patch(
            f"/api/production-order-new/shipments/{shipment.shipment_no}",
            data={
                "customer": "编辑后客户",
                "crmCustomerId": "CRM-EDIT-BEFORE",
                "crmCustomerSnapshot": crm_edit_snapshot,
                "ownerId": "shipment-manager",
                "owner": "发货管理员",
                "shippingAddress": "编辑后地址",
                "logisticsMode": "快递寄送",
                "feeOwner": "客户承担",
                "freightAmount": None,
            },
            content_type="application/json",
            **headers,
        )
        self.assertEqual(customer_paid.status_code, 200, customer_paid.content.decode("utf-8"))
        self.assertFalse(Expense.objects.filter(pk=freight_expense_no).exists())

        supplier_paid = self.client.patch(
            f"/api/production-order-new/shipments/{shipment.shipment_no}",
            data={
                "customer": "编辑后客户",
                "crmCustomerId": "CRM-EDIT-BEFORE",
                "crmCustomerSnapshot": crm_edit_snapshot,
                "ownerId": "shipment-manager",
                "owner": "发货管理员",
                "shippingAddress": "编辑后地址",
                "logisticsMode": "快递寄送",
                "feeOwner": "供方承担",
                "freightAmount": 88,
            },
            content_type="application/json",
            **headers,
        )
        self.assertEqual(supplier_paid.status_code, 200, supplier_paid.content.decode("utf-8"))
        freight_expense = Expense.objects.get(pk=freight_expense_no)
        allocation_order = self.create_order("FREIGHT-EDIT-GATE")
        allocate_expense(freight_expense.expense_no, [{
            "orderNo": allocation_order.order_no,
            "amount": 88,
        }], **self.actor)
        revisions_before_block = shipment.revisions.count()
        blocked_freight = self.client.patch(
            f"/api/production-order-new/shipments/{shipment.shipment_no}",
            data={
                "customer": "编辑后客户",
                "crmCustomerId": "CRM-EDIT-BEFORE",
                "crmCustomerSnapshot": crm_edit_snapshot,
                "ownerId": "shipment-manager",
                "owner": "发货管理员",
                "shippingAddress": "编辑后地址",
                "logisticsMode": "快递寄送",
                "feeOwner": "供方承担",
                "freightAmount": 99,
            },
            content_type="application/json",
            **headers,
        )
        self.assertEqual(blocked_freight.status_code, 409, blocked_freight.content.decode("utf-8"))
        self.assertEqual(blocked_freight.json()["code"], "FREIGHT_EXPENSE_ALLOCATED")
        shipment.refresh_from_db()
        freight_expense.refresh_from_db()
        self.assertEqual(shipment.freight_amount, Decimal("88"))
        self.assertEqual(freight_expense.amount, Decimal("88"))
        self.assertEqual(shipment.revisions.count(), revisions_before_block)

        order = self.create_order("SHIPMENT-EDIT-GATE")
        accept_order(order.order_no, **self.actor)
        product = self.execute_to_warehouse(order)
        order_shipment = create_shipment({
            "orderNo": order.order_no,
            "shippingAddress": "订单发货地址",
            "feeOwner": "客户承担",
            "items": [{"productNo": product.product_no, "quantity": 1}],
        }, **self.actor)
        rejected = self.client.patch(
            f"/api/production-order-new/shipments/{order_shipment.shipment_no}",
            data={"customer": "试图修改订单发货"},
            content_type="application/json",
            **headers,
        )
        self.assertEqual(rejected.status_code, 409, rejected.content.decode("utf-8"))
        self.assertEqual(rejected.json()["code"], "NON_ORDER_SHIPMENT_REQUIRED")
        order_shipment.refresh_from_db()
        self.assertEqual(order_shipment.customer, order.customer)
        self.assertFalse(order_shipment.revisions.exists())

    def test_payment_attribute_uses_settings_and_is_persisted_separately_from_method(self):
        order = self.create_order("PAYMENT-ATTRIBUTE")
        product = order.products.get()
        with self.assertRaises(DomainError) as caught:
            create_finance_task("payment", {
                "customer": order.customer,
                "paymentAttribute": "伪造属性",
                "paymentMethod": "银行转账",
                "items": [{"orderNo": order.order_no, "productNo": product.product_no, "amount": 100}],
            }, **self.actor)
        self.assertEqual(caught.exception.code, "INVALID_PAYMENT_ATTRIBUTE")
        self.assertFalse(FinanceTask.objects.filter(items__order=order).exists())

        task = create_finance_task("payment", {
            "customer": order.customer,
            "paymentAttribute": "材料费",
            "paymentMethod": "承兑汇票",
            "items": [{"orderNo": order.order_no, "productNo": product.product_no, "amount": 100}],
        }, **self.actor)
        self.assertEqual(task.payment_attribute, "材料费")
        self.assertEqual(task.payment_method, "承兑汇票")

    def test_order_node_expense_registration_is_atomic_and_synchronized(self):
        order = self.create_order("NODE-EXPENSE")
        before_expenses = Expense.objects.count()
        before_records = WorkflowRecord.objects.count()
        with self.assertRaises(DomainError) as caught:
            register_order_expense(order.order_no, {
                "category": "安装费用",
                "subject": "安装费",
                "productNo": "NOT-IN-ORDER",
                "amount": 360,
                "incurredAt": "2026-08-12T10:00:00+00:00",
            }, **self.actor)
        self.assertEqual(caught.exception.code, "INVALID_EXPENSE_PRODUCT")
        self.assertEqual(Expense.objects.count(), before_expenses)
        self.assertEqual(WorkflowRecord.objects.count(), before_records)

        product = order.products.get()
        expense = register_order_expense(order.order_no, {
            "category": "安装费用",
            "subject": "安装费",
            "productNo": product.product_no,
            "amount": 360,
            "incurredAt": "2026-08-12T10:00:00+00:00",
            "note": "现场安装人工费",
            "attachments": ["installation-expense.pdf"],
        }, **self.actor)
        allocation = expense.allocations.get()
        self.assertEqual(expense.status, "allocated")
        self.assertEqual(expense.customer, order.customer)
        self.assertEqual(expense.sales, order.sales)
        self.assertEqual(allocation.order_id, order.order_no)
        self.assertEqual(allocation.product_id, product.product_no)
        record = WorkflowRecord.objects.get(order=order, action="allocate", step_id="expense")
        self.assertIn(expense.expense_no, record.note)

    def test_expense_allocation_reopens_confirmation_and_blocks_bonus_settled_orders(self):
        order = self.create_order("EXPENSE-BONUS-GATE")
        confirm_order_expenses(order.order_no, **self.actor)
        order.refresh_from_db()
        self.assertIsNotNone(order.expenses_confirmed_at)

        expense = create_expense({
            "category": "安装费用",
            "subject": "安装费",
            "amount": 120,
            "incurredAt": "2026-08-12T09:00:00+00:00",
        }, **self.actor)
        allocate_expense(expense.expense_no, [{
            "orderNo": order.order_no,
            "amount": 120,
        }], **self.actor)
        order.refresh_from_db()
        self.assertIsNone(order.expenses_confirmed_at)
        self.assertTrue(WorkflowRecord.objects.filter(
            order=order,
            step_id="expense",
            action="allocate",
        ).exists())

        order.stage = "done"
        order.completed_at = timezone.now()
        order.save(update_fields=["stage", "completed_at", "updated_at"])
        create_bonus_settlement({
            "sales": order.sales,
            "reviewer": "财务主管",
            "periodStart": "2026-01-01",
            "periodEnd": "2026-12-31",
            "orderNos": [order.order_no],
        }, **self.actor)
        blocked = create_expense({
            "category": "安装费用",
            "subject": "安装费",
            "amount": 80,
            "incurredAt": "2026-08-12T10:00:00+00:00",
        }, **self.actor)
        with self.assertRaises(DomainError) as caught:
            allocate_expense(blocked.expense_no, [{
                "orderNo": order.order_no,
                "amount": 80,
            }], **self.actor)
        self.assertEqual(caught.exception.code, "BONUS_SETTLED_EXPENSE_FORBIDDEN")
        blocked.refresh_from_db()
        self.assertEqual(blocked.allocated_amount, Decimal("0"))
        self.assertFalse(blocked.allocations.exists())

    @patch("platform_auth.middleware.introspect_auth_token")
    def test_shipping_finance_and_expense_statistics_use_full_scoped_querysets(self, introspect):
        introspect.return_value = {
            "userId": "stats-manager", "name": "统计管理员", "actorUserId": "stats-manager",
            "actorName": "统计管理员", "canUseSystemAdmin": True,
            "claims": {"sub": "stats-manager"},
        }
        headers = {"HTTP_AUTHORIZATION": "Bearer stats-manager-token"}
        for index, customer in enumerate(["统计客户甲", "统计客户甲", "统计客户乙"], 1):
            create_shipment({
                "kind": "non_order",
                "customer": customer,
                **self.crm_customer_payload(customer, f"CRM-STATS-{ 'A' if customer == '统计客户甲' else 'B' }"),
                "shippingAddress": f"统计地址 {index}",
                "feeOwner": "客户承担",
                "items": [{"productName": f"样品 {index}", "quantity": index, "unit": "件"}],
            }, **self.actor)
        for index, amount in enumerate([120, 280], 1):
            create_finance_task("invoice", {
                "nonOrder": True,
                "customer": "统计客户甲",
                **self.crm_customer_payload("统计客户甲", "CRM-STATS-A"),
                "businessDate": "2026-08-12",
                "invoiceType": "电子发票",
                "invoiceAttribute": "服务费",
                "items": [{
                    "name": f"统计服务 {index}", "quantity": 1, "unit": "项",
                    "unitPrice": amount, "amount": amount, "taxRate": 6,
                }],
            }, **self.actor)
        expense_order = self.create_order("EXPENSE-STATS")
        for index, (category, amount) in enumerate([
            ("安装费用", 100),
            ("安装费用", 200),
            ("运输费用", 300),
        ], 1):
            expense = create_expense({
                "category": category,
                "amount": amount,
                "incurredAt": f"2026-08-{9 + index:02d}T09:00:00+00:00",
            }, **self.actor)
            allocate_expense(expense.expense_no, [{
                "orderNo": expense_order.order_no,
                "amount": amount,
            }], **self.actor)

        shipping = self.client.get(
            "/api/production-order-new/shipments?limit=1&statsKind=non_order&statsCustomer=统计客户",
            **headers,
        )
        self.assertEqual(shipping.status_code, 200)
        self.assertEqual(len(shipping.json()["items"]), 1)
        self.assertEqual(shipping.json()["statistics"]["batchCount"], 3)
        self.assertEqual(shipping.json()["statistics"]["itemCount"], 3)
        self.assertEqual(shipping.json()["statistics"]["totalQuantity"], 6.0)

        finance = self.client.get(
            "/api/production-order-new/finance/invoice/tasks?limit=1&statsScope=non_order&statsCustomer=统计客户甲&statsAttribute=服务费",
            **headers,
        )
        self.assertEqual(finance.status_code, 200)
        self.assertEqual(len(finance.json()["items"]), 1)
        self.assertEqual(finance.json()["statistics"]["taskCount"], 2)
        self.assertEqual(finance.json()["statistics"]["requestedAmount"], 400.0)
        self.assertEqual(finance.json()["statistics"]["completedAmount"], 400.0)
        self.assertEqual(finance.json()["statistics"]["pendingAmount"], 0.0)

        expenses = self.client.get(
            f"/api/production-order-new/expenses?limit=1&statsSales={expense_order.sales}&statsCategory=安装费用&statsDateFrom=2026-08-01&statsDateTo=2026-08-31",
            **headers,
        )
        self.assertEqual(expenses.status_code, 200)
        self.assertEqual(len(expenses.json()["items"]), 1)
        self.assertEqual(expenses.json()["statistics"]["allocationCount"], 2)
        self.assertEqual(expenses.json()["statistics"]["totalAmount"], 300.0)
        self.assertEqual(expenses.json()["statistics"]["orderCount"], 1)
        self.assertEqual(expenses.json()["statistics"]["byCategory"], [{
            "category": "安装费用",
            "amount": 300.0,
            "count": 2,
            "orderCount": 1,
        }])

    @patch("platform_auth.middleware.introspect_auth_token")
    def test_customer_relation_summary_reconciles_partial_business_amounts(self, introspect):
        introspect.return_value = {
            "userId": "relation-manager", "name": "往来管理员", "actorUserId": "relation-manager",
            "actorName": "往来管理员", "canUseSystemAdmin": True,
            "claims": {"sub": "relation-manager"},
        }
        headers = {"HTTP_AUTHORIZATION": "Bearer relation-manager-token"}
        order = self.create_order("RELATION-PARTIAL")
        accept_order(order.order_no, **self.actor)
        product = self.execute_to_warehouse(order)
        create_shipment({
            "orderNo": order.order_no,
            "shippingAddress": "部分发货地址",
            "feeOwner": "客户承担",
            "items": [{"productNo": product.product_no, "quantity": 1}],
        }, **self.actor)
        invoice = create_finance_task("invoice", {
            "customer": order.customer,
            "invoiceType": "电子发票",
            "invoiceAttribute": "材料费",
            "items": [{"orderNo": order.order_no, "productNo": product.product_no, "amount": 1000}],
        }, **self.actor)
        advance_finance_task(invoice.task_no, "start", {}, **self.actor)
        advance_finance_task(invoice.task_no, "execute", {
            "attachments": ["partial-invoice.pdf"],
            "items": [{"id": invoice.items.get().id, "completedAmount": 600}],
            "detail": {"invoiceNo": "PARTIAL-INV-001", "invoiceDate": "2026-08-12"},
        }, **self.actor)
        receipt = create_receipt({
            "customer": order.customer,
            "amount": 500,
            "receivedAt": "2026-08-12T09:00:00+00:00",
            "bankReference": "PARTIAL-BANK-001",
        }, **self.actor)
        allocate_receipt(receipt.receipt_no, [{
            "orderNo": order.order_no,
            "productNo": product.product_no,
            "amount": 500,
        }], **self.actor)

        response = self.client.get(
            f"/api/production-order-new/customer-relations?customer={order.customer}",
            **headers,
        )
        self.assertEqual(response.status_code, 200)
        summary = response.json()["summary"]
        self.assertEqual(summary["orderAmount"], 2000.0)
        self.assertEqual(summary["shipmentDone"], 1000.0)
        self.assertEqual(summary["shipmentPending"], 1000.0)
        self.assertEqual(summary["invoiceDone"], 600.0)
        self.assertEqual(summary["invoicePending"], 1400.0)
        self.assertEqual(summary["paymentDone"], 500.0)
        self.assertEqual(summary["paymentPending"], 1500.0)

    @patch("platform_auth.middleware.introspect_auth_token")
    def test_non_order_finance_and_shipping_flow_into_customer_relations(self, introspect):
        introspect.return_value = {
            "userId": "relation-manager", "name": "往来管理员", "actorUserId": "relation-manager",
            "actorName": "往来管理员", "canUseSystemAdmin": True,
            "claims": {"sub": "relation-manager"},
        }
        headers = {"HTTP_AUTHORIZATION": "Bearer relation-manager-token"}
        shipment = create_shipment({
            "kind": "non_order",
            "customer": "非订单往来客户",
            **self.crm_customer_payload("非订单往来客户", "CRM-NONORDER-RELATION"),
            "owner": "非订单经办",
            "shipmentDate": "2026-08-12",
            "shippingAddress": "非订单往来地址",
            "items": [{"productName": "售后补寄包", "quantity": 1, "unit": "包"}],
        }, **self.actor)
        finance = create_finance_task("payment", {
            "nonOrder": True,
            "customer": "非订单往来客户",
            **self.crm_customer_payload("非订单往来客户", "CRM-NONORDER-RELATION"),
            "owner": "非订单经办",
            "businessDate": "2026-08-12",
            "receivedAt": "2026-08-13",
            "payer": "非订单付款单位",
            "paymentAttribute": "服务费",
            "paymentMethod": "银行转账",
            "receiptNo": "NON-ORDER-RCPT-001",
            "receiptFiles": ["non-order-receipt.pdf"],
            "signFiles": ["non-order-confirm.pdf"],
            "signRecord": "客户确认到账",
            "items": [{
                "name": "售后服务回款", "quantity": 1, "unit": "项",
                "unitPrice": 360, "amount": 360, "taxRate": 0,
            }],
        }, **self.actor)

        response = self.client.get(
            "/api/production-order-new/customer-relations?customer=非订单往来客户&dateFrom=2026-08-01&dateTo=2026-08-31",
            **headers,
        )
        self.assertEqual(response.status_code, 200, response.content.decode("utf-8"))
        payload = response.json()
        self.assertEqual(payload["summary"]["orderCount"], 0)
        self.assertEqual(payload["summary"]["shipmentCount"], 1)
        self.assertIn("非订单往来客户", payload["filters"]["customers"])
        self.assertIn("闭环测试员", payload["filters"]["sales"])
        self.assertEqual(payload["subjects"]["shipments"][0]["shipmentNo"], shipment.shipment_no)
        payment = payload["subjects"]["payments"][0]
        self.assertEqual(payment["taskNo"], finance.task_no)
        self.assertTrue(payment["nonOrder"])
        self.assertEqual(payment["completedAmount"], 360.0)
        self.assertEqual(payment["number"], "NON-ORDER-RCPT-001")
        self.assertEqual(payment["counterparty"], "非订单付款单位")
        self.assertEqual(payment["signRecord"], "客户确认到账")

    @patch("platform_auth.middleware.introspect_auth_token")
    def test_customer_relations_inherit_crm_identity_for_legacy_order_rows(self, introspect):
        """CRM customer views must retain order-linked rows from legacy records."""
        introspect.return_value = {
            "userId": "legacy-relations-manager",
            "name": "历史往来管理员",
            "actorUserId": "legacy-relations-manager",
            "actorName": "历史往来管理员",
            "canUseSystemAdmin": True,
            "claims": {"sub": "legacy-relations-manager", "businessRoles": ["manager"]},
        }
        headers = {"HTTP_AUTHORIZATION": "Bearer legacy-relations-token"}
        order = self.create_order("CRM-RELATIONS-LEGACY", order_type="external")
        order.crm_customer_id = "CRM-RELATIONS-001"
        order.crm_customer_snapshot = {
            "id": "CRM-RELATIONS-001",
            "customerId": "CRM-RELATIONS-001",
            "name": order.customer,
        }
        order.save(update_fields=["crm_customer_id", "crm_customer_snapshot", "updated_at"])
        product = order.products.get()

        # Simulate rows written before the task/shipment CRM columns existed.
        shipment = Shipment.objects.create(
            shipment_no="SHIP-CRM-RELATIONS-LEGACY",
            kind="order",
            order=order,
            customer=order.customer,
            shipping_address="历史客户收货地址",
            status="in_transit",
        )
        ShipmentItem.objects.create(
            shipment=shipment,
            product=product,
            product_name=product.name,
            quantity=1,
            unit=product.unit,
        )
        invoice = create_finance_task("invoice", {
            "customer": order.customer,
            "invoiceType": "电子发票",
            "invoiceAttribute": "材料费",
            "items": [{
                "orderNo": order.order_no,
                "productNo": product.product_no,
                "amount": 100,
            }],
        }, **self.actor)
        FinanceTask.objects.filter(pk=invoice.pk).update(crm_customer_id="", crm_customer_snapshot={})

        response = self.client.get(
            "/api/production-order-new/customer-relations?crmCustomerId=CRM-RELATIONS-001",
            **headers,
        )
        self.assertEqual(response.status_code, 200, response.content.decode("utf-8"))
        payload = response.json()
        self.assertEqual(payload["summary"]["orderCount"], 1)
        self.assertEqual(payload["subjects"]["shipments"][0]["shipmentNo"], shipment.shipment_no)
        self.assertEqual(payload["subjects"]["shipments"][0]["crmCustomerId"], "CRM-RELATIONS-001")
        self.assertEqual(payload["subjects"]["invoices"][0]["taskNo"], invoice.task_no)
        self.assertEqual(payload["subjects"]["invoices"][0]["crmCustomerId"], "CRM-RELATIONS-001")

    def test_legacy_external_order_crm_compatibility_and_one_sided_identity_guards(self):
        """Contract-stage legacy rows remain reconcilable, but identities cannot be partial."""
        legacy = self.create_order("CRM-COMPAT-LEGACY", order_type="external", legacy=True)
        legacy_product = legacy.products.get()
        legacy_product.current_step = "warehouse"
        legacy_product.step_index = 4
        legacy_product.save(update_fields=["current_step", "step_index", "updated_at"])

        invoice = create_finance_task("invoice", {
            "customer": legacy.customer,
            "invoiceType": "电子发票",
            "invoiceAttribute": "材料费",
            "items": [{
                "orderNo": legacy.order_no,
                "productNo": legacy_product.product_no,
                "amount": 100,
            }],
        }, **self.actor)
        self.assertEqual(invoice.crm_customer_id, "")

        receipt = create_receipt({
            "customer": legacy.customer,
            "amount": 100,
            "receivedAt": "2026-08-12T10:00:00+00:00",
            "paymentMethod": "银行转账",
        }, **self.actor)
        # Existing receipts can still be reconciled against legacy orders when
        # both sides are unbound; ``require_crm`` rejects only a one-sided
        # identity mismatch.
        allocate_receipt(receipt.receipt_no, [{
                "orderNo": legacy.order_no,
                "productNo": legacy_product.product_no,
                "amount": 100,
            }], require_crm=True, **self.actor)
        receipt.refresh_from_db()
        self.assertEqual(receipt.status, "claimed")

        expense = create_expense({
            "category": "运输费用",
            "subject": "搬运费",
            "customer": legacy.customer,
            "amount": 20,
            "incurredAt": "2026-08-12T10:00:00+00:00",
        }, **self.actor)
        allocate_expense(expense.expense_no, [{
                "orderNo": legacy.order_no,
                "amount": 20,
            }], require_crm=True, **self.actor)
        expense.refresh_from_db()
        self.assertEqual(expense.status, "allocated")

        shipment = create_shipment({
            "kind": "order",
            "orderNo": legacy.order_no,
            "shippingAddress": "历史客户收货地址",
            "items": [{
                "productNo": legacy_product.product_no,
                "quantity": 1,
            }],
        }, **self.actor)
        self.assertEqual(shipment.crm_customer_id, "")

        crm_snapshot = {
            "source": "crm",
            "id": "CRM-COMPAT-1",
            "customerId": "CRM-COMPAT-1",
            "name": "CRM客户",
        }
        crm_payload = {
            "crmCustomerId": "CRM-COMPAT-1",
            "crmCustomerSnapshot": crm_snapshot,
            "customer": "CRM客户",
        }
        with self.assertRaises(DomainError) as caught:
            create_finance_task("invoice", {
                **crm_payload,
                "items": [{
                    "orderNo": legacy.order_no,
                    "productNo": legacy_product.product_no,
                    "amount": 100,
                }],
            }, **self.actor)
        self.assertEqual(caught.exception.code, "CRM_CUSTOMER_REQUIRED")

        crm_receipt = create_receipt({
            **crm_payload,
            "amount": 100,
            "receivedAt": "2026-08-12T10:00:00+00:00",
            "paymentMethod": "银行转账",
        }, **self.actor)
        with self.assertRaises(DomainError) as caught:
            allocate_receipt(crm_receipt.receipt_no, [{
                "orderNo": legacy.order_no,
                "productNo": legacy_product.product_no,
                "amount": 100,
            }], require_crm=True, **self.actor)
        self.assertEqual(caught.exception.code, "CRM_CUSTOMER_REQUIRED")

        crm_expense = create_expense({
            **crm_payload,
            "category": "运输费用",
            "subject": "搬运费",
            "amount": 20,
            "incurredAt": "2026-08-12T10:00:00+00:00",
        }, **self.actor)
        with self.assertRaises(DomainError) as caught:
            allocate_expense(crm_expense.expense_no, [{
                "orderNo": legacy.order_no,
                "amount": 20,
            }], require_crm=True, **self.actor)
        self.assertEqual(caught.exception.code, "CRM_CUSTOMER_REQUIRED")

        with self.assertRaises(DomainError) as caught:
            create_shipment({
                "kind": "order",
                "orderNo": legacy.order_no,
                **crm_payload,
                "shippingAddress": "不应创建的客户地址",
                "items": [{
                    "productNo": legacy_product.product_no,
                    "quantity": 1,
                }],
            }, **self.actor)
        self.assertEqual(caught.exception.code, "CRM_CUSTOMER_REQUIRED")

        bound = self.create_order("CRM-COMPAT-BOUND", order_type="external")
        bound.crm_customer_id = "CRM-COMPAT-1"
        bound.crm_customer_snapshot = crm_snapshot
        bound.save(update_fields=["crm_customer_id", "crm_customer_snapshot", "updated_at"])
        bound_product = bound.products.get()
        inherited = create_finance_task("invoice", {
            "items": [{
                "orderNo": bound.order_no,
                "productNo": bound_product.product_no,
                "amount": 100,
            }],
        }, **self.actor)
        self.assertEqual(inherited.crm_customer_id, "CRM-COMPAT-1")
        self.assertEqual(inherited.customer, "CRM客户")

        with self.assertRaises(DomainError) as caught:
            create_finance_task("invoice", {
                "crmCustomerId": "CRM-COMPAT-2",
                "crmCustomerSnapshot": {
                    "id": "CRM-COMPAT-2",
                    "customerId": "CRM-COMPAT-2",
                    "name": "其他客户",
                },
                "items": [{
                    "orderNo": bound.order_no,
                    "productNo": bound_product.product_no,
                    "amount": 100,
                }],
            }, **self.actor)
        self.assertEqual(caught.exception.code, "CRM_CUSTOMER_MISMATCH")

    @patch("platform_auth.middleware.introspect_auth_token")
    def test_empty_crm_snapshot_is_treated_as_omitted_for_legacy_order(self, introspect):
        introspect.return_value = {
            "userId": "legacy-finance-user",
            "name": "历史财务员",
            "actorUserId": "legacy-finance-user",
            "claims": {"sub": "legacy-finance-user", "businessRoles": ["manager"]},
        }
        order = self.create_order("CRM-EMPTY-SNAPSHOT", order_type="external", legacy=True)
        product = order.products.get()
        response = self.client.post(
            "/api/production-order-new/finance/invoice/tasks",
            data={
                "customer": order.customer,
                "crmCustomerSnapshot": {},
                "invoiceType": "电子发票",
                "invoiceAttribute": "材料费",
                "items": [{
                    "orderNo": order.order_no,
                    "productNo": product.product_no,
                    "amount": 100,
                }],
            },
            content_type="application/json",
            HTTP_AUTHORIZATION="Bearer legacy-finance-token",
        )
        # Empty CRM snapshots are treated as omitted for contract-stage legacy
        # rows so historical reconciliation remains possible.
        self.assertEqual(response.status_code, 201, response.content.decode("utf-8"))
        self.assertEqual(response.json()["item"]["crmCustomerId"], "")

    @patch("platform_auth.middleware.introspect_auth_token")
    def test_customer_relation_date_range_filters_each_subject_by_its_business_date(self, introspect):
        introspect.return_value = {
            "userId": "relation-manager", "name": "往来管理员", "actorUserId": "relation-manager",
            "actorName": "往来管理员", "canUseSystemAdmin": True,
            "claims": {"sub": "relation-manager"},
        }
        headers = {"HTTP_AUTHORIZATION": "Bearer relation-manager-token"}
        historical_order = self.create_order("RELATION-DATE-HISTORICAL", order_type="external")
        current_order = self.create_order("RELATION-DATE-CURRENT", order_type="external")
        ProductionOrder.objects.filter(pk=historical_order.pk).update(
            created_at=timezone.make_aware(timezone.datetime(2025, 7, 10, 9)),
        )
        ProductionOrder.objects.filter(pk=current_order.pk).update(
            created_at=timezone.make_aware(timezone.datetime(2026, 8, 10, 9)),
        )

        current_shipment = create_shipment({
            "kind": "non_order",
            "customer": historical_order.customer,
            **self.crm_customer_payload(historical_order.customer, historical_order.crm_customer_id),
            "shippingAddress": "旧订单客户本期发货地址",
            "items": [{"productName": "旧订单客户本期发货", "quantity": 1, "unit": "件"}],
        }, **self.actor)
        old_shipment = create_shipment({
            "kind": "non_order",
            "customer": current_order.customer,
            **self.crm_customer_payload(current_order.customer, current_order.crm_customer_id),
            "shippingAddress": "本期订单客户旧发货地址",
            "items": [{"productName": "本期订单客户旧发货", "quantity": 1, "unit": "件"}],
        }, **self.actor)
        Shipment.objects.filter(pk=current_shipment.pk).update(
            shipped_at=timezone.make_aware(timezone.datetime(2026, 8, 12, 8)),
        )
        Shipment.objects.filter(pk=old_shipment.pk).update(
            shipped_at=timezone.make_aware(timezone.datetime(2025, 7, 12, 8)),
        )

        historical_finance = create_finance_task("invoice", {
            "customer": historical_order.customer,
            **self.crm_customer_payload(historical_order.customer, historical_order.crm_customer_id),
            "invoiceType": "电子发票",
            "invoiceAttribute": "材料费",
            "items": [{
                "orderNo": historical_order.order_no,
                "productNo": historical_order.products.get().product_no,
                "amount": 200,
            }],
        }, **self.actor)
        current_finance = create_finance_task("invoice", {
            "customer": current_order.customer,
            **self.crm_customer_payload(current_order.customer, current_order.crm_customer_id),
            "invoiceType": "电子发票",
            "invoiceAttribute": "材料费",
            "items": [{
                "orderNo": current_order.order_no,
                "productNo": current_order.products.get().product_no,
                "amount": 300,
            }],
        }, **self.actor)
        FinanceTask.objects.filter(pk=historical_finance.pk).update(
            requested_at=timezone.make_aware(timezone.datetime(2026, 8, 12, 9)),
        )
        FinanceTask.objects.filter(pk=current_finance.pk).update(
            requested_at=timezone.make_aware(timezone.datetime(2025, 7, 12, 9)),
        )

        current_expense = create_expense({
            "category": "运输费用",
            "subject": "搬运费",
            "customer": historical_order.customer,
            **self.crm_customer_payload(historical_order.customer, historical_order.crm_customer_id),
            "sales": historical_order.sales,
            "amount": 80,
            "incurredAt": "2026-08-12T10:00:00+00:00",
            "note": "旧订单本期费用",
        }, **self.actor)
        allocate_expense(current_expense.expense_no, [{
            "orderNo": historical_order.order_no,
            "amount": 80,
        }], **self.actor)
        old_expense = create_expense({
            "category": "运输费用",
            "subject": "搬运费",
            "customer": current_order.customer,
            **self.crm_customer_payload(current_order.customer, current_order.crm_customer_id),
            "sales": current_order.sales,
            "amount": 60,
            "incurredAt": "2025-07-12T10:00:00+00:00",
            "note": "本期订单旧费用",
        }, **self.actor)
        allocate_expense(old_expense.expense_no, [{
            "orderNo": current_order.order_no,
            "amount": 60,
        }], **self.actor)

        current_urge = UrgeTask.objects.create(
            ticket_no="URGE-RELATION-DATE-CURRENT",
            order=historical_order,
            step_id="purchase",
            sender="闭环测试员",
            recipient="往来接收人",
            content="旧订单本期催办",
        )
        old_urge = UrgeTask.objects.create(
            ticket_no="URGE-RELATION-DATE-OLD",
            order=current_order,
            step_id="purchase",
            sender="闭环测试员",
            recipient="往来接收人",
            content="本期订单旧催办",
        )
        UrgeTask.objects.filter(pk=current_urge.pk).update(
            created_at=timezone.make_aware(timezone.datetime(2026, 8, 12, 11)),
        )
        UrgeTask.objects.filter(pk=old_urge.pk).update(
            created_at=timezone.make_aware(timezone.datetime(2025, 7, 12, 11)),
        )

        url = (
            f"/api/production-order-new/customer-relations?customer={current_order.customer}"
            "&dateFrom=2026-08-01&dateTo=2026-08-31"
        )
        response = self.client.get(url, **headers)
        self.assertEqual(response.status_code, 200, response.content.decode("utf-8"))
        payload = response.json()
        self.assertEqual([item["orderNo"] for item in payload["orders"]], [current_order.order_no])
        self.assertEqual(
            [item["shipmentNo"] for item in payload["subjects"]["shipments"]],
            [current_shipment.shipment_no],
        )
        self.assertEqual(
            [item["taskNo"] for item in payload["subjects"]["invoices"]],
            [historical_finance.task_no],
        )
        self.assertEqual(
            [item["expenseNo"] for item in payload["subjects"]["expenses"]],
            [current_expense.expense_no],
        )
        expense_subject = payload["subjects"]["expenses"][0]
        self.assertEqual(expense_subject["category"], "运输费用")
        self.assertEqual(expense_subject["subject"], "搬运费")
        self.assertEqual(expense_subject["sales"], historical_order.sales)
        self.assertEqual(expense_subject["note"], "旧订单本期费用")
        self.assertEqual(
            [item["ticketNo"] for item in payload["subjects"]["urges"]],
            [current_urge.ticket_no],
        )

        reversed_response = self.client.get(
            url.replace("dateFrom=2026-08-01&dateTo=2026-08-31", "dateFrom=2026-08-31&dateTo=2026-08-01"),
            **headers,
        )
        self.assertEqual(reversed_response.status_code, 200)
        self.assertEqual(reversed_response.json()["subjects"], payload["subjects"])

    @patch("platform_auth.middleware.introspect_auth_token")
    @patch("production_order_new_api.api.crm_guards.verify_crm_customer_payload")
    def test_non_order_finance_http_create_list_statistics_and_relation_round_trip(self, verify_customer, introspect):
        introspect.return_value = {
            "userId": "finance-manager", "name": "财务管理员", "actorUserId": "finance-manager",
            "actorName": "财务管理员", "canUseSystemAdmin": True,
            "claims": {"sub": "finance-manager"},
        }
        headers = {"HTTP_AUTHORIZATION": "Bearer finance-manager-token"}
        crm_snapshot = {
            "source": "crm",
            "id": "CRM-HTTP-FINANCE",
            "customerId": "CRM-HTTP-FINANCE",
            "name": "接口非订单客户",
        }

        def verify(payload, *_args, **_kwargs):
            if not str(payload.get("crmCustomerId") or "").strip():
                raise CrmProjectClientError("请选择CRM客户", 400, "CRM_CUSTOMER_REQUIRED")
            return {
                **payload,
                "crmCustomerId": "CRM-HTTP-FINANCE",
                "crmCustomerSnapshot": crm_snapshot,
                "customer": "接口非订单客户",
                "customerName": "接口非订单客户",
            }

        verify_customer.side_effect = verify
        missing = self.client.post(
            "/api/production-order-new/finance/invoice/tasks",
            data={
                "nonOrder": True,
                "customer": "缺少CRM的开票客户",
                "businessDate": "2026-08-12",
                "invoiceType": "电子发票",
                "invoiceAttribute": "服务费",
                "items": [{"name": "接口技术服务", "quantity": 1, "unit": "次", "amount": 10}],
            },
            content_type="application/json",
            **headers,
        )
        self.assertEqual(missing.status_code, 400)
        self.assertEqual(missing.json()["code"], "CRM_CUSTOMER_REQUIRED")
        create_response = self.client.post(
            "/api/production-order-new/finance/invoice/tasks",
            data={
                "nonOrder": True,
                "customer": "接口非订单客户",
                "crmCustomerId": "CRM-HTTP-FINANCE",
                "crmCustomerSnapshot": crm_snapshot,
                "businessDate": "2026-08-12",
                "invoiceDate": "2026-08-13",
                "title": "接口发票抬头",
                "invoiceType": "电子发票",
                "invoiceAttribute": "服务费",
                "invoiceNo": "HTTP-NO-INV-001",
                "invoiceFiles": ["http-invoice.pdf"],
                "signFiles": ["http-sign.pdf"],
                "signRecord": "接口客户确认签收",
                "items": [{
                    "name": "接口技术服务", "quantity": 2, "unit": "次",
                    "unitPrice": 250, "amount": 500, "taxRate": 6,
                }],
            },
            content_type="application/json",
            **headers,
        )
        self.assertEqual(create_response.status_code, 201, create_response.content.decode("utf-8"))
        created = create_response.json()["item"]
        self.assertTrue(created["detail"]["nonOrder"])
        self.assertEqual(created["status"], "completed")
        self.assertEqual(created["items"][0]["completedAmount"], 500.0)

        listing = self.client.get(
            "/api/production-order-new/finance/invoice/tasks?nonOrder=true&statsScope=non_order&statsCustomer=接口非订单客户",
            **headers,
        )
        self.assertEqual(listing.status_code, 200, listing.content.decode("utf-8"))
        self.assertEqual(listing.json()["total"], 1)
        self.assertEqual(listing.json()["statistics"]["requestedAmount"], 500.0)
        self.assertEqual(listing.json()["statistics"]["completedAmount"], 500.0)
        self.assertEqual(listing.json()["statistics"]["pendingAmount"], 0.0)

        for term in ["接口技术服务", "HTTP-NO-INV-001", "接口发票抬头"]:
            searched = self.client.get(
                f"/api/production-order-new/finance/invoice/tasks?nonOrder=true&q={term}"
                "&statsScope=non_order&statsCustomer=接口非订单客户",
                **headers,
            )
            self.assertEqual(searched.status_code, 200, searched.content.decode("utf-8"))
            self.assertEqual([item["taskNo"] for item in searched.json()["items"]], [created["taskNo"]])
        missing = self.client.get(
            "/api/production-order-new/finance/invoice/tasks?nonOrder=true&q=不存在的非订单内容"
            "&statsScope=non_order&statsCustomer=接口非订单客户",
            **headers,
        )
        self.assertEqual(missing.status_code, 200)
        self.assertEqual(missing.json()["items"], [])
        self.assertEqual(missing.json()["total"], 0)
        self.assertEqual(missing.json()["statistics"]["requestedAmount"], 500.0)

        relation = self.client.get(
            "/api/production-order-new/customer-relations?customer=接口非订单客户&dateFrom=2026-08-01&dateTo=2026-08-31",
            **headers,
        )
        self.assertEqual(relation.status_code, 200, relation.content.decode("utf-8"))
        invoice = relation.json()["subjects"]["invoices"][0]
        self.assertEqual(invoice["taskNo"], created["taskNo"])
        self.assertEqual(invoice["number"], "HTTP-NO-INV-001")
        self.assertEqual(invoice["counterparty"], "接口发票抬头")

    @patch("platform_auth.middleware.introspect_auth_token")
    def test_urge_views_filters_and_completion_follow_verified_identity(self, introspect):
        identities = {
            "sender-token": {
                "userId": "urge-sender", "name": "催办发起人", "actorUserId": "urge-sender",
                "actorName": "催办发起人", "canUseSystemAdmin": False,
                "claims": {"sub": "urge-sender", "businessRoles": ["handler"]},
            },
            "recipient-token": {
                "userId": "urge-recipient", "name": "催办接收人", "actorUserId": "urge-recipient",
                "actorName": "催办接收人", "canUseSystemAdmin": False,
                "claims": {"sub": "urge-recipient", "businessRoles": ["handler"]},
            },
        }
        introspect.side_effect = lambda token, **_kwargs: identities[token]
        order = self.create_order("URGE-FILTER")
        common = {"order": order, "step_id": "purchase", "due_date": order.ship_date, "status": "open"}
        own_sent = UrgeTask.objects.create(
            ticket_no="URGE-SENT-001", sender_id="urge-sender", sender="催办发起人",
            recipient_id="urge-recipient", recipient="催办接收人", content="请跟进闭环采购", **common,
        )
        UrgeTask.objects.create(
            ticket_no="URGE-OUTSIDE-001", sender_id="outside-a", sender="外部发起人",
            recipient_id="outside-b", recipient="外部接收人", content="无关任务", **common,
        )

        sender = self.client.get(
            "/api/production-order-new/urge-tasks?view=mine&stepId=purchase&person=接收人&q=闭环采购",
            HTTP_AUTHORIZATION="Bearer sender-token",
        )
        self.assertEqual(sender.status_code, 200, sender.content.decode("utf-8"))
        self.assertEqual([item["ticketNo"] for item in sender.json()["items"]], [own_sent.ticket_no])
        self.assertFalse(sender.json()["items"][0]["canComplete"])
        forbidden = self.client.post(
            f"/api/production-order-new/urge-tasks/{own_sent.ticket_no}/complete",
            data={"note": "发起人试图代办"}, content_type="application/json",
            HTTP_AUTHORIZATION="Bearer sender-token",
        )
        self.assertEqual(forbidden.status_code, 403)
        self.assertEqual(forbidden.json()["code"], "URGE_COMPLETE_FORBIDDEN")

        received = self.client.get(
            "/api/production-order-new/urge-tasks?view=received&status=open",
            HTTP_AUTHORIZATION="Bearer recipient-token",
        )
        self.assertEqual(received.status_code, 200, received.content.decode("utf-8"))
        self.assertEqual([item["ticketNo"] for item in received.json()["items"]], [own_sent.ticket_no])
        self.assertTrue(received.json()["items"][0]["canComplete"])
        completed = self.client.post(
            f"/api/production-order-new/urge-tasks/{own_sent.ticket_no}/complete",
            data={"note": "采购节点已跟进完成"}, content_type="application/json",
            HTTP_AUTHORIZATION="Bearer recipient-token",
        )
        self.assertEqual(completed.status_code, 200, completed.content.decode("utf-8"))
        self.assertEqual(completed.json()["item"]["status"], "done")
        self.assertTrue(WorkflowRecord.objects.filter(
            order=order, action="complete_urge", note="采购节点已跟进完成",
        ).exists())

    @patch("platform_auth.middleware.introspect_auth_token")
    def test_process_records_visibility_validation_and_customer_contract_drilldown(self, introspect):
        identities = {
            "closure-api-token": {
                "userId": "closure-api-user", "name": "闭环接口员", "actorUserId": "closure-api-user",
                "actorName": "闭环接口员", "canUseSystemAdmin": True,
                "claims": {"sub": "closure-api-user"},
            },
            "closure-sales-token": {
                "userId": "closure-sales-user", "name": "闭环销售", "actorUserId": "closure-sales-user",
                "actorName": "闭环销售", "canUseSystemAdmin": False,
                "claims": {"sub": "closure-sales-user", "businessRoles": ["sales"]},
            },
        }
        introspect.side_effect = lambda token, **_kwargs: identities[token]
        headers = {"HTTP_AUTHORIZATION": "Bearer closure-api-token"}
        order = self.create_order("RECORD", order_type="external")
        product = order.products.get()
        save_contract(order.order_no, {
            "contractNo": "HT-20260812-97",
            "proposedSignDate": "2026-08-12",
            "signingUnit": "迈杰教育",
            "customerName": order.customer,
            "deliveryDate": "2026-12-20",
            "paymentTerms": "按合同节点付款",
            "lines": [{"productNo": product.product_no, "productName": product.name, "quantity": 2, "unit": "套", "unitPrice": 1000}],
        }, **self.actor)
        path = f"/api/production-order-new/orders/{order.order_no}/records"
        invalid = self.client.post(path, data={"note": ""}, content_type="application/json", **headers)
        self.assertEqual(invalid.status_code, 400)
        internal = self.client.post(path, data={"note": "内部排产说明", "visibility": "internal", "stepId": "purchase"}, content_type="application/json", **headers)
        business = self.client.post(path, data={"note": "客户沟通结果", "visibility": "customer", "stepId": "contract"}, content_type="application/json", **headers)
        self.assertEqual(internal.status_code, 201)
        self.assertEqual(business.status_code, 201)

        manager = self.client.get(f"/api/production-order-new/orders/{order.order_no}?role=manager", **headers).json()["item"]
        sales = self.client.get(
            f"/api/production-order-new/orders/{order.order_no}?role=sales&actor=伪造人员",
            HTTP_AUTHORIZATION="Bearer closure-sales-token",
        ).json()["item"]
        self.assertIn("内部排产说明", [item["note"] for item in manager["records"]])
        self.assertNotIn("内部排产说明", [item["note"] for item in sales["records"]])
        self.assertIn("客户沟通结果", [item["note"] for item in sales["records"]])

        relation = self.client.get(
            f"/api/production-order-new/customer-relations?customer={order.customer}&dateFrom=2026-01-01&dateTo=2026-12-31",
            **headers,
        )
        self.assertEqual(relation.status_code, 200)
        contracts = relation.json()["subjects"]["contracts"]
        self.assertIn("HT-20260812-97", [item["contractNo"] for item in contracts])

    @patch("platform_auth.middleware.introspect_auth_token")
    def test_order_visibility_rejects_forged_role_and_actor_query(self, introspect):
        order = self.create_order("AUTH-SCOPE")
        introspect.return_value = {
            "userId": "scoped-handler", "name": "其他经办", "actorUserId": "scoped-handler",
            "actorName": "其他经办", "canUseSystemAdmin": False,
            "claims": {"sub": "scoped-handler", "businessRoles": ["handler"]},
        }
        headers = {"HTTP_AUTHORIZATION": "Bearer scoped-handler-token"}
        forged_role = self.client.get(
            "/api/production-order-new/orders?role=manager",
            **headers,
        )
        self.assertEqual(forged_role.status_code, 403)
        self.assertEqual(forged_role.json()["code"], "BUSINESS_ROLE_FORBIDDEN")
        forged_actor = self.client.get(
            f"/api/production-order-new/orders?role=handler&actor={order.owner}&q={order.order_no}",
            **headers,
        )
        self.assertEqual(forged_actor.status_code, 200)
        self.assertEqual(forged_actor.json()["total"], 0)

    @patch("platform_auth.middleware.introspect_auth_token")
    def test_multi_role_scope_is_a_union_and_keeps_legacy_name_records_visible(self, introspect):
        sales_order = self.create_order("MULTI-SALES")
        handler_order = self.create_order("MULTI-HANDLER")
        hidden_order = self.create_order("MULTI-HIDDEN")
        sales_order.sales_id = "multi-user"
        sales_order.sales = "多角色员工"
        sales_order.save(update_fields=["sales_id", "sales", "updated_at"])
        handler_order.owner_id = ""
        handler_order.owner = "多角色员工"
        handler_order.save(update_fields=["owner_id", "owner", "updated_at"])
        introspect.return_value = {
            "userId": "multi-user", "name": "多角色员工", "actorUserId": "multi-user",
            "actorName": "多角色员工", "canUseSystemAdmin": False,
            "claims": {"sub": "multi-user", "businessRoles": ["sales", "handler"]},
        }
        response = self.client.get(
            "/api/production-order-new/orders?pageSize=100",
            HTTP_AUTHORIZATION="Bearer multi-role-token",
        )
        self.assertEqual(response.status_code, 200)
        visible = {item["orderNo"] for item in response.json()["items"]}
        self.assertIn(sales_order.order_no, visible)
        self.assertIn(handler_order.order_no, visible)
        self.assertNotIn(hidden_order.order_no, visible)

    @patch("platform_auth.middleware.introspect_auth_token")
    def test_cross_module_writes_reject_orders_outside_verified_identity_scope(self, introspect):
        order = self.create_order("CROSS-MODULE-SCOPE", order_type="external")
        product = order.products.get()
        contract = save_contract(
            order.order_no,
            self.complete_contract_payload(order, contractNo="HT-20260812-98"),
            **self.actor,
        )
        contract.status = "signed"
        contract.save(update_fields=["status", "updated_at"])
        workshop = create_workshop_task({
            "taskNo": "WS-CROSS-MODULE-SCOPE",
            "orderNo": order.order_no,
            "productNo": product.product_no,
            "workshop": "sheet",
            "processName": "越权测试任务",
            "quantity": product.quantity,
            "unit": product.unit,
        }, **self.actor)
        introspect.return_value = {
            "userId": "other-handler", "name": "其他经办", "actorUserId": "other-handler",
            "actorName": "其他经办", "canUseSystemAdmin": False,
            "claims": {"sub": "other-handler", "businessRoles": ["handler"]},
        }
        headers = {"HTTP_AUTHORIZATION": "Bearer other-handler-token"}
        counts = {
            "shipments": Shipment.objects.count(),
            "finance": FinanceTask.objects.count(),
            "urges": UrgeTask.objects.count(),
        }

        requests = [
            (f"/api/production-order-new/orders/{order.order_no}/contract/void", {"reason": "越权作废"}),
            ("/api/production-order-new/shipments", {
                "kind": "order", "orderNo": order.order_no, "shippingAddress": "越权地址",
                "items": [{"productNo": product.product_no, "quantity": 1}],
            }),
            ("/api/production-order-new/finance/invoice/tasks", {
                "customer": order.customer, "invoiceType": "电子发票", "invoiceAttribute": "材料费",
                "items": [{"orderNo": order.order_no, "productNo": product.product_no, "amount": 1}],
            }),
            ("/api/production-order-new/urge-tasks", {
                "orderNo": order.order_no, "recipientId": "other-handler", "content": "越权催办",
            }),
            (f"/api/production-order-new/workshop-tasks/{workshop.task_no}/start", {}),
        ]
        for path, payload in requests:
            with self.subTest(path=path):
                response = self.client.post(
                    path,
                    data=payload,
                    content_type="application/json",
                    **headers,
                )
                self.assertIn(response.status_code, {403, 404}, response.content.decode("utf-8"))

        contract.refresh_from_db()
        workshop.refresh_from_db()
        self.assertEqual(contract.status, "signed")
        self.assertEqual(workshop.status, "queued")
        self.assertEqual(Shipment.objects.count(), counts["shipments"])
        self.assertEqual(FinanceTask.objects.count(), counts["finance"])
        self.assertEqual(UrgeTask.objects.count(), counts["urges"])

    @patch("platform_auth.middleware.introspect_auth_token")
    def test_finance_bonus_and_relation_endpoints_enforce_verified_order_scope(self, introspect):
        hidden_order = self.create_order("FINANCE-SCOPE")
        hidden_product = hidden_order.products.get()
        receipt = create_receipt({
            "customer": hidden_order.customer,
            "amount": 300,
            "receivedAt": "2026-08-12T09:00:00+00:00",
            "bankReference": "SCOPE-RECEIPT",
        }, **self.actor)
        expense = create_expense({
            "category": "安装费用",
            "subject": "安装费",
            "customer": hidden_order.customer,
            "sales": hidden_order.sales,
            "amount": 300,
            "incurredAt": "2026-08-12T09:00:00+00:00",
        }, **self.actor)
        bonus_order = self.create_order("BONUS-SCOPE")
        bonus_order.stage = "done"
        bonus_order.completed_at = timezone.now()
        bonus_order.save(update_fields=["stage", "completed_at", "updated_at"])

        identities = {
            "scoped-finance-token": {
                "userId": "scoped-finance", "name": "范围外财务", "actorUserId": "scoped-finance",
                "actorName": "范围外财务", "canUseSystemAdmin": False,
                "claims": {"sub": "scoped-finance", "businessRoles": ["finance", "handler"]},
            },
            "scoped-sales-token": {
                "userId": "scoped-sales", "name": "范围外销售", "actorUserId": "scoped-sales",
                "actorName": "范围外销售", "canUseSystemAdmin": False,
                "claims": {"sub": "scoped-sales", "businessRoles": ["sales"]},
            },
        }
        introspect.side_effect = lambda token, **_kwargs: identities[token]
        finance_headers = {"HTTP_AUTHORIZATION": "Bearer scoped-finance-token"}

        write_requests = [
            (f"/api/production-order-new/payment-receipts/{receipt.receipt_no}/allocate", {
                "allocations": [{
                    "orderNo": hidden_order.order_no,
                    "productNo": hidden_product.product_no,
                    "amount": 100,
                }],
            }),
            (f"/api/production-order-new/expenses/{expense.expense_no}/allocate", {
                "allocations": [{
                    "orderNo": hidden_order.order_no,
                    "productNo": hidden_product.product_no,
                    "amount": 100,
                }],
            }),
            (f"/api/production-order-new/orders/{hidden_order.order_no}/expenses", {
                "category": "安装费用",
                "subject": "安装费",
                "amount": 100,
                "incurredAt": "2026-08-12T10:00:00+00:00",
            }),
        ]
        for path, payload in write_requests:
            with self.subTest(path=path):
                response = self.client.post(
                    path,
                    data=payload,
                    content_type="application/json",
                    **finance_headers,
                )
                self.assertIn(response.status_code, {403, 404}, response.content.decode("utf-8"))
                self.assertIn(response.json()["code"], {"ORDER_SCOPE_FORBIDDEN", "NOT_FOUND"})

        relation = self.client.get(
            f"/api/production-order-new/customer-relations?customer={hidden_order.customer}",
            HTTP_AUTHORIZATION="Bearer scoped-sales-token",
        )
        self.assertEqual(relation.status_code, 200, relation.content.decode("utf-8"))
        self.assertEqual(relation.json()["summary"]["orderCount"], 0)
        self.assertEqual(relation.json()["orders"], [])
        self.assertTrue(all(not rows for rows in relation.json()["subjects"].values()))

        bonus = self.client.post(
            "/api/production-order-new/bonuses",
            data={
                "sales": bonus_order.sales,
                "periodStart": "2026-01-01",
                "periodEnd": "2026-12-31",
                "reviewer": "范围审核人",
                "orderNos": [bonus_order.order_no],
            },
            content_type="application/json",
            HTTP_AUTHORIZATION="Bearer scoped-sales-token",
        )
        self.assertEqual(bonus.status_code, 403, bonus.content.decode("utf-8"))
        self.assertEqual(bonus.json()["code"], "ORDER_SCOPE_FORBIDDEN")

        receipt.refresh_from_db()
        expense.refresh_from_db()
        self.assertEqual(receipt.allocated_amount, Decimal("0"))
        self.assertEqual(expense.allocated_amount, Decimal("0"))
        self.assertFalse(BonusSettlement.objects.filter(items__order=bonus_order).exists())

    @patch("production_order_new_api.services.tasks.get_auth_organization_snapshot")
    def test_manual_urge_requires_active_directory_employee(self, directory):
        order = self.create_order("URGE-DIRECTORY")
        directory.return_value = ([], [{
            "userId": "active-owner", "rawName": "在职经办", "status": "active", "accountStatus": "enabled",
        }], 1)
        with self.assertRaises(DomainError) as caught:
            create_urge({
                "orderNo": order.order_no, "recipientId": "departed-owner", "content": "请处理节点",
            }, **self.actor)
        self.assertEqual(caught.exception.code, "INVALID_URGE_RECIPIENT")
        task = create_urge({
            "orderNo": order.order_no, "recipientId": "active-owner", "recipient": "伪造姓名", "content": "请处理节点",
        }, **self.actor)
        self.assertEqual(task.recipient_id, "active-owner")
        self.assertEqual(task.recipient, "在职经办")

    @patch("production_order_new_api.org_client.get_auth_organization_snapshot")
    def test_automatic_reminder_is_idempotent_and_escalates_overdue(self, directory):
        employees = [{
            "userId": "stage-owner", "rawName": "节点负责人", "status": "active", "accountStatus": "enabled",
        }]
        directory.return_value = ([], employees, 1)
        order = self.create_order("AUTO-URGE")
        product = order.products.get()
        today = timezone.localdate()
        update_stage_plan(order.order_no, {
            "productNo": product.product_no,
            "stepId": product.current_step,
            "ownerId": "stage-owner",
            "plannedDate": (today + timedelta(days=3)).isoformat(),
            "detail": {"reminderDays": [7, 3, 1]},
        }, **self.actor)
        first = sync_automatic_urges(today=today)
        second = sync_automatic_urges(today=today)
        self.assertEqual(first["created"], 1)
        self.assertEqual(second["created"], 0)
        task = UrgeTask.objects.get(order=order, source="automatic")
        self.assertEqual(task.level, "reminder")
        self.assertEqual(task.recipient_id, "stage-owner")
        escalated = sync_automatic_urges(today=today + timedelta(days=4))
        task.refresh_from_db()
        self.assertEqual(escalated["escalated"], 1)
        self.assertEqual(task.level, "overdue")
        self.assertIn("重点催办", task.content)
        self.assertEqual(WorkflowRecord.objects.filter(order=order, action="automatic_urge").count(), 1)

    @patch("production_order_new_api.services.business_roles.get_auth_organization_snapshot")
    def test_business_role_assignment_uses_directory_and_writes_audit(self, directory):
        directory.return_value = ([], [{
            "userId": "role-user", "rawName": "角色员工", "status": "active", "accountStatus": "enabled",
        }], 1)
        result = replace_business_roles([
            {"employeeId": "role-user", "employeeName": "伪造名字", "role": "sales"},
            {"employeeId": "role-user", "employeeName": "伪造名字", "role": "handler"},
        ], **self.actor)
        self.assertEqual(len(result), 2)
        self.assertEqual(set(AppBusinessRoleAssignment.objects.values_list("role", flat=True)), {"sales", "handler"})
        self.assertTrue(all(item.employee_name == "角色员工" for item in AppBusinessRoleAssignment.objects.all()))
        audit = AppBusinessRoleAudit.objects.get()
        self.assertEqual(audit.actor_id, self.actor["actor_id"])
        self.assertEqual(len(audit.after_state), 2)
