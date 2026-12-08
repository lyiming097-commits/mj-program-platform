from .base import ProcurementTests


from .test_workshops import WorkshopFixtures


class TaskFlowAssemblyExecutionTests(WorkshopFixtures, ProcurementTests):
    def setUp(self):
        super().setUp()
        WorkshopFixtures.setup_workshops(self)

    def test_assembly_flow_registers_real_delivery_and_wage_without_fabricating_warehouse_facts(self):
        from uuid import uuid4
        from ..tasks.models import ProcurementTask
        from ..workshops.models import Workshop
        from ..workshops.models import ProductionReport, WorkshopTask

        task_product, product = WorkshopFixtures.issue(self, ["wood"])
        WorkshopFixtures.plan(self, task_product)
        WorkshopFixtures.finish(self, task_product)
        WorkshopFixtures.task_command(self, task_product, "handoffs", decision="accept", recipientUserId="production")
        current_task = ProcurementTask.objects.get(pk=product.task_id)
        assembly_group = Workshop.objects.get(ledger=self.ledger, code="assembly").resources.first()
        sheet = self.api("post", "assembly/sheets", {
            "operationId": str(uuid4()), "expectedVersion": current_task.row_version,
            "taskId": str(product.task_id), "documentDate": self.due, "taskType": "standard",
            "purposes": ["订单生产"], "contractName": product.task.title,
            "orderNumber": product.task.number,
            "groupId": str(assembly_group.pk),
            "leaderUserId": "production", "compilerUserId": "manager",
            "lines": [{"taskProductId": str(product.pk), "splitKey": "", "quantity": "10", "dueDate": self.due}],
        })["item"]
        self.api("post", f"assembly/sheets/{sheet['id']}/dispatch", {
            "operationId": str(uuid4()), "expectedVersion": sheet["version"], "routeSignature": sheet["routeSignature"],
        })
        assembly_task = WorkshopTask.objects.get(assembly_line__sheet_id=sheet["id"])
        WorkshopFixtures.plan(self, assembly_task)
        task = self.task(product.task_id)
        saved = self.api("post", f"tasks/{task['id']}/flow/assembly", {
            "operationId": str(uuid4()), "expectedVersion": task["version"],
            "productId": str(product.pk), "splitKey": "", "workshopTaskId": str(assembly_task.pk),
            "workshopVersion": str(assembly_task.row_version), "quantity": "4",
            "startDate": self.due, "requiredDate": self.due, "workerUserId": "production",
            "approval": "测试批准延长装配计划", "note": "首批交付",
        })["item"]
        report_row = ProductionReport.objects.get(pk=saved["reportId"])
        self.assertEqual(str(report_row.quantity), "4.000000")
        self.assertEqual(str(report_row.wage_amount), "0.00")
        flow = self.api("get", f"tasks/{task['id']}/execution-detail")["item"]["taskFlow"]
        execution = flow["assemblyExecutions"][0]
        self.assertEqual(execution["completedQuantity"], "4.000000")
        self.assertEqual(execution["deliveries"][0]["note"], "首批交付")
        self.assertFalse(execution["deliveries"][0]["wageRegistered"])
        self.assertEqual(flow["products"][0]["assemblyPercent"], 40)
        self.assertFalse(flow["products"][0].get("warehouseFacts"))

        current = self.task(task["id"])
        report_row.refresh_from_db()
        wage = self.api("post", f"tasks/{task['id']}/flow/assembly-wage", {
            "operationId": str(uuid4()), "expectedVersion": current["version"],
            "reportId": str(report_row.pk), "reportVersion": report_row.row_version,
            "wageMode": "time", "hours": "2.5", "rate": "20",
        }, user="production")["item"]
        self.assertEqual(wage["wageAmount"], "50.00")
        revised = self.api("post", f"tasks/{task['id']}/flow/assembly-wage", {
            "operationId": str(uuid4()), "expectedVersion": self.task(task["id"])["version"],
            "reportId": str(report_row.pk), "reportVersion": wage["version"],
            "wageMode": "piece", "hours": "0", "rate": "2",
            "workerUserId": "production", "note": "24小时内更正计件工资",
        }, user="production")["item"]
        self.assertEqual(revised["wageAmount"], "8.00")
        from datetime import timedelta
        from django.utils import timezone
        from ..tasks.models import TaskNodeRecord
        node = TaskNodeRecord.objects.get(task_id=task["id"], kind="assembly-delivery")
        node.result_object = {**node.result_object, "wageAt": (timezone.now()-timedelta(hours=25)).isoformat()}
        node.save(update_fields=["result_object"])
        locked = self.api("post", f"tasks/{task['id']}/flow/assembly-wage", {
            "operationId": str(uuid4()), "expectedVersion": self.task(task["id"])["version"],
            "reportId": str(report_row.pk), "reportVersion": revised["version"],
            "wageMode": "piece", "hours": "0", "rate": "3",
        }, user="production", status=409)
        self.assertEqual(locked["code"], "WAGE_LOCKED")
        delivery = self.api("get", f"tasks/{task['id']}/execution-detail")["item"]["taskFlow"]["assemblyExecutions"][0]["deliveries"][0]
        self.assertTrue(delivery["wageLocked"])
        self.assertFalse(delivery["canRegisterWage"])
        self.assertEqual(delivery["wageNote"], "24小时内更正计件工资")
        self.api("post", f"tasks/{task['id']}/flow/assembly-wage-change-request", {
            "operationId": str(uuid4()), "expectedVersion": self.task(task["id"])["version"],
            "reportId": str(report_row.pk), "reportVersion": revised["version"],
            "reason": "核实工资标准",
        }, user="production")
        delivery = self.api("get", f"tasks/{task['id']}/execution-detail")["item"]["taskFlow"]["assemblyExecutions"][0]["deliveries"][0]
        self.assertEqual(delivery["wageChangeRequests"][0]["reason"], "核实工资标准")
        inspection = {
            "operationId": str(uuid4()), "expectedVersion": self.task(task["id"])["version"],
            "reportId": str(report_row.pk), "reportVersion": revised["version"],
            "decision": "fail", "note": "装配螺丝松动，重新装配",
        }
        self.api("post", f"tasks/{task['id']}/flow/assembly-inspection", inspection, user="outsider", status=404)
        self.api("post", f"tasks/{task['id']}/flow/assembly-inspection", inspection, user="production")
        flow = self.api("get", f"tasks/{task['id']}/execution-detail")["item"]["taskFlow"]
        self.assertEqual(flow["products"][0]["assemblyPercent"], 0)
        self.assertEqual(flow["assemblyExecutions"][0]["deliveries"][0]["inspection"]["decision"], "fail")
        history = [row for row in flow["activity"] if row["action"] == "task_flow_assembly-inspection"]
        self.assertEqual([(row["nodeId"], row["result"]) for row in history], [("quality", "检验不合格")])
        assembly_task.refresh_from_db()
        completed = self.api("post", f"tasks/{task['id']}/flow/assembly", {
            "operationId": str(uuid4()), "expectedVersion": self.task(task["id"])["version"],
            "productId": str(product.pk), "splitKey": "", "workshopTaskId": str(assembly_task.pk),
            "workshopVersion": assembly_task.row_version, "quantity": "4",
            "startDate": self.due, "requiredDate": self.due, "workerUserId": "production",
            "approval": "测试批准延长装配计划", "note": "返工完成",
        })["item"]
        new_report = ProductionReport.objects.get(pk=completed["reportId"])
        self.api("post", f"tasks/{task['id']}/flow/assembly-inspection", {
            "operationId": str(uuid4()), "expectedVersion": self.task(task["id"])["version"],
            "reportId": str(new_report.pk), "reportVersion": new_report.row_version,
            "decision": "pass", "note": "复检合格",
        }, user="production")
        flow = self.api("get", f"tasks/{task['id']}/execution-detail")["item"]["taskFlow"]
        self.assertEqual(next(row for row in flow["nodes"] if row["id"] == "quality")["percent"], 40)
        self.assertEqual(next(row for row in flow["nodes"] if row["id"] == "warehouse")["percent"], 0)
        self.assertEqual(flow["products"][0]["assemblyPercent"], 40)
        new_report.refresh_from_db()
        time_wage = self.api("post", f"tasks/{task['id']}/flow/assembly-wage", {
            "operationId": str(uuid4()), "expectedVersion": self.task(task["id"])["version"],
            "reportId": str(new_report.pk), "reportVersion": new_report.row_version,
            "wageMode": "time", "hours": "2", "workerUserId": "production",
        }, user="production")["item"]
        self.assertEqual(time_wage["wageAmount"], "0.00", "原型计时只记工时")
        piece_wage = self.api("post", f"tasks/{task['id']}/flow/assembly-wage", {
            "operationId": str(uuid4()), "expectedVersion": self.task(task["id"])["version"],
            "reportId": str(new_report.pk), "reportVersion": time_wage["version"],
            "wageMode": "piece", "workerUserId": "production",
        }, user="production")["item"]
        self.assertEqual(piece_wage["wageAmount"], "12.00", "计件工价使用原型默认3元")
        self.api("post", f"tasks/{task['id']}/node-records", {
            "expectedVersion": self.task(task["id"])["version"], "nodeId": "assembly",
            "kind": "assembly-delivery", "resultObject": {"reportId": str(uuid4()), "wageRegistered": True},
        }, status=400)


class TaskFlowAlignmentTests(ProcurementTests):
    def test_execution_detail_exposes_final_task_flow_axis(self):
        task = self.received_task()
        item = self.api("get", f"tasks/{task['id']}/execution-detail")["item"]
        self.assertEqual([row["label"] for row in item["taskFlow"]["nodes"]], [
            "接单审批", "任务接收", "备料", "装配", "检验", "入库", "出库", "辅费登记", "发票", "付款", "归档"
        ])

    def test_technical_flag_is_persisted_without_changing_progress_fact(self):
        task = self.received_task()
        product = task["products"][0]
        self.api("post", f"tasks/{task['id']}/flow/technical", {
            "expectedVersion": task["version"], "operationId": "00000000-0000-0000-0000-000000000001",
            "productId": product["id"], "splitKey": "", "field": "drawing", "value": True,
        }, user="buyer")
        item = self.api("get", f"tasks/{task['id']}/execution-detail", user="buyer")["item"]
        self.assertTrue(item["taskFlow"]["products"][0]["drawing"])
        self.assertEqual(item["taskFlow"]["nodes"][2]["label"], "备料")

    def test_archive_completion_uses_server_checks(self):
        task = self.received_task()
        response = self.api("post", f"tasks/{task['id']}/archive", {
            "expectedVersion": task["version"], "status": "completed", "checklist": [], "conclusion": "归档"
        }, user="buyer", status=409)
        self.assertEqual(response["code"], "ARCHIVE_CHECKS_INCOMPLETE")

    def test_empty_financial_records_wait_for_explicit_no_external_confirmation(self):
        task = self.received_task()

        def checks():
            detail = self.api("get", f"tasks/{task['id']}/execution-detail")["item"]
            return next(row for row in detail["nodes"] if row["id"] == "archive")["archiveChecks"]

        pending = checks()
        self.assertEqual(pending[2]["label"], "仓库入库与质量")
        self.assertTrue(pending[2]["done"])
        self.assertFalse(any(row["done"] for row in pending[4:]))
        self.flow(task, "no-external-purchase", {"confirmed": True})
        confirmed = checks()
        self.assertTrue(all(row["done"] for row in confirmed[4:]))
        self.assertFalse(confirmed[3]["done"], "无外采确认不代替辅费确认")

    def test_archive_purchase_checks_reconcile_returns_and_require_approval(self):
        task = self.received_task()
        self.flow(task, "preparation", {
            "productId": task["products"][0]["id"], "action": "finished", "quantity": "10",
            "registeredDate": self.due, "handlerUserId": "buyer",
            "supplierProfileId": str(self.profile.pk), "requiredDate": self.due,
        })
        detail = self.api("get", f"tasks/{task['id']}/execution-detail")["item"]
        checks = next(row for row in detail["nodes"] if row["id"] == "archive")["archiveChecks"]
        self.assertEqual(checks[2]["label"], "仓库入库与退货")
        self.assertFalse(checks[1]["done"])
        self.assertFalse(any(row["done"] for row in checks[4:]))

    def flow(self, task, action, payload, *, user="buyer", status=200, operation_id=None):
        import uuid
        return self.api("post", f"tasks/{task['id']}/flow/{action}", {
            "expectedVersion": task["version"], "operationId": operation_id or str(uuid.uuid4()), **payload,
        }, user=user, status=status)

    def test_stock_registration_edit_preserves_legacy_completion_when_omitted(self):
        from ..tasks.models import TaskPreparationRegistration
        task = self.received_task()
        from ..shared.serializers import record
        registration = record(self.legacy_stock_registration(task, '4', completed=True))
        self.flow(self.task(task["id"]), "preparation-update", {
            "registrationId": registration["id"], "registrationVersion": registration["version"],
            "registeredDate": self.due, "handlerUserId": "buyer", "note": "校对入库登记",
        })
        saved = TaskPreparationRegistration.objects.get(pk=registration["id"])
        self.assertEqual(saved.note, "校对入库登记")
        self.assertTrue(saved.details["completed"], "省略完成字段不能改写历史人工标记")
        detail = self.api("get", f"tasks/{task['id']}/execution-detail")["item"]["taskFlow"]
        self.assertEqual(detail["products"][0]["preparationPercent"], 0, "登记仍不等于实际入库")

    def test_preparation_failure_rolls_back_business_records(self):
        from ..purchases.models import PurchaseOrder
        from ..tasks.models import TaskPreparationRegistration, TaskNodeRecord
        task = self.received_task()
        self.flow(task, "preparation", {"productId": task["products"][0]["id"], "action": "finished", "quantity": "1", "registeredDate": self.due, "handlerUserId": "buyer", "supplierProfileId": str(self.profile.pk), "requiredDate": self.due}, user="outsider", status=404)
        self.assertFalse(PurchaseOrder.objects.exists())
        self.assertFalse(TaskPreparationRegistration.objects.exists())
        self.assertFalse(TaskNodeRecord.objects.exists())
        self.assertEqual(self.task(task["id"])["version"], task["version"])

    def test_historical_received_task_hides_intake_approval(self):
        from ..tasks.models import IntakeReview
        task = self.received_task()
        IntakeReview.objects.filter(task_id=task["id"]).delete()
        detail = self.api("get", f"tasks/{task['id']}/execution-detail")["item"]
        self.assertFalse(detail["taskFlow"]["showApproval"])
        self.assertNotIn("intake_approval", [row["id"] for row in detail["taskFlow"]["nodes"]])
        self.assertEqual(len(detail["nodes"]), 10)

    def test_warehouse_nodes_are_readonly_even_for_manager(self):
        task = self.received_task()
        nodes = self.api("get", f"tasks/{task['id']}/execution-detail")["item"]["taskFlow"]["nodes"]
        for node in nodes:
            if node["id"] in {"quality", "warehouse", "shipping"}:
                self.assertFalse(node["capabilities"]["canEdit"])

    def test_chat_has_server_actor_and_idempotent_submission(self):
        from uuid import uuid4
        task = self.received_task()
        body = {"expectedVersion": task["version"], "operationId": str(uuid4()), "nodeId": "purchase", "note": "核对图纸", "kind": "note"}
        one = self.api("post", f"tasks/{task['id']}/node-records", body, user="buyer", status=201)["item"]
        two = self.api("post", f"tasks/{task['id']}/node-records", body, user="buyer", status=201)["item"]
        self.assertEqual(one["id"], two["id"])
        detail = self.api("get", f"tasks/{task['id']}/execution-detail")["item"]["taskFlow"]
        self.assertEqual(len(detail["records"]["purchase"]), 1)
        self.assertEqual(detail["records"]["purchase"][0]["createdByName"], "buyer")
        self.assertTrue(detail["records"]["purchase"][0]["createdAt"])

    def test_expense_registration_requires_outbound_and_can_reopen(self):
        from django.utils import timezone
        from ..tasks.models import ProcurementTask
        task = self.received_task()
        self.flow(task, "expense-confirmation", {"confirmed": True}, status=409)
        ProcurementTask.objects.filter(pk=task["id"]).update(delivered_at=timezone.now())
        self.flow(task, "expense-confirmation", {"confirmed": True}, user="finance")
        detail = self.api("get", f"tasks/{task['id']}/execution-detail")["item"]["taskFlow"]
        self.assertTrue(detail["closeout"]["expenseConfirmed"])
        current = self.task(task["id"])
        self.flow(current, "expense-confirmation", {"confirmed": False})
        self.assertFalse(self.api("get", f"tasks/{task['id']}/execution-detail")["item"]["taskFlow"]["closeout"]["expenseConfirmed"])

    def test_task_expense_creates_and_edits_allocation_atomically_without_purchase(self):
        from ..settlement.models import PurchaseExpense
        task = self.received_task()
        payload = {"ledgerId": str(self.ledger.pk), "category": "运费", "issuerName": "测试运输单位", "payeeName": "测试收款单位", "amount": "20", "registeredDate": self.due}
        # Use the fixed business expense category.
        from ..settings.policy import options_at
        payload["category"] = options_at({}, "options.purchaseExpenseCategories")[0]["label"]
        first = self.flow(task, "expense", payload)["item"]
        expense = PurchaseExpense.objects.get(pk=first["id"])
        self.assertEqual(expense.allocations.get().task_id, expense.ledger.procurementtask_set.get().pk)
        current = self.task(task["id"])
        self.flow(current, "expense", {**payload, "amount": "10", "expenseId": first["id"], "expenseVersion": first["version"]})
        expense.refresh_from_db()
        self.assertEqual(str(expense.amount), "10.000000")
        self.assertEqual(str(expense.allocations.get().amount), "10.000000")
        history = self.api("get", f"tasks/{task['id']}/execution-detail")["item"]["taskFlow"]["activity"]
        self.assertEqual([row["action"] for row in history if row["nodeId"] == "expense"],
                         ["task_expense_reallocation", "expense_registered"], "登记与编辑各一条，不重复展示创建命令")

    def test_partial_outbound_does_not_pass_archive_check(self):
        from django.utils import timezone
        from ..warehouse.models import WarehouseFeedback
        task = self.received_task()
        WarehouseFeedback.objects.create(ledger=self.ledger, task_product_id=task["products"][0]["id"], kind="finished_issue", source_app="warehouse-management", external_id="issue-one", source_revision=1, received_quantity=1, inspected_quantity=1, qualified_quantity=1, status="completed", as_of=timezone.now(), created_by_user_id="test")
        detail = self.api("get", f"tasks/{task['id']}/execution-detail")["item"]
        shipping = next(row for row in detail["taskFlow"]["nodes"] if row["id"] == "shipping")
        self.assertEqual(shipping["percent"], 10)
        self.assertFalse(next(row for row in detail["nodes"] if row["id"] == "archive")["archiveChecks"][0]["done"])

    def test_confirmed_expenses_cannot_be_changed_through_global_ledger(self):
        from django.utils import timezone
        from ..tasks.models import ProcurementTask
        from ..settlement.models import PurchaseExpense
        from ..settings.policy import options_at
        from uuid import uuid4
        task = self.received_task()
        payload = {"ledgerId": str(self.ledger.pk), "category": options_at({}, "options.purchaseExpenseCategories")[0]["label"], "issuerName": "测试供应商", "payeeName": "测试供应商", "amount": "20", "registeredDate": self.due}
        expense = self.flow(task,"expense",payload)["item"]
        ProcurementTask.objects.filter(pk=task["id"]).update(delivered_at=timezone.now())
        self.flow(self.task(task["id"]),"expense-confirmation",{"confirmed": True})
        response = self.api("put",f"settlement/expenses/{expense['id']}",{**payload,"amount":"30","expectedVersion":expense["version"],"operationId":str(uuid4())},user="finance",status=409)
        self.assertEqual(response["code"],"EXPENSE_REGISTRATION_CONFIRMED")
        self.api("post",f"settlement/expenses/{expense['id']}/void",{"reason":"测试","expectedVersion":expense["version"],"operationId":str(uuid4())},user="finance",status=409)
        self.assertEqual(str(PurchaseExpense.objects.get(pk=expense["id"]).amount),"20.000000")
        self.assertEqual(len(self.api("get",f"settlement/expenses?ledgerId={self.ledger.pk}",user="finance")["items"]),1)

    def test_archive_retry_is_idempotent_and_preserves_actor(self):
        from django.utils import timezone
        from ..tasks.models import ProcurementTask
        from uuid import uuid4
        task = self.received_task()
        ProcurementTask.objects.filter(pk=task["id"]).update(delivered_at=timezone.now())
        self.flow(task,"no-external-purchase",{"confirmed":True})
        self.flow(self.task(task["id"]),"expense-confirmation",{"confirmed":True})
        current=self.task(task["id"])
        body={"expectedVersion":current["version"],"operationId":str(uuid4()),"status":"completed","conclusion":"真实资料归档"}
        one=self.api("post",f"tasks/{task['id']}/archive",body,user="buyer")["item"]
        two=self.api("post",f"tasks/{task['id']}/archive",body,user="buyer")["item"]
        self.assertEqual(one["id"],two["id"])
        flow=self.api("get",f"tasks/{task['id']}/execution-detail")["item"]["taskFlow"]
        self.assertEqual(flow["archive"]["archivedByName"],"buyer")
        self.assertEqual(len(flow["archive"]["checklist"]),7)
        self.flow(self.task(task["id"]),"technical",{"productId":task["products"][0]["id"],"field":"drawing","value":True},status=409)

    def test_parent_receipt_does_not_complete_each_historical_target(self):
        from django.utils import timezone
        from ..warehouse.models import WarehouseFeedback
        task=self.received_task();product=task["products"][0]
        from ..assembly.models import AssemblyTarget
        for key in ["a", "b"]:
            AssemblyTarget.objects.create(ledger=self.ledger, task_product_id=product["id"], split_key=key,
                name="历史执行项", item_code=self.item.code, unit="件", required_quantity=10)
        for key in ["a","b"]:
            self.legacy_stock_registration(task, '10', split_key=key)
        WarehouseFeedback.objects.create(ledger=self.ledger,task_product_id=product["id"],kind="finished_receipt",source_app="warehouse-management",external_id="parent-only",source_revision=1,received_quantity=10,qualified_quantity=10,inspected_quantity=10,status="completed",as_of=timezone.now(),created_by_user_id="test")
        flow=self.api("get",f"tasks/{task['id']}/execution-detail")["item"]["taskFlow"]
        self.assertEqual([row["preparationPercent"] for row in flow["products"][0]["executionTargets"]],[0,0])

    def test_finished_arrivals_are_isolated_between_historical_targets(self):
        from django.utils import timezone
        from ..warehouse.models import WarehouseFeedback
        task = self.received_task()
        product = task["products"][0]
        from ..assembly.models import AssemblyTarget
        for key in ["a", "b"]:
            AssemblyTarget.objects.create(ledger=self.ledger, task_product_id=product["id"], split_key=key,
                name="历史执行项"+key, item_code=self.item.code, unit="件", required_quantity=10)
        references = []
        for key in ["a", "b"]:
            result = self.flow(self.task(task["id"]), "preparation", {
                "productId": product["id"], "splitKey": key, "action": "finished", "quantity": "10",
                "registeredDate": self.due, "handlerUserId": "buyer", "supplierProfileId": str(self.profile.pk),
                "requiredDate": self.due})["item"]
            references.append(result["executionRefs"][0])
        WarehouseFeedback.objects.create(ledger=self.ledger, order_line_id=references[0]["lineId"],
            kind="purchase_receipt", source_app="warehouse-management", external_id="split-a",
            source_revision=1, received_quantity=3, inspected_quantity=3, qualified_quantity=2,
            abnormal_quantity=1, status="partial", as_of=timezone.now(), created_by_user_id="test")
        WarehouseFeedback.objects.create(ledger=self.ledger, task_product_id=product["id"],
            kind="finished_receipt", source_app="warehouse-management", external_id="parent",
            source_revision=1, received_quantity=10, inspected_quantity=10, qualified_quantity=10,
            status="completed", as_of=timezone.now(), created_by_user_id="test")
        flow = self.api("get", f"tasks/{task['id']}/execution-detail")["item"]["taskFlow"]
        a, b = flow["products"][0]["executionTargets"]
        self.assertEqual(a["purchaseFacts"]["finished"]["receivedQuantity"], "3.000000")
        self.assertEqual(a["purchaseFacts"]["finished"]["qualifiedQuantity"], "2.000000")
        self.assertEqual(b["purchaseFacts"]["finished"]["receivedQuantity"], "0")
        self.assertFalse(a["purchaseFacts"]["finished"]["qualifiedComplete"])
        self.assertEqual(a["assemblyPercent"], 0)
        self.assertEqual(b["assemblyPercent"], 0)

    def test_only_current_receipt_and_shipment_revisions_contribute_to_progress(self):
        from django.utils import timezone
        from ..warehouse.models import WarehouseFeedback
        task = self.received_task()
        for kind in ["finished_receipt", "finished_issue"]:
            for index in [1, 2]:
                WarehouseFeedback.objects.create(ledger=self.ledger, task_product_id=task["products"][0]["id"],
                    kind=kind, source_app="warehouse-management", external_id=f"{kind}-{index}",
                    source_revision=index, is_current=index==2, received_quantity=index*2, inspected_quantity=index*2, qualified_quantity=index*2,
                    status="partial", as_of=timezone.now(), created_by_user_id="test")
        flow = self.api("get", f"tasks/{task['id']}/execution-detail")["item"]["taskFlow"]
        for node in ["quality", "warehouse", "shipping"]:
            self.assertEqual(next(row for row in flow["nodes"] if row["id"] == node)["percent"], 40)

    def test_mixed_payment_is_counted_by_actual_transaction_allocations(self):
        from decimal import Decimal
        from ..settlement.models import PurchaseExpense, PaymentRequest, PaymentRequestLine, PaymentTransaction, PaymentTransactionLine
        from ..settlement.payment_balances import balance
        order=self.purchase()
        expense=PurchaseExpense.objects.create(ledger=self.ledger,number="MIX-EXP",category="运费",issuer_name="供应商",payee_name="供应商",amount=40,registered_date=self.due,created_by_user_id="manager")
        request=PaymentRequest.objects.create(ledger=self.ledger,number="MIX-PAY",kind="non_order",amount=100,status="partial",requested_date=self.due,expected_payment_date=self.due,requester_user_id="buyer",created_by_user_id="buyer")
        goods=PaymentRequestLine.objects.create(ledger=self.ledger,request=request,line_no=1,purchase_order_id=order["id"],amount=60,created_by_user_id="buyer")
        fees=PaymentRequestLine.objects.create(ledger=self.ledger,request=request,line_no=2,expense=expense,amount=40,created_by_user_id="buyer")
        tx=PaymentTransaction.objects.create(ledger=self.ledger,number="MIX-TX",request=request,amount=70,payment_date=self.due,bank_voucher="MIX-VOUCHER",created_by_user_id="finance")
        for line,amount in [(goods,60),(fees,10)]:
            PaymentTransactionLine.objects.create(ledger=self.ledger,transaction=tx,request=request,request_line=line,amount=amount,created_by_user_id="finance")
        from ..purchases.models import PurchaseOrder
        self.assertEqual(balance(order=PurchaseOrder.objects.get(pk=order["id"])),(Decimal(60),Decimal(0)))
        self.assertEqual(balance(expense=expense),(Decimal(10),Decimal(30)))
        from ..tasks.closeout_projection import payment_request
        request.refresh_from_db()
        self.assertEqual(payment_request(request)["remainingAmount"], "30.000000")

    def test_arrival_completion_requires_each_purchase_line_to_arrive(self):
        from ..tasks.models import TaskProduct, TaskPreparationRegistration
        from ..tasks.flow_preparation import purchase_facts
        task = self.received_task()
        product = TaskProduct.objects.get(pk=task['products'][0]['id'])
        orders = [self.ordered(), self.ordered()]
        TaskPreparationRegistration.objects.create(
            ledger=self.ledger, task=product.task, task_product=product,
            action='finished', quantity='10', registered_date=self.due,
            handler_user_id='buyer', created_by_user_id='buyer',
            execution_refs=[{'type':'purchase','id':row['id'],'lineId':row['lines'][0]['id']} for row in orders],
        )
        self.warehouse(orders[0], received='20', qualified='20', abnormal='0')
        facts = purchase_facts(product, '', 'finished')
        self.assertEqual(facts['receivedQuantity'], '20.000000')
        self.assertFalse(facts['arrivedComplete'], '一行超收到货不能覆盖另一行的缺口')
        self.assertFalse(facts['qualifiedComplete'])
        self.warehouse(orders[1], received='10', qualified='10', abnormal='0')
        facts = purchase_facts(product, '', 'finished')
        self.assertTrue(facts['arrivedComplete'])
        self.assertTrue(facts['qualifiedComplete'])

    def test_historical_supplier_hints_only_use_visible_commercial_orders_in_current_ledger(self):
        from ..catalogs.models import SupplierLedgerProfile
        from ..tasks.models import ProcurementTask
        from ..tasks.flow_preparation import purchase_history
        task = ProcurementTask.objects.get(pk=self.received_task()['id'])
        accepted = self.ordered()
        self.purchase()  # A newer draft is not a commercial price reference.
        profile = self.profile  # Supplier profiles are shared across ledgers.
        other = self.api('post', 'purchases', self.purchase_payload(
            ledgerId=str(self.other.pk), supplierProfileId=str(profile.pk),
        ), user='buyer', status=201)['item']
        other = self.submitted(other)
        self.api('post', f"purchases/{other['id']}/review", {
            'expectedVersion':other['version'], 'contractId':other['generatedContractId'], 'decision':'approve',
        })
        hints = purchase_history(task, self.ctx())
        self.assertEqual(len(hints), 1)
        self.assertEqual(hints[0]['orderNumber'], accepted['number'])
        self.assertEqual(hints[0]['supplierProfileId'], str(self.profile.pk))
        self.assertEqual(purchase_history(task, self.ctx('sales')), hints)


class RemovedProductSplittingTests(ProcurementTests):
    def test_removed_endpoints_cannot_create_or_edit_targets(self):
        from uuid import uuid4
        from ..assembly.models import AssemblyTarget
        from ..tasks.models import TaskProduct
        task = self.received_task()
        product = task["products"][0]
        self.api("post", f"tasks/{task['id']}/flow/split", {
            "expectedVersion": task["version"], "operationId": str(uuid4()),
            "productId": product["id"], "items": [{"key": "removed", "name": "旧请求", "unit": "件", "quantity": "1"}],
        }, status=404)
        from django.urls import resolve, Resolver404
        with self.assertRaises(Resolver404):
            resolve(f"/api/procurement-management/tasks/{task['id']}/products/{product['id']}/split-catalog")
        self.assertFalse(AssemblyTarget.objects.filter(task_product_id=product["id"]).exists())
        self.assertEqual(self.task(task["id"])["version"], task["version"])
        flow_product = self.api("get", f"tasks/{task['id']}/execution-detail")["item"]["taskFlow"]["products"][0]
        self.assertTrue({"splitItems", "splitMode", "splitRemark", "splitEditable", "splitLockReason"}.isdisjoint(flow_product))
        self.assertNotIn("split_remark", {field.name for field in TaskProduct._meta.fields})
