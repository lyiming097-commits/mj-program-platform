from django.utils import timezone

from .base import PREFIX, ProcurementTests
from ..tasks.models import ProcurementTask


class ExecutionDetailTests(ProcurementTests):
    def archive_ready_task(self):
        from ..tasks.models import TaskFlowState
        task = self.received_task()
        ProcurementTask.objects.filter(pk=task['id']).update(delivered_at=timezone.now())
        TaskFlowState.objects.create(task_id=task['id'], ledger=self.ledger, expense_confirmed_at=timezone.now(), expense_confirmed_by_user_id='buyer', no_external_purchase=True, no_external_confirmed_by_user_id='buyer', created_by_user_id='buyer')
        return task

    def test_execution_detail_has_the_ten_purchase_nodes(self):
        task = self.received_task()
        result = self.api("get", f"tasks/{task['id']}/execution-detail")["item"]
        self.api("get", f"tasks/{task['id']}/execution-detail?ledgerId={self.other.pk}", status=404)
        expected = [
            ("request", "采购需求", "商务/销售", "确认需求来源、产品范围和交期。", ["采购需求确认", "产品与交期确认", "计划采购接收"], [
                "需求来源", "需求名称", "提出人员", "需求类型", "产品/项目", "需求数量", "需求交付日期", "目标到货日期", "当前状态",
            ]),
            ("bom", "BOM拆料", "计划采购/技术", "核对 BOM、库存和物料分流。", ["BOM查询", "材料分流", "库存判断"], [
                "BOM来源", "产品代码/BOM匹配", "拆料物料", "材料分类", "缺料项", "推荐供应商", "采购合同触发", "内产任务", "BOM状态",
            ]),
            ("contract", "采购合同", "采购员", "依据拆料结果制作并提交采购合同。", ["制作采购合同", "合同条款确认", "提交订单审批"], [
                "采购员", "供应商", "合同金额", "计划到货", "采购合同", "合同状态", "交付仓库",
            ]),
            ("approval", "订单审批", "采购主管", "审核采购合同和订单金额。", ["订单审批", "审批意见", "异常协调"], [
                "供应商", "采购合同", "订单金额", "计划到货", "采购员", "审批状态",
            ]),
            ("inspection", "到货检验", "采购/仓库/质检", "接收仓库回执并完成到货验收。", ["到货登记", "数量核对", "检验确认"], [
                "到货仓库", "到货物料", "到货数量", "验收负责人", "物流状态", "验收状态",
            ]),
            ("warehouse", "采购入库", "仓库", "确认采购物料入库和库存可用性。", ["采购入库", "库位确认", "库存可用"], [
                "入库仓库", "目标库位", "入库数量", "入库单号", "入库操作人", "入库状态",
            ]),
            ("payment", "采购付款", "财务", "完成对账、付款申请和付款凭证登记。", ["对账确认", "付款申请", "付款凭证"], [
                "收款方", "应付金额", "付款方式", "付款状态", "付款依据", "付款负责人",
            ]),
            ("invoice", "进项发票", "财务", "登记发票并匹配采购订单内容。", ["收票登记", "订单内容匹配", "认证归档"], [
                "供应商", "发票类型", "发票号码", "订单金额", "已匹配金额", "待匹配金额", "匹配状态",
            ]),
            ("expense", "辅费登记", "财务/采购", "登记运输、搬运和检测等辅助费用。", ["辅助费用登记", "费用分摊", "成本归集"], [
                "运输费", "搬运费", "检测费", "辅助费用归属", "辅助费用登记人", "辅助费用状态",
            ]),
            ("archive", "归档", "采购员", "收集资料并确认采购任务归档。", ["资料收集", "完整度检查", "归档确认"], [
                "采购单编号", "资料完整度", "归档资料", "归档人", "归档时间", "归档状态",
            ]),
        ]
        self.assertEqual([node["id"] for node in result["nodes"]], [item[0] for item in expected])
        self.assertEqual(len(result["nodes"]), 10)
        for node, (node_id, label, role, requirement, operations, fields) in zip(result["nodes"], expected):
            self.assertEqual(node["id"], node_id)
            self.assertEqual(node["label"], label)
            self.assertEqual(node["role"], role)
            self.assertEqual(node["requirement"], requirement)
            self.assertEqual([row["operation"] for row in node["operations"]], operations)
            self.assertEqual([field["label"] for field in node["fields"]], fields)
            self.assertIn("capabilities", node)
            self.assertIn("relatedRecords", node)
            self.assertIn("tables", node)

        for node_id in ("bom", "inspection", "warehouse"):
            self.assertIn("subblocks", next(node for node in result["nodes"] if node["id"] == node_id))

    def test_execution_operation_record_and_archive_are_persisted(self):
        task = self.received_task()
        detail = self.api("get", f"tasks/{task['id']}/execution-detail")["item"]
        self.assertEqual(len(detail["nodes"]), 10)
        self.api(
            "put",
            f"tasks/{task['id']}/execution-operations/request:1",
            {"expectedVersion": 1, "status": "completed", "ownerUserId": "buyer", "resultObject": {"confirmed": True}, "note": "已确认"},
            user="buyer",
        )
        self.api(
            "put",
            f"tasks/{task['id']}/execution-operations/request:1",
            {"expectedVersion": 1, "status": "processing", "ownerUserId": "buyer", "resultObject": {}, "note": "过期版本"},
            user="buyer",
            status=409,
        )
        self.api(
            "post",
            f"tasks/{task['id']}/node-records",
            {"expectedVersion": task["version"], "nodeId": "request", "kind": "note", "note": "需求已核对", "resultObject": {}},
            user="buyer",
            status=201,
        )
        self.api(
            "post",
            f"tasks/{task['id']}/node-records",
            {"expectedVersion": task["version"], "nodeId": "request", "kind": "note", "note": "过期版本", "resultObject": {}},
            user="buyer",
            status=409,
        )
        latest = self.task(task["id"])
        self.api(
            "post",
            f"tasks/{task['id']}/archive",
            {"expectedVersion": latest["version"], "status": "processing", "checklist": [{"key": "contract", "complete": False}], "conclusion": "资料待补齐"},
            user="buyer",
        )
        result = self.api("get", f"tasks/{task['id']}/execution-detail")["item"]
        request = next(node for node in result["nodes"] if node["id"] == "request")
        self.assertEqual(request["operations"][0]["status"], "completed")
        self.assertEqual(len(request["relatedRecords"]), 1)
        archive = next(node for node in result["nodes"] if node["id"] == "archive")
        self.assertEqual(archive["status"], "processing")
        self.assertEqual(archive["archiveConclusion"], "资料待补齐")

    def test_purchaser_can_read_and_edit_business_nodes(self):
        task = self.received_task()
        result = self.api("get", f"tasks/{task['id']}/execution-detail", user="sales")["item"]
        self.assertTrue(all(node["capabilities"]["canView"] for node in result["nodes"]))
        self.assertTrue(next(node for node in result["nodes"] if node["id"] == "request")["capabilities"]["canEdit"])
        self.assertFalse(next(node for node in result["nodes"] if node["id"] == "warehouse")["capabilities"]["canEdit"])
        self.api(
            "put",
            f"tasks/{task['id']}/execution-operations/request:1",
            {"expectedVersion": 1, "status": "completed", "ownerUserId": "sales", "resultObject": {}, "note": "采购人员办理"},
            user="sales",
        )

    def test_purchaser_can_process_settlement_and_archive(self):
        task = self.received_task()
        task_model = ProcurementTask.objects.get(pk=task["id"])
        task_model.delivered_at = timezone.now()
        task_model.save(update_fields=["delivered_at"])
        result = self.api("get", f"tasks/{task['id']}/execution-detail", user="finance")["item"]
        self.assertTrue(next(node for node in result["nodes"] if node["id"] == "payment")["capabilities"]["canEdit"])
        self.assertTrue(next(node for node in result["nodes"] if node["id"] == "invoice")["capabilities"]["canEdit"])
        self.assertTrue(next(node for node in result["nodes"] if node["id"] == "expense")["capabilities"]["canEdit"])
        self.assertTrue(next(node for node in result["nodes"] if node["id"] == "archive")["capabilities"]["canEdit"])
        self.api(
            "post",
            f"tasks/{task['id']}/archive",
            {"expectedVersion": task["version"], "status": "processing", "checklist": [], "conclusion": ""},
            user="finance",
        )

    def test_completed_archive_is_immutable(self):
        task = self.archive_ready_task()
        latest = self.task(task["id"])
        saved = self.api(
            "post",
            f"tasks/{task['id']}/archive",
            {"expectedVersion": latest["version"], "status": "completed", "checklist": [], "conclusion": "已归档"},
            user="buyer",
        )["item"]
        self.api(
            "post",
            f"tasks/{task['id']}/archive",
            {"expectedVersion": self.task(task["id"])["version"], "archiveVersion": saved["version"], "status": "processing", "checklist": [], "conclusion": "尝试修改"},
            user="buyer",
            status=409,
        )
        self.api(
            "put",
            f"tasks/{task['id']}/execution-operations/archive:1",
            {"expectedVersion": 1, "status": "processing", "ownerUserId": "buyer", "resultObject": {}, "note": "尝试修改操作"},
            user="buyer",
            status=409,
        )

    def test_completed_archive_rejects_attachment_upload(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.test import override_settings
        from django.urls import resolve

        task = self.archive_ready_task()
        saved = self.api(
            "post",
            f"tasks/{task['id']}/archive",
            {"expectedVersion": self.task(task["id"])["version"], "status": "completed", "checklist": [], "conclusion": "已归档"},
            user="buyer",
        )["item"]
        with TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media):
            request = self.factory.post(
                PREFIX + "attachments",
                {
                    "objectType": "task-archive",
                    "objectId": saved["id"],
                    "expectedVersion": saved["version"],
                    "file": SimpleUploadedFile("归档.txt", b"locked"),
                },
                format="multipart",
            )
            request.auth_user_id = "buyer"
            response = resolve(request.path).func(request)
            self.assertEqual(response.status_code, 409, response.data)
            self.assertIn("ARCHIVE_IMMUTABLE", str(response.data))
            self.assertEqual(len(list(Path(media).glob("*/content"))), 0)
