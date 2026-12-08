import json
from unittest.mock import patch

from django.test import RequestFactory, TestCase

from .models import WorkshopTask
from .api.tasks import workshop_action
from .services.tasks import advance_workshop_task, create_workshop_task


class ProductionTaskSheetTests(TestCase):
    def _production_request(self, payload):
        request = RequestFactory().post(
            "/api/production-order-new/workshop-tasks/WS-CRM-CHANGE/save_sheet",
            data=json.dumps(payload, ensure_ascii=False),
            content_type="application/json",
        )
        request.auth_user_id = "task-sheet-user"
        request.auth_actor_user_id = "task-sheet-user"
        request.auth_user_name = "任务单测试员"
        request.auth_actor_name = "任务单测试员"
        request.auth_token_claims = {"businessRoles": ["production"]}
        request.auth_introspection = request.auth_token_claims
        request.auth_can_use_system_admin = True
        request.auth_is_proxy = False
        return request

    @patch("production_order_new_api.api.tasks.require_crm_customer")
    def test_http_save_sheet_cannot_switch_an_existing_crm_customer(self, require_customer):
        existing_snapshot = {
            "source": "crm",
            "id": "CRM-TASK-A",
            "customerId": "CRM-TASK-A",
            "name": "任务客户A",
        }
        task = create_workshop_task({
            "taskNo": "WS-CRM-CHANGE",
            "workshop": "sheet",
            "processName": "生产加工",
            "quantity": 1,
            "crmCustomerId": "CRM-TASK-A",
            "crmCustomerSnapshot": existing_snapshot,
            "productionTaskSheet": {
                "orderType": "外部订单",
                "customerName": "任务客户A",
                "crmCustomerId": "CRM-TASK-A",
                "crmCustomerSnapshot": existing_snapshot,
                "products": [{"productName": "客户产品", "quantity": "1"}],
            },
        }, actor_id="task-sheet-user", actor_name="任务单测试员")

        replacement_snapshot = {
            "source": "crm",
            "id": "CRM-TASK-B",
            "customerId": "CRM-TASK-B",
            "name": "任务客户B",
        }
        require_customer.side_effect = lambda payload, _request, **_kwargs: {
            **payload,
            "crmCustomerId": "CRM-TASK-B",
            "crmCustomerSnapshot": replacement_snapshot,
            "customer": "任务客户B",
            "customerName": "任务客户B",
        }
        response = workshop_action(
            self._production_request({
                "productionTaskSheet": {
                    "orderType": "外部订单",
                    "customerName": "任务客户B",
                    "crmCustomerId": "CRM-TASK-B",
                    "crmCustomerSnapshot": replacement_snapshot,
                    "products": [{"productName": "客户产品", "quantity": "1"}],
                },
            }),
            task.task_no,
            "save_sheet",
        )

        self.assertEqual(response.status_code, 409)
        response_payload = json.loads(response.content.decode("utf-8"))
        self.assertEqual(response_payload["code"], "CRM_CUSTOMER_CHANGE_FORBIDDEN")
        task.refresh_from_db()
        saved_sheet = task.detail["productionTaskSheet"]
        self.assertEqual(saved_sheet["crmCustomerId"], "CRM-TASK-A")
        self.assertEqual(saved_sheet["crmCustomerSnapshot"], existing_snapshot)
        require_customer.assert_called_once()

    def test_http_save_sheet_keeps_legacy_unbound_text_customer_editable(self):
        task = create_workshop_task({
            "taskNo": "WS-LEGACY-TEXT-EDIT",
            "workshop": "sheet",
            "processName": "历史文本任务",
            "quantity": 1,
            "productionTaskSheet": {
                "customerName": "历史文本客户",
                "projectName": "历史项目",
                "products": [{"productName": "历史产品", "quantity": "1"}],
            },
        }, actor_id="task-sheet-user", actor_name="任务单测试员")

        response = workshop_action(
            self._production_request({
                "productionTaskSheet": {
                    "customerName": "历史文本客户（更新）",
                    "projectName": "历史项目（更新）",
                    "products": [{"productName": "历史产品", "quantity": "1"}],
                },
            }),
            task.task_no,
            "save_sheet",
        )

        self.assertEqual(response.status_code, 200)
        task.refresh_from_db()
        self.assertEqual(task.detail["productionTaskSheet"]["customerName"], "历史文本客户（更新）")
        self.assertEqual(task.detail["productionTaskSheet"]["projectName"], "历史项目（更新）")

    def test_http_save_sheet_cannot_remove_customer_by_switching_to_internal(self):
        snapshot = {
            "source": "crm",
            "id": "CRM-TASK-LOCKED",
            "customerId": "CRM-TASK-LOCKED",
            "name": "不可解绑客户",
        }
        task = create_workshop_task({
            "taskNo": "WS-CRM-INTERNAL-SWITCH",
            "workshop": "sheet",
            "processName": "客户任务",
            "quantity": 1,
            "crmCustomerId": "CRM-TASK-LOCKED",
            "crmCustomerSnapshot": snapshot,
            "productionTaskSheet": {
                "orderType": "外部订单",
                "customerName": "不可解绑客户",
                "crmCustomerId": "CRM-TASK-LOCKED",
                "crmCustomerSnapshot": snapshot,
                "products": [{"productName": "客户产品", "quantity": "1"}],
            },
        }, actor_id="task-sheet-user", actor_name="任务单测试员")

        response = workshop_action(
            self._production_request({
                "productionTaskSheet": {
                    "orderType": "内部订单",
                    "customerName": "内部需求",
                    "products": [{"productName": "客户产品", "quantity": "1"}],
                },
            }),
            task.task_no,
            "save_sheet",
        )

        self.assertEqual(response.status_code, 409)
        response_payload = json.loads(response.content.decode("utf-8"))
        self.assertEqual(response_payload["code"], "CRM_CUSTOMER_CHANGE_FORBIDDEN")
        task.refresh_from_db()
        self.assertEqual(task.detail["productionTaskSheet"]["crmCustomerId"], "CRM-TASK-LOCKED")

    def test_external_customer_identity_survives_create_and_save_round_trip(self):
        snapshot = {
            "source": "crm",
            "id": "CRM-TASK-001",
            "customerId": "CRM-TASK-001",
            "name": "CRM任务客户",
        }
        sheet = {
            "customerName": "过期客户名称",
            "crmCustomerId": "CRM-TASK-001",
            "crmCustomerSnapshot": snapshot,
            "projectName": "外部文本任务项目",
            "products": [{
                "productCode": "K-CRM-001",
                "productName": "客户定制产品",
                "unit": "件",
                "quantity": "2",
            }],
        }
        task = create_workshop_task({
            "taskNo": "WS-CRM-TASK",
            "workshop": "sheet",
            "processName": "生产加工",
            "quantity": 2,
            "customer": "CRM任务客户",
            "customerName": "CRM任务客户",
            "crmCustomerId": "CRM-TASK-001",
            "crmCustomerSnapshot": snapshot,
            "productionTaskSheet": sheet,
        }, actor_id="tester", actor_name="测试人")

        stored = WorkshopTask.objects.get(pk=task.task_no)
        stored_sheet = stored.detail["productionTaskSheet"]
        self.assertEqual(stored_sheet["crmCustomerId"], "CRM-TASK-001")
        self.assertEqual(stored_sheet["crmCustomerSnapshot"], snapshot)
        self.assertEqual(stored_sheet["customerName"], "CRM任务客户")

        saved = advance_workshop_task(
            task.task_no,
            "save_sheet",
            {"productionTaskSheet": {**sheet, "contract": "文本合同"}},
            actor_id="tester",
            actor_name="测试人",
        )
        saved_sheet = saved.detail["productionTaskSheet"]
        self.assertEqual(saved_sheet["crmCustomerId"], "CRM-TASK-001")
        self.assertEqual(saved_sheet["crmCustomerSnapshot"], snapshot)
        self.assertEqual(saved_sheet["customerName"], "CRM任务客户")
        self.assertEqual(WorkshopTask.objects.get(pk=task.task_no).detail["productionTaskSheet"]["contract"], "文本合同")

    def test_text_only_task_sheet_can_be_created_and_saved(self):
        sheet = {
            "customerName": "测试客户",
            "projectName": "文本任务项目",
            "products": [{
                "productCode": "K-001",
                "productName": "测试产品",
                "unit": "件",
                "quantity": "2",
            }],
        }
        task = create_workshop_task({
            "taskNo": "WS-TEXT-SHEET",
            "workshop": "sheet",
            "processName": "生产加工",
            "quantity": 2,
            "productionTaskSheet": sheet,
        }, actor_id="tester", actor_name="测试人")
        self.assertIsNone(task.order_id)
        self.assertIsNone(task.product_id)
        saved = advance_workshop_task(
            task.task_no,
            "save_sheet",
            {"productionTaskSheet": {**sheet, "contract": "文本合同"}},
            actor_id="tester",
            actor_name="测试人",
        )
        self.assertEqual(saved.detail["productionTaskSheet"]["contract"], "文本合同")
        self.assertEqual(WorkshopTask.objects.get(pk=task.task_no).detail["productionTaskSheet"]["projectName"], "文本任务项目")

    def test_sheet_process_axis_requires_sequential_integer_quantities_and_records_audit(self):
        task = create_workshop_task({
            "taskNo": "WS-SHEET-AXIS",
            "workshop": "sheet",
            "processName": "板材下料与折弯",
            "quantity": 2,
            "productionTaskSheet": {
                "customerName": "内部轴测试",
                "orderType": "内部订单",
                "products": [{"productName": "钣金件", "unit": "件", "quantity": "2"}],
            },
            "orderType": "内部订单",
        }, actor_id="tester", actor_name="测试人")

        with self.assertRaisesRegex(Exception, "整数"):
            advance_workshop_task(task.task_no, "sheet_process", {"processIndex": 0, "quantity": 0.5}, actor_id="tester", actor_name="测试人")

        first = advance_workshop_task(task.task_no, "sheet_process", {"processIndex": 0, "quantity": 1, "note": "首件"}, actor_id="tester", actor_name="测试人")
        self.assertEqual(first.detail["sheetAxis"]["activeIndex"], 0)
        second = advance_workshop_task(task.task_no, "sheet_process", {"processIndex": 0, "quantity": 1}, actor_id="tester", actor_name="测试人")
        self.assertEqual(second.detail["sheetAxis"]["activeIndex"], 1)
        with self.assertRaisesRegex(Exception, "前道"):
            advance_workshop_task(task.task_no, "sheet_process", {"processIndex": 2, "quantity": 1}, actor_id="tester", actor_name="测试人")

        saved = second
        for index in range(1, 7):
            saved = advance_workshop_task(task.task_no, "sheet_process", {"processIndex": index, "quantity": 2}, actor_id="tester", actor_name="测试人")
        self.assertTrue(saved.detail["sheetAxis"]["handed"])
        self.assertEqual(len(saved.detail["sheetAxis"]["records"]), 8)
        with self.assertRaisesRegex(Exception, "完成移交"):
            advance_workshop_task(task.task_no, "sheet_process", {"processIndex": 6, "quantity": 1}, actor_id="tester", actor_name="测试人")
