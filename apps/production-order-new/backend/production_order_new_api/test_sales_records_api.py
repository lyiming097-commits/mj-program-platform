import copy
import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, connection, transaction
from django.http import JsonResponse
from django.test import RequestFactory, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from .api.crm_parity import crm_parity
from .models import (
    AppConfigurationRevision,
    AppBusinessRoleAssignment,
    AppPermissionRule,
    SalesExpenseAllocation,
    SalesExpenseRecord,
    SalesInvoiceAllocation,
    SalesInvoiceRecord,
    SalesOrderRecord,
    SalesPaymentAllocation,
    SalesPaymentRecord,
    SalesRecordAttachment,
    SalesShipmentLine,
    SalesShipmentRecord,
)
from .services.settings import contract_template_snapshot


class LocalSalesRecordsApiTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        AppBusinessRoleAssignment.objects.create(employee_id="user-1", role="handler")
        AppBusinessRoleAssignment.objects.create(employee_id="user-1", role="sales")
        self.enterContext(patch(
            "production_order_new_api.services.order_role_candidates.get_auth_organization_snapshot",
            return_value=([], [{"userId": "user-1", "name": "测试用户", "status": "active", "accountStatus": "enabled"}], 12),
        ))
        self.attachment_directory = TemporaryDirectory()
        self.settings_override = override_settings(
            LOCAL_SALES_RECORDS_ENABLED=True,
            FINANCE_ATTACHMENT_ROOT=Path(self.attachment_directory.name),
        )
        self.settings_override.enable()
        AppConfigurationRevision.objects.get_or_create(key="sales-record-cutover-ready")
        self.upstream_patcher = patch(
            "production_order_new_api.api.crm_parity.proxy_crm_parity_request",
        )
        self.upstream = self.upstream_patcher.start()
        self.sales_reference_patcher = patch(
            "production_order_new_api.api.sales_records.proxy_crm_parity_request",
            side_effect=self.default_sales_reference_response,
        )
        self.sales_reference = self.sales_reference_patcher.start()

    def tearDown(self):
        self.sales_reference_patcher.stop()
        self.upstream_patcher.stop()
        self.settings_override.disable()
        self.attachment_directory.cleanup()

    @staticmethod
    def default_sales_reference_response(resource, *_args, **_kwargs):
        if resource != "company-entities":
            raise AssertionError(f"unexpected CRM reference: {resource}")
        return {
            "body": json.dumps({
                "items": [
                    {
                        "id": "ENTITY-1",
                        "companyName": "迈杰教育",
                        "taxNumber": "9133",
                        "bankAccounts": [
                            {"bankName": "迈杰开户行", "bankAccount": "622200000002"},
                            {"bankName": "迈杰开户行", "bankAccount": "00000002", "bankCode": "010"},
                        ],
                    },
                    {
                        "id": "ENTITY-A",
                        "companyName": "主体A",
                        "taxNumber": "A-TAX",
                    },
                ],
            }, ensure_ascii=False).encode("utf-8"),
            "statusCode": 200,
        }

    def request(
        self,
        method,
        resource,
        payload=None,
        *,
        multipart=False,
        user_id="user-1",
        user_name="测试用户",
        actor_user_id=None,
        actor_name=None,
        is_proxy=False,
        can_use_system_admin=False,
    ):
        path = f"/api/production-order-new/crm-parity/{resource}"
        if multipart:
            request = self.factory.post(path, data=payload or {})
        elif method == "GET":
            request = self.factory.get(path, data=payload or {})
        elif method == "POST":
            request = self.factory.post(
                path,
                data=json.dumps(payload or {}, ensure_ascii=False),
                content_type="application/json",
            )
        elif method == "PUT":
            request = self.factory.put(
                path,
                data=json.dumps(payload or {}, ensure_ascii=False),
                content_type="application/json",
            )
        elif method == "DELETE":
            request = self.factory.delete(path)
        else:
            raise AssertionError(f"unsupported method: {method}")
        request.auth_user_id = user_id
        request.auth_user_name = user_name
        request.auth_actor_user_id = user_id if actor_user_id is None else actor_user_id
        request.auth_actor_name = user_name if actor_name is None else actor_name
        request.auth_is_proxy = is_proxy
        request.auth_can_use_system_admin = can_use_system_admin
        response = crm_parity(request, resource)
        self.upstream.assert_not_called()
        return response

    @staticmethod
    def payload(response):
        return json.loads(response.content.decode("utf-8"))

    @staticmethod
    def order_payload(*, order_no="SO-001", amount=100, quantity=10):
        return {
            "opportunityId": "",
            "projectName": "智慧教室项目",
            "customerId": "CUSTOMER-1",
            "customerName": "测试学校",
            "customerBusinessInfo": {
                "fullName": "测试学校有限公司",
                "taxNumber": "91330100CUSTOMER",
                "bankName": "测试银行",
                "bankAccount": "622200000001",
            },
            "ownerUserId": "user-1",
            "owner": "测试用户",
            "businessUserId": "user-1",
            "businessUserName": "测试商务",
            "contractNo": order_no,
            "contractType": "标准合同",
            "sellerName": "迈杰教育",
            "buyerName": "测试学校有限公司",
            "signingDate": "2026-09-01",
            "companyEntityId": "ENTITY-1",
            "companyBusinessInfo": {
                "id": "ENTITY-1",
                "companyName": "迈杰教育",
                "fullName": "杭州迈杰教育科技有限公司",
                "taxNumber": "9133",
                "bankName": "迈杰开户行",
                "bankAccount": "622200000002",
            },
            "contractAmount": amount,
            "productLines": [{
                "id": "LINE-1",
                "productId": "PRODUCT-1",
                "kingdeeCode": "P-001",
                "productName": "教师讲台",
                "specModel": "MJ-JT-01",
                "brandModel": "迈杰",
                "quantity": quantity,
                "unit": "台",
                "salePrice": amount / quantity,
                "taxRate": 13,
                "remark": "标准配置",
            }],
            "contractDetails": {
                "buyerType": "终端用户",
                "buyerSourceId": "CUSTOMER-1",
                "buyerBusinessInfo": {
                    "fullName": "测试学校有限公司",
                    "taxNumber": "91330100CUSTOMER",
                    "bankName": "测试银行",
                    "bankAccount": "622200000001",
                },
                "warrantyYears": 2,
                "amountUppercase": "人民币壹佰元整",
                "sectionOverrides": {},
                "payment": {"mode": "standard", "advancePercent": 30, "manualTerm": ""},
                "delivery": {
                    "date": "2026-09-30",
                    "standardLeadDays": 15,
                    "leadTimeText": "预付款到账后15天左右",
                    "address": "杭州市测试路1号；收货人：张三；电话：13800000000",
                    "packageRequirement": "按我方标准包装",
                    "transportRequirement": "专车运输",
                },
                "internal": {"reviewNote": "", "otherNote": ""},
            },
            "contractAttachment": [],
            "auxiliaryExpenses": [],
        }

    @staticmethod
    def split_product_row(*, row_id="SPLIT-1", source_id="LINE-1", product_name="讲台主机", quantity=10):
        return {
            "id": row_id,
            "sourceContractLineId": source_id,
            "productId": "SPLIT-PRODUCT-1",
            "kingdeeCode": "KD-SPLIT-001",
            "productName": product_name,
            "specModel": "MJ-SPLIT-01",
            "brandModel": "迈杰",
            "unit": "套",
            "perUnitQuantity": 1,
            "quantity": quantity,
            "remark": "拆单保留测试",
        }

    @staticmethod
    def project_info(**overrides):
        return {"version": 1, "orderType": "项目销售", "totalAmount": "80000.50", "projectTime": "2026-11",
                "customerId": "TERMINAL-1", "customerName": "项目终端学校", "dealerCustomerId": "DEALER-1",
                "dealerCustomerName": "合同经销商", "purchaseNeed": "改造智慧教室", "classroomCount": "5",
                "canParticipate": "设备家具", "cannotParticipate": "无", "participants": ["测试参与人"],
                "participantUserIds": ["participant-1"], "solutionOwnerUserId": "solution-1", "solutionOwnerName": "方案负责人",
                "integrationWorkTypes": ["工程", "设备"], "integrationEngineeringArea": "600.5",
                "integrationEquipmentClassrooms": "5", "expectedCompletionStartDate": "2026-12-01",
                "expectedCompletionEndDate": "2026-12-31", "deadlineMustFinish": False, **overrides}

    def test_final_project_snapshot_round_trips_and_survives_legacy_update(self):
        payload = self.order_payload()
        payload["contractDetails"]["projectInfo"] = self.project_info()
        response = self.create_legacy_order_response(payload)
        self.assertEqual(response.status_code, 201, self.payload(response))
        created = self.payload(response)["item"]
        info = created["contractDetails"]["projectInfo"]
        self.assertEqual(info["customerId"], "TERMINAL-1")
        self.assertEqual(created["customerId"], "CUSTOMER-1")
        self.assertEqual(created["projectTotalAmount"], 80000.5)
        self.assertEqual(info["deadlineMustFinish"], False)
        self.assertEqual(info["participantUserIds"], ["participant-1"])
        payload["contractDetails"].pop("projectInfo")
        payload["updatedAt"] = created["updatedAt"]
        response = self.request("PUT", f"contracts/{created['id']}", payload)
        self.assertEqual(response.status_code, 200, self.payload(response))
        reloaded = self.payload(self.request("GET", f"contracts/{created['id']}"))["item"]
        self.assertEqual(reloaded["contractDetails"]["projectInfo"], info)
        payload["contractDetails"]["projectInfo"] = {**info, "purchaseNeed": "完善后的采购需求"}
        payload["updatedAt"] = reloaded["updatedAt"]
        self.assertEqual(self.request("PUT", f"contracts/{created['id']}", payload).status_code, 200)
        stored = SalesOrderRecord.objects.get(pk=created["id"])
        self.assertEqual(stored.details["projectInfo"]["purchaseNeed"], "完善后的采购需求")

    def test_order_saves_without_removed_project_fields(self):
        removed = (
            "purchaseNeed", "classroomCount", "canParticipate", "cannotParticipate", "totalAmount",
            "integrationEngineeringArea", "integrationWiringClassrooms", "integrationEquipmentClassrooms",
            "integrationFurnitureClassrooms", "expectedCompletionStartDate", "expectedCompletionEndDate",
        )
        for order_type in ("产品销售", "项目销售"):
            for supplied in (False, True):
                with self.subTest(order_type=order_type, supplied=supplied):
                    info = self.project_info(orderType=order_type)
                    for key in removed:
                        if supplied:
                            info[key] = ""
                        else:
                            info.pop(key, None)
                    info.pop("integrationWorkTypes", None)
                    info.pop("deadlineMustFinish", None)
                    payload = self.order_payload(order_no=f"SO-REMOVED-{order_type}-{int(supplied)}")
                    payload["signingDate"] = ""
                    payload["contractDetails"]["projectInfo"] = info
                    response = self.create_legacy_order_response(payload)
                    self.assertEqual(response.status_code, 201, self.payload(response))
                    created = self.payload(response)["item"]
                    reloaded = self.payload(self.request("GET", f"contracts/{created['id']}"))["item"]
                    self.assertTrue(all(reloaded["contractDetails"]["projectInfo"][key] == "" for key in removed))

    def test_invalid_project_snapshot_is_rejected_without_partial_write(self):
        payload = self.order_payload()
        created = self.payload(self.create_legacy_order_response(payload))["item"]
        for invalid in (None, [], {}, self.project_info(customerId=""),
                        self.project_info(projectTime="2026-13"),
                        self.project_info(participants="伪造格式")):
            with self.subTest(value=invalid):
                payload["updatedAt"] = created["updatedAt"]
                payload["projectName"] = "不得部分保存"
                payload["contractDetails"]["projectInfo"] = invalid
                response = self.request("PUT", f"contracts/{created['id']}", payload)
                self.assertEqual(response.status_code, 400, self.payload(response))
                self.assertEqual(self.payload(response)["code"], "ORDER_PROJECT_INFO_INVALID")
                stored = SalesOrderRecord.objects.get(pk=created["id"])
                self.assertEqual(stored.project_name, "智慧教室项目")
                self.assertNotIn("projectInfo", stored.details)

        # These fields no longer appear in the contract-stage form, but legacy
        # snapshots may still carry them. Keep accepting and normalizing them
        # so an edit does not erase historical CRM information.
        payload["updatedAt"] = created["updatedAt"]
        payload["contractDetails"]["projectInfo"] = self.project_info(
            integrationWorkTypes=["设备"],
            integrationEngineeringArea="0",
            expectedCompletionStartDate="2026-12-01",
            expectedCompletionEndDate="2026-02-30",
            deadlineMustFinish="false",
        )
        response = self.request("PUT", f"contracts/{created['id']}", payload)
        self.assertEqual(response.status_code, 200, self.payload(response))
        info = self.payload(response)["item"]["contractDetails"]["projectInfo"]
        self.assertEqual(info["integrationWorkTypes"], ["设备"])
        self.assertEqual(info["integrationEngineeringArea"], "0")
        self.assertEqual(info["expectedCompletionStartDate"], "2026-12-01")
        self.assertEqual(info["expectedCompletionEndDate"], "2026-02-30")
        self.assertIsNone(info["deadlineMustFinish"])

    def test_fulfillment_text_survives_save_product_change_and_reload(self):
        payload = self.order_payload(order_no="SO-FULFILLMENT-TEXT")
        quality = "产品按确认参数验收。质保18个月，首年上门，之后寄修。"
        payment = "签约付20%，到货付50%，验收付25%，一年后付5%。"
        payload["contractDetails"].update({
            "sectionOverrides": {"section2": quality, "section5": "保留原单独约定。"},
            "payment": {"mode": "manual", "advancePercent": 30, "manualTerm": payment},
            "delivery": {"leadTimeText": "按书面通知分两批发货。", "address": "收货地点另附签章确认单。"},
        })
        created = self.create_legacy_order_response(payload)
        self.assertEqual(created.status_code, 201, self.payload(created))
        item = self.payload(created)["item"]
        payload["updatedAt"] = item["updatedAt"]
        payload["productLines"][0]["quantity"] = 20
        updated = self.request("PUT", f"contracts/{item['id']}", payload)
        self.assertEqual(updated.status_code, 200, self.payload(updated))
        details = self.payload(self.request("GET", f"contracts/{item['id']}"))["item"]["contractDetails"]
        self.assertEqual(details["sectionOverrides"]["section2"], quality)
        self.assertEqual(details["sectionOverrides"]["section5"], "保留原单独约定。")
        self.assertEqual(details["payment"]["manualTerm"], payment)
        self.assertEqual(details["payment"]["mode"], "manual")
        self.assertEqual(details["delivery"]["leadTimeText"], "按书面通知分两批发货。")

    def test_manual_contract_amount_survives_product_edits_and_reload(self):
        payload = self.order_payload(amount=1000)
        payload["contractDetails"]["contractAmountOverride"] = "850.50"
        response = self.create_legacy_order_response(payload)
        self.assertEqual(response.status_code, 201, self.payload(response))
        created = self.payload(response)["item"]
        self.assertEqual(created["contractAmount"], 850.50)
        self.assertEqual(created["contractDetails"]["amountUppercase"], "捌佰伍拾元伍角")
        stored = SalesOrderRecord.objects.get(pk=created["id"])
        self.assertEqual(stored.lines.get().amount, Decimal("1000.00"))
        payload["productLines"][0]["quantity"] = 20
        payload["contractDetails"].pop("contractAmountOverride")
        payload["updatedAt"] = created["updatedAt"]
        response = self.request("PUT", f"contracts/{stored.id}", payload)
        self.assertEqual(response.status_code, 200, self.payload(response))
        reloaded = self.payload(self.request("GET", f"contracts/{stored.id}"))["item"]
        self.assertEqual(reloaded["contractAmount"], 850.50)
        self.assertEqual(reloaded["ourAmount"], 850.50)
        self.assertEqual(reloaded["contractDetails"]["contractAmountOverride"], "850.50")
        stored.refresh_from_db()
        self.assertEqual(stored.lines.get().amount, Decimal("2000.00"))
        payload["updatedAt"] = reloaded["updatedAt"]
        payload["contractDetails"]["contractAmountOverride"] = "900"
        response = self.request("PUT", f"contracts/{stored.id}", payload)
        self.assertEqual(response.status_code, 200, self.payload(response))
        self.assertEqual(self.payload(response)["item"]["contractAmount"], 900)
        self.assertEqual(self.payload(self.request("GET", "contracts"))["capabilities"], {"manualContractAmount": True, "orderProjectInfo": True, "orderReviewVerification": True, "productCustomization": True})

    def test_manual_contract_amount_accepts_zero_and_rejects_invalid_values_atomically(self):
        for value in ("", " ", None, -1, "NaN", "Infinity", "1.234", "100000000000000", True, {}, []):
            with self.subTest(value=value):
                payload = self.order_payload()
                payload["contractDetails"]["contractAmountOverride"] = value
                response = self.create_legacy_order_response(payload)
                self.assertEqual(response.status_code, 400, self.payload(response))
                self.assertEqual(self.payload(response)["code"], "CONTRACT_AMOUNT_INVALID")
                self.assertEqual(SalesOrderRecord.objects.count(), 0)
        payload["contractDetails"]["contractAmountOverride"] = "0.00"
        response = self.create_legacy_order_response(payload)
        self.assertEqual(response.status_code, 201, self.payload(response))
        created = self.payload(response)["item"]
        self.assertEqual(created["contractAmount"], 0)
        self.assertEqual(created["contractDetails"]["amountUppercase"], "零元整")
        payload["contractDetails"]["contractAmountOverride"] = ""
        response = self.request("PUT", f"contracts/{created['id']}", payload)
        self.assertEqual(response.status_code, 400, self.payload(response))
        self.assertEqual(SalesOrderRecord.objects.get(pk=created["id"]).details["contractAmountOverride"], "0.00")

    def test_manual_amount_cannot_bypass_registered_contracts_lock_or_ownership(self):
        created = self.create_order()
        stored = SalesOrderRecord.objects.get(pk=created["id"])
        payload = {"contractDetails": {"contractAmountOverride": "50"}}
        response = self.request("PUT", f"contracts/{stored.id}", payload, user_id="another-user")
        self.assertEqual(response.status_code, 403, self.payload(response))
        stored.locked_at = timezone.now()
        stored.save()
        response = self.request("PUT", f"contracts/{stored.id}", payload)
        self.assertEqual(response.status_code, 409, self.payload(response))
        stored.contract_register_mode = True
        stored.save()
        response = self.request("PUT", f"contracts/{stored.id}", payload)
        self.assertEqual(response.status_code, 409, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "ORDER_REVIEW_LOCKED")
        # A historical ledger order that has not been reviewed still delegates
        # its amount to the linked contracts.
        stored.locked_at = None
        stored.save(update_fields=["locked_at"])
        response = self.request("PUT", f"contracts/{stored.id}", payload)
        self.assertEqual(response.status_code, 409, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "CONTRACT_AMOUNT_MANAGED")
        stored.refresh_from_db()
        self.assertEqual(stored.contract_amount, Decimal("100.00"))

    def test_manual_amount_cannot_fall_below_invoices_or_received_payments(self):
        for index, (kind, status) in enumerate((("invoice", "待开票"), ("invoice", "已开票"), ("payment", "已收款"))):
            with self.subTest(kind=kind, status=status):
                created = self.create_order(order_no=f"FLOOR-{index}", amount=1000)
                stored = SalesOrderRecord.objects.get(pk=created["id"])
                if kind == "invoice":
                    invoice = SalesInvoiceRecord.objects.create(status=status, total_amount=Decimal("800"))
                    SalesInvoiceAllocation.objects.create(order=stored, invoice=invoice, amount=Decimal("800"))
                else:
                    payment = SalesPaymentRecord.objects.create(status=status, total_amount=Decimal("800"))
                    SalesPaymentAllocation.objects.create(order=stored, payment=payment, amount=Decimal("800"))
                payload = {"contractDetails": {"contractAmountOverride": "799.99"}}
                response = self.request("PUT", f"contracts/{stored.id}", payload)
                self.assertEqual(response.status_code, 409, self.payload(response))
                self.assertEqual(self.payload(response)["code"], "CONTRACT_AMOUNT_IN_USE")
                stored.refresh_from_db()
                self.assertEqual(stored.contract_amount, Decimal("1000"))
                payload["contractDetails"]["contractAmountOverride"] = "800"
                response = self.request("PUT", f"contracts/{stored.id}", payload)
                self.assertEqual(response.status_code, 200, self.payload(response))

    def test_order_uses_selected_directory_bank_and_preserves_history(self):
        payload = self.order_payload()
        info = payload["companyBusinessInfo"]
        info.update(bankAccount="00000002", bankCode="incorrect")
        saved = self.create_legacy_order_response(payload)
        self.assertEqual(saved.status_code, 201, self.payload(saved))
        order = self.payload(saved)["item"]
        path = f"contracts/{order['id']}"
        stored = self.payload(self.request("GET", path))["item"]["contractDetails"]["sellerBusinessInfo"]
        self.assertEqual((stored["bankAccount"], stored["bankCode"]), ("00000002", "010"))
        self.assertNotIn("bankAccounts", stored)
        payload["updatedAt"] = order["updatedAt"]
        info["bankName"] = "手输开户行"
        rejected = self.request("PUT", path, payload)
        self.assertEqual(self.payload(rejected)["code"], "ORDER_BANK_ACCOUNT_INVALID")
        info["bankName"] = stored["bankName"]
        self.sales_reference.side_effect = AssertionError("unchanged historical account should not need lookup")
        self.assertEqual(self.request("PUT", path, payload).status_code, 200)

    def create_legacy_order_response(self, payload):
        """Seed pre-existing imported metadata for unrelated compatibility tests.

        These compatibility cases start with a historical order, not a new
        application. New-order creation is covered by the stage workflow tests.
        """
        review = copy.deepcopy(payload)
        contract_no = review.pop("contractNo", "")
        contract_type = review.pop("contractType", "标准合同")
        review.pop("contractAttachment", None)
        review.pop("attachments", None)
        review.pop("splitProductLines", None)
        details = review.get("contractDetails", {})
        for key in ("contractNo", "attachments", "splitProductLines"):
            details.pop(key, None)
        with transaction.atomic():
            historical = SalesOrderRecord.objects.create(
                owner_user_id="user-1", created_by_id="user-1", created_by_name="测试用户",
            )
            response = self.request("PUT", f"contracts/{historical.pk}", review)
            if response.status_code != 200:
                transaction.set_rollback(True)
                return response
            SalesOrderRecord.objects.filter(pk=historical.pk).update(order_no=str(contract_no or "").strip(), contract_type=contract_type)
            refreshed = self.payload(self.request("GET", f"contracts/{historical.pk}"))
            return JsonResponse(refreshed, status=201)

    def verified_order_fixture(self, item):
        """The unit under test starts after an already persisted review lock."""
        SalesOrderRecord.objects.filter(pk=item["id"], locked_at__isnull=True).update(
            locked_at=timezone.now(), locked_by_id="user-1", locked_by_name="测试用户",
        )
        return self.payload(self.request("GET", f"contracts/{item['id']}"))["item"]

    def create_order(self, **overrides):
        payload = self.order_payload(**overrides)
        response = self.create_legacy_order_response(payload)
        self.assertEqual(response.status_code, 201, self.payload(response))
        return self.payload(response)["item"]

    def save_split_rows(self, order, rows):
        order = self.verified_order_fixture(order)
        response = self.request("PUT", f"contracts/{order['id']}", {
            "action": "save_split_products",
            "splitProductLines": rows,
            "updatedAt": order["updatedAt"],
        })
        self.assertEqual(response.status_code, 200, self.payload(response))
        return self.payload(response)["item"]

    def lock_order(self, order, *, amount=100, quantity=10):
        order = self.payload(self.request("GET", f"contracts/{order['id']}"))["item"]
        if order["contractLocked"]:
            return order
        payload = self.order_payload(
            order_no=order["contractNo"],
            amount=amount,
            quantity=quantity,
        )
        payload["bindOpportunity"] = bool(payload.get("opportunityId"))
        payload["contractDetails"]["projectInfo"] = self.project_info(customerId="CUSTOMER-1")
        payload.update({
            "action": "lock_contract",
            "updatedAt": order["updatedAt"],
        })
        response = self.request("PUT", f"contracts/{order['id']}", payload)
        self.assertEqual(response.status_code, 200, self.payload(response))
        return self.payload(response)["item"]

    def create_contract_line_shipment(self, order, *, quantity):
        stored_order = SalesOrderRecord.objects.get(pk=order["id"])
        source_line = stored_order.lines.get(crm_product_line_id="LINE-1")
        shipment = SalesShipmentRecord.objects.create(
            order=stored_order,
            shipment_date=date(2026, 9, 3),
            created_by_id="legacy-user",
            created_by_name="历史用户",
        )
        SalesShipmentLine.objects.create(
            shipment=shipment,
            crm_product_line_id="LINE-1",
            crm_product_id=source_line.crm_product_id,
            source_contract_line_id=source_line.crm_product_line_id,
            kingdee_code=source_line.kingdee_code,
            product_name=source_line.product_name,
            specification=source_line.specification,
            brand_model=source_line.brand_model,
            unit=source_line.unit,
            order_quantity_snapshot=source_line.quantity,
            shipped_quantity=Decimal(str(quantity)),
        )
        return shipment

    def test_order_crud_uses_local_database_and_preserves_master_snapshots(self):
        created = self.create_order()
        order_id = created["id"]
        self.assertEqual(created["contractNo"], "SO-001")
        self.assertEqual(created["companyEntityId"], "ENTITY-1")
        self.assertEqual(created["productCount"], 1)

        detail = self.request("GET", f"contracts/{order_id}")
        self.assertEqual(detail.status_code, 200)
        current = self.payload(detail)["item"]
        update_payload = self.order_payload()
        update_payload.update({
            "projectName": "智慧教室二期",
            "updatedAt": current["updatedAt"],
        })
        updated = self.request("PUT", f"contracts/{order_id}", update_payload)
        self.assertEqual(updated.status_code, 200, self.payload(updated))
        self.assertEqual(self.payload(updated)["item"]["name"], "智慧教室二期")

        order = SalesOrderRecord.objects.get(pk=order_id)
        self.assertEqual(order.crm_company_entity_snapshot["taxNumber"], "9133")
        line = order.lines.get()
        self.assertEqual(line.crm_product_id, "PRODUCT-1")
        self.assertEqual(line.kingdee_code, "P-001")
        self.assertEqual(line.product_name, "教师讲台")
        self.assertEqual(line.unit_price, 10)
        self.assertEqual(line.amount, 100)
        self.assertEqual(line.other_note, "标准配置")

        deleted = self.request("DELETE", f"contracts/{order_id}")
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(self.request("GET", f"contracts/{order_id}").status_code, 404)

    def test_product_customization_round_trip_and_older_client_update(self):
        payload = self.order_payload(order_no="SO-CUSTOMIZATION")
        payload["productLines"][0]["customizationType"] = "custom"
        created = self.create_legacy_order_response(payload)
        self.assertEqual(created.status_code, 201, self.payload(created))
        item = self.payload(created)["item"]
        resource = f"contracts/{item['id']}"
        order = SalesOrderRecord.objects.get(pk=item["id"])
        self.assertEqual(order.lines.get().customization_type, "custom")
        self.assertEqual(item["contractDetails"]["productLines"][0]["customizationType"], "custom")
        self.assertTrue(item["capabilities"]["productCustomization"])

        # An older client can still edit the same row without erasing its type.
        payload["productLines"][0].pop("customizationType")
        payload["productLines"][0]["remark"] = "仅修改备注"
        response = self.request("PUT", resource, payload)
        self.assertEqual(response.status_code, 200, self.payload(response))
        self.assertEqual(order.lines.get().customization_type, "custom")

        payload["productLines"][0]["customizationType"] = "standard"
        response = self.request("PUT", resource, payload)
        self.assertEqual(response.status_code, 200, self.payload(response))
        loaded = self.payload(self.request("GET", resource))["item"]
        self.assertEqual(loaded["contractDetails"]["productLines"][0]["customizationType"], "standard")
        self.assertEqual(order.lines.get().customization_type, "standard")

    def test_product_customization_defaults_and_rejects_invalid_values_atomically(self):
        created = self.create_legacy_order_response(self.order_payload(order_no="SO-CUSTOM-DEFAULT"))
        self.assertEqual(created.status_code, 201, self.payload(created))
        item = self.payload(created)["item"]
        self.assertEqual(item["contractDetails"]["productLines"][0]["customizationType"], "standard")
        order = SalesOrderRecord.objects.get(pk=item["id"])
        original_id = order.lines.get().id
        for value in ("", "定制", "invalid", None, True, [], {}):
            with self.subTest(value=value):
                payload = self.order_payload(order_no="SO-CUSTOM-DEFAULT")
                payload["productLines"][0]["customizationType"] = value
                response = self.request("PUT", f"contracts/{item['id']}", payload)
                self.assertEqual(response.status_code, 400, self.payload(response))
                self.assertEqual(self.payload(response)["code"], "PRODUCT_CUSTOMIZATION_INVALID")
                self.assertEqual(order.lines.get().id, original_id)
                self.assertEqual(order.lines.get().customization_type, "standard")
        with self.assertRaises(IntegrityError), transaction.atomic():
            order.lines.update(customization_type="invalid")

    def test_order_payload_is_canonical_across_post_database_get_put_and_get(self):
        payload = self.order_payload(order_no="SO-CANONICAL", amount=2469, quantity=3)
        payload.update({
            "projectName": "经销商甲方订单",
            "buyerName": "杭州渠道合作伙伴有限公司",
            "contractAmount": 999999,
        })
        payload["productLines"][0].update({
            "salePrice": 823,
            "amount": 1,
            "productCode": "DUPLICATE-PRODUCT-CODE",
            "description": "与备注重复的旧说明",
            "factoryPrice": 500,
            "costPrice": 450,
            "productType": "标准产品",
            "volume": 10,
            "weight": 20,
            "transportKmPrice": 4.5,
            "standardLeadDays": 99,
            "custom": {"color": "旧定制颜色", "confirmed": True},
        })
        payload["contractDetails"] = {
            "buyerType": "经销商",
            "buyerSourceId": "DEALER-001",
            "buyerBusinessInfo": {
                "fullName": "杭州渠道合作伙伴有限公司",
                "taxNumber": "91330100DEALER",
                "bankName": "渠道开户行",
                "bankAccount": "622200000003",
            },
            "warrantyYears": 3,
            "amountUppercase": "错误的大写金额",
            "sectionOverrides": {
                "section4": "双方另行确认交付时间。",
                "unknownSection": "不应落库",
            },
            "payment": {
                "mode": "standard",
                "advancePercent": 30,
                "manualTerm": "",
                "advanceAmount": 740.7,
                "beforeShipmentAmount": 1728.3,
            },
            "delivery": {
                "date": "2026-10-01",
                "standardLeadDays": 20,
                "leadTimeText": "预付款到账后20天左右",
                "address": "杭州市渠道路1号；收货人：李四；电话：13900000000",
                "packageRequirement": "防潮包装",
                "transportRequirement": "禁止倒置",
                "consignee": "旧收货人",
                "phone": "13800000000",
                "logisticsMethod": "旧物流方式",
            },
            "internal": {
                "reviewNote": "内部补充说明",
                "otherNote": "其他说明",
                "grossProfit": 999,
                "grossMargin": 0.4,
            },
            "contractNo": "重复合同编号",
            "buyerName": "重复甲方名称",
            "sellerBusinessInfo": {"fullName": "重复乙方信息"},
            "productLines": [{"id": "重复产品"}],
            "attachments": [{"id": "重复附件"}],
            "splitProductLines": [{"id": "重复拆单"}],
            "amountUppercaseReviewed": True,
            "templateMode": "modified",
            "templateSnapshot": {
                "sectionTemplates": {"section6": "浏览器不能指定新订单模板快照"},
            },
            "finance": {"invoices": [{"id": "重复开票"}]},
            "warrantyStatus": "有",
            "clauses": {"forceMajeure": "重复合同正文"},
        }
        expected_details = {
            "buyerType": "经销商",
            "buyerSourceId": "DEALER-001",
            "buyerBusinessInfo": payload["contractDetails"]["buyerBusinessInfo"],
            "warrantyStatus": "有",
            "warrantyYears": 3,
            "amountUppercase": "贰仟肆佰陆拾玖元整",
            "templateSnapshot": contract_template_snapshot(),
            "sectionOverrides": {"section4": "双方另行确认交付时间。"},
            "payment": {"mode": "standard", "advancePercent": 30, "manualTerm": ""},
            "delivery": {
                key: payload["contractDetails"]["delivery"][key]
                for key in (
                    "date",
                    "standardLeadDays",
                    "leadTimeText",
                    "address",
                    "packageRequirement",
                    "transportRequirement",
                )
            },
            "internal": {"reviewNote": "内部补充说明", "otherNote": "其他说明"},
        }

        created_response = self.create_legacy_order_response(payload)
        self.assertEqual(created_response.status_code, 201, self.payload(created_response))
        created = self.payload(created_response)["item"]
        order_id = created["id"]
        self.assertEqual(created["contractAmount"], 2469.0)
        self.assertEqual(created["ourAmount"], 2469.0)
        self.assertEqual(created["contractDetails"]["amountUppercase"], "贰仟肆佰陆拾玖元整")
        self.assertEqual(created["contractDetails"]["productLines"][0]["amount"], 2469.0)
        stored = SalesOrderRecord.objects.get(pk=order_id)
        self.assertEqual(stored.details, expected_details)
        self.assertEqual(stored.buyer_name, "杭州渠道合作伙伴有限公司")
        line = stored.lines.get()
        self.assertEqual(line.kingdee_code, "P-001")
        self.assertEqual(line.product_name, "教师讲台")
        self.assertEqual(line.specification, "MJ-JT-01")
        self.assertEqual(line.brand_model, "迈杰")
        self.assertEqual(line.quantity, Decimal("3.000"))
        self.assertEqual(line.unit_price, Decimal("823.00"))
        self.assertEqual(line.amount, Decimal("2469.00"))
        self.assertEqual(line.other_note, "标准配置")

        removed_order_fields = {
            "order_source", "assigned_people_snapshot", "contract_stage", "workflow_stage",
            "status", "signing_company", "project_total_amount", "crm_contract_id",
            "crm_contract_snapshot", "external_updated_at", "version",
        }
        removed_line_fields = {
            "crm_product_snapshot", "cost_price", "standard_lead_days", "internal_note",
            "extra", "created_at", "updated_at",
        }
        self.assertTrue(removed_order_fields.isdisjoint({field.name for field in SalesOrderRecord._meta.fields}))
        self.assertTrue(removed_line_fields.isdisjoint({field.name for field in line._meta.fields}))

        first_get_response = self.request("GET", f"contracts/{order_id}")
        self.assertEqual(first_get_response.status_code, 200, self.payload(first_get_response))
        first_get = self.payload(first_get_response)["item"]
        self.assertEqual(first_get["contractDetails"]["buyerType"], "经销商")
        self.assertEqual(first_get["contractDetails"]["buyerSourceId"], "DEALER-001")
        self.assertEqual(first_get["contractDetails"]["buyerBusinessInfo"], expected_details["buyerBusinessInfo"])
        self.assertEqual(first_get["contractDetails"]["productLines"][0]["kingdeeCode"], "P-001")
        self.assertEqual(first_get["contractDetails"]["contractNo"], "SO-CANONICAL")
        self.assertEqual(first_get["contractAmount"], 2469.0)
        self.assertEqual(first_get["contractDetails"]["amountUppercase"], "贰仟肆佰陆拾玖元整")
        self.assertEqual(first_get["contractDetails"]["productLines"][0]["amount"], 2469.0)

        updated_payload = self.order_payload(order_no="SO-CANONICAL", amount=3600, quantity=4)
        updated_payload.update({
            "projectName": "终端客户订单更新",
            "contractAmount": 888888,
            "updatedAt": first_get["updatedAt"],
        })
        updated_payload["productLines"][0].update({"salePrice": 900, "quantity": 4, "amount": 2})
        updated_payload["contractDetails"].update({
            "warrantyStatus": "无",
            "warrantyYears": "",
            "amountUppercase": "另一个错误的大写金额",
            "sectionOverrides": {"section3": "按手工约定付款。"},
            "payment": {"mode": "manual", "advancePercent": 0, "manualTerm": "验收后一次性付款"},
            "internal": {"reviewNote": "更新后的内部说明", "otherNote": "更新后的其他说明"},
            "clauses": {"other": "仍不应落库"},
            "templateSnapshot": {
                "sectionTemplates": {"section6": "浏览器不能覆盖已有模板快照"},
            },
            "finance": {"payments": [{"id": "仍不应落库"}]},
        })

        updated_response = self.request("PUT", f"contracts/{order_id}", updated_payload)
        self.assertEqual(updated_response.status_code, 200, self.payload(updated_response))
        updated = self.payload(updated_response)["item"]
        self.assertEqual(updated["name"], "终端客户订单更新")
        self.assertEqual(updated["contractAmount"], 3600.0)
        self.assertEqual(updated["ourAmount"], 3600.0)
        self.assertEqual(updated["contractDetails"]["amountUppercase"], "叁仟陆佰元整")
        self.assertEqual(updated["contractDetails"]["productLines"][0]["amount"], 3600.0)
        stored.refresh_from_db()
        expected_updated_details = {
            key: updated_payload["contractDetails"][key]
            for key in (
                "buyerType",
                "buyerSourceId",
                "buyerBusinessInfo",
                "warrantyStatus",
                "warrantyYears",
                "amountUppercase",
                "sectionOverrides",
                "payment",
                "delivery",
                "internal",
            )
        }
        expected_updated_details["amountUppercase"] = "叁仟陆佰元整"
        expected_updated_details["templateSnapshot"] = expected_details["templateSnapshot"]
        self.assertEqual(stored.details, expected_updated_details)
        self.assertNotIn("clauses", stored.details)
        self.assertNotIn("finance", stored.details)
        self.assertNotIn("productLines", stored.details)
        self.assertNotIn("attachments", stored.details)
        self.assertEqual(stored.lines.get().quantity, Decimal("4.000"))
        self.assertEqual(stored.lines.get().amount, Decimal("3600.00"))

        second_get_response = self.request("GET", f"contracts/{order_id}")
        self.assertEqual(second_get_response.status_code, 200, self.payload(second_get_response))
        second_get = self.payload(second_get_response)["item"]
        self.assertEqual(second_get["name"], "终端客户订单更新")
        self.assertEqual(second_get["contractAmount"], 3600.0)
        self.assertEqual(second_get["ourAmount"], 3600.0)
        self.assertEqual(second_get["contractDetails"]["amountUppercase"], "叁仟陆佰元整")
        self.assertEqual(second_get["contractDetails"]["productLines"][0]["amount"], 3600.0)
        self.assertEqual(second_get["contractDetails"]["warrantyStatus"], "无")
        self.assertEqual(second_get["contractDetails"]["warrantyYears"], "")
        self.assertEqual(second_get["contractDetails"]["payment"]["mode"], "manual")
        self.assertEqual(second_get["contractDetails"]["internal"]["reviewNote"], "更新后的内部说明")

    def test_warranty_status_and_years_are_canonical(self):
        inferred_payload = self.order_payload(order_no="SO-WARRANTY-INFERRED")
        self.assertNotIn("warrantyStatus", inferred_payload["contractDetails"])
        inferred_response = self.create_legacy_order_response(inferred_payload)
        self.assertEqual(inferred_response.status_code, 201, self.payload(inferred_response))
        inferred = self.payload(inferred_response)["item"]["contractDetails"]
        self.assertEqual(inferred["warrantyStatus"], "有")
        self.assertEqual(inferred["warrantyYears"], 2)

        payload = self.order_payload(order_no="SO-WARRANTY-YES")
        payload["contractDetails"].update({"warrantyStatus": "有", "warrantyYears": "12"})

        created_response = self.create_legacy_order_response(payload)

        self.assertEqual(created_response.status_code, 201, self.payload(created_response))
        created = self.payload(created_response)["item"]
        self.assertEqual(created["contractDetails"]["warrantyStatus"], "有")
        self.assertEqual(created["contractDetails"]["warrantyYears"], 12)
        stored = SalesOrderRecord.objects.get(pk=created["id"])
        self.assertEqual(stored.details["warrantyStatus"], "有")
        self.assertEqual(stored.details["warrantyYears"], 12)

        no_warranty_payload = self.order_payload(order_no="SO-WARRANTY-NO")
        no_warranty_payload["contractDetails"].update({
            "warrantyStatus": "无",
            "warrantyYears": 20,
        })
        no_warranty_response = self.create_legacy_order_response(no_warranty_payload)
        self.assertEqual(no_warranty_response.status_code, 201, self.payload(no_warranty_response))
        no_warranty = self.payload(no_warranty_response)["item"]
        self.assertEqual(no_warranty["contractDetails"]["warrantyStatus"], "无")
        self.assertEqual(no_warranty["contractDetails"]["warrantyYears"], "")

    def test_get_infers_warranty_status_for_legacy_details(self):
        created = self.create_order(order_no="SO-WARRANTY-LEGACY")
        stored = SalesOrderRecord.objects.get(pk=created["id"])

        legacy_details = dict(stored.details)
        legacy_details.pop("warrantyStatus", None)
        legacy_details["warrantyYears"] = "6"
        stored.details = legacy_details
        stored.save(update_fields=["details"])
        with_years_response = self.request("GET", f"contracts/{created['id']}")
        self.assertEqual(with_years_response.status_code, 200, self.payload(with_years_response))
        with_years = self.payload(with_years_response)["item"]["contractDetails"]
        self.assertEqual(with_years["warrantyStatus"], "有")
        self.assertEqual(with_years["warrantyYears"], 6)

        legacy_details.pop("warrantyYears", None)
        stored.details = legacy_details
        stored.save(update_fields=["details"])
        without_years_response = self.request("GET", f"contracts/{created['id']}")
        self.assertEqual(without_years_response.status_code, 200, self.payload(without_years_response))
        without_years = self.payload(without_years_response)["item"]["contractDetails"]
        self.assertEqual(without_years["warrantyStatus"], "无")
        self.assertEqual(without_years["warrantyYears"], "")

        legacy_details.update({"warrantyStatus": "有", "warrantyYears": "异常年限"})
        stored.details = legacy_details
        stored.save(update_fields=["details"])
        malformed_response = self.request("GET", f"contracts/{created['id']}")
        self.assertEqual(malformed_response.status_code, 200, self.payload(malformed_response))
        malformed = self.payload(malformed_response)["item"]["contractDetails"]
        self.assertEqual(malformed["warrantyStatus"], "无")
        self.assertEqual(malformed["warrantyYears"], "")

    def test_warranty_validation_rejects_invalid_status_and_years(self):
        invalid_status_payload = self.order_payload(order_no="SO-WARRANTY-STATUS-INVALID")
        invalid_status_payload["contractDetails"].update({
            "warrantyStatus": "未知",
            "warrantyYears": 2,
        })
        invalid_status_response = self.create_legacy_order_response(invalid_status_payload)
        self.assertEqual(invalid_status_response.status_code, 400, self.payload(invalid_status_response))
        self.assertEqual(self.payload(invalid_status_response)["code"], "WARRANTY_STATUS_INVALID")
        self.assertEqual(self.payload(invalid_status_response)["error"], "是否质保只能选择“有”或“无”")

        for index, warranty_years in enumerate(("", 0, 101, 1.5, "两年"), start=1):
            with self.subTest(warranty_years=warranty_years):
                payload = self.order_payload(order_no=f"SO-WARRANTY-YEARS-{index}")
                payload["contractDetails"].update({
                    "warrantyStatus": "有",
                    "warrantyYears": warranty_years,
                })
                response = self.create_legacy_order_response(payload)
                self.assertEqual(response.status_code, 400, self.payload(response))
                self.assertEqual(self.payload(response)["code"], "WARRANTY_YEARS_INVALID")
                self.assertEqual(
                    self.payload(response)["error"],
                    "有质保时质保年限必须是1至100的整数",
                )

    def test_create_order_before_contract_entry_allows_blank_number(self):
        for contract_no in ("", " \t ", None):
            with self.subTest(contract_no=contract_no):
                response = self.create_legacy_order_response(self.order_payload(order_no=contract_no))
                self.assertEqual(response.status_code, 201, self.payload(response))
                self.assertEqual(self.payload(response)["item"]["contractNo"], "")
        payload = self.order_payload()
        payload.pop("contractNo")
        response = self.create_legacy_order_response(payload)
        self.assertEqual(response.status_code, 201, self.payload(response))
        self.assertEqual(SalesOrderRecord.objects.count(), 4)

    def test_unreviewed_order_rejects_clearing_existing_contract_number(self):
        created = self.create_order(order_no="SO-REQUIRED")
        for field_source in ("top-level", "contract-details"):
            with self.subTest(field_source=field_source):
                payload = self.order_payload(order_no=" ")
                payload["updatedAt"] = created["updatedAt"]
                if field_source == "contract-details":
                    payload.pop("contractNo")
                    payload["contractDetails"]["contractNo"] = ""
                response = self.request("PUT", f"contracts/{created['id']}", payload)
                self.assertEqual(response.status_code, 400, self.payload(response))
                self.assertEqual(self.payload(response)["code"], "ORDER_NUMBER_REQUIRED")
                stored = SalesOrderRecord.objects.get(pk=created["id"])
                self.assertEqual(stored.order_no, "SO-REQUIRED")
        refreshed = self.payload(self.request("GET", f"contracts/{created['id']}"))["item"]
        self.assertEqual(refreshed["contractNo"], "SO-REQUIRED")
        self.assertEqual(refreshed["updatedAt"], created["updatedAt"])

    def test_order_can_lock_before_contract_entry(self):
        created = self.create_order(order_no="")
        locked = self.lock_order(created)
        self.assertEqual(locked["contractNo"], "")
        stored = SalesOrderRecord.objects.get(pk=created["id"])
        self.assertIsNotNone(stored.locked_at)

    def test_order_collection_supports_composed_per_field_filters_before_paging(self):
        target_payload = self.order_payload(order_no="SO-FILTER-TARGET")
        second_line = dict(target_payload["productLines"][0])
        second_line.update({
            "id": "LINE-2",
            "productId": "PRODUCT-2",
            "productName": "控制面板",
            "kingdeeCode": "P-002",
        })
        target_payload["productLines"].append(second_line)
        target_response = self.create_legacy_order_response(target_payload)
        self.assertEqual(target_response.status_code, 201, self.payload(target_response))
        target = self.payload(target_response)["item"]
        self.create_order(order_no="SO-FILTER-OTHER")
        target_order = SalesOrderRecord.objects.get(pk=target["id"])
        target_order.project_name = "城西智慧教室项目"
        target_order.customer_name = "城西实验学校"
        target_order.buyer_name = "城西实验学校有限公司"
        target_order.crm_opportunity_snapshot = {
            "dealerCustomerName": "华东渠道客户",
        }
        target_order.contract_type = "非标合同"
        target_order.seller_name = "宝诺智能科技"
        target_order.signing_date = date(2026, 9, 6)
        target_order.owner_user_id = "owner-filter-01"
        target_order.owner_name = "筛选负责人甲"
        target_order.business_user_id = "business-filter-01"
        target_order.business_user_name = "筛选商务甲"
        target_order.contract_amount = Decimal("321.45")
        target_order.save(update_fields=[
            "project_name",
            "customer_name",
            "buyer_name",
            "crm_opportunity_snapshot",
            "contract_type",
            "seller_name",
            "signing_date",
            "owner_user_id",
            "owner_name",
            "business_user_id",
            "business_user_name",
            "contract_amount",
            "updated_at",
        ])

        def filtered(**query):
            response = self.request("GET", "contracts", query)
            self.assertEqual(response.status_code, 200, self.payload(response))
            return self.payload(response)

        for query in (
            {"projectName": "城西智慧"},
            {"buyerName": "城西实验"},
            {"contractNo": "FILTER-TARGET"},
            {"contractType": "非标"},
            {"sellerName": "智能科技"},
            {"signingDate": "09-06"},
            {"contractAmount": "321.45"},
            {"productCount": "2"},
            {"owner": "负责人甲"},
            {"owner": "owner-filter"},
            {"businessUser": "商务甲"},
            {"businessUser": "business-filter"},
        ):
            result = filtered(**query)
            self.assertEqual(result["total"], 1, query)
            self.assertEqual(result["items"][0]["id"], target["id"], query)

        composed = filtered(
            projectName="城西智慧",
            buyerName="城西实验",
            contractNo="TARGET",
            contractType="非标合同",
            sellerName="宝诺",
            signingDate="2026-09",
            contractAmount="321.45",
            productCount="2",
            owner="筛选负责",
            businessUser="筛选商务",
            page=1,
            pageSize=1,
        )
        self.assertEqual(composed["total"], 1)
        self.assertEqual(len(composed["items"]), 1)
        self.assertEqual(composed["items"][0]["id"], target["id"])
        self.assertEqual(composed["items"][0]["buyerName"], "城西实验学校有限公司")
        self.assertNotIn("customerName", composed["items"][0])
        self.assertNotIn("dealerCustomerName", composed["items"][0])

        keyword_result = filtered(q="城西实验学校有限公司")
        self.assertEqual(keyword_result["total"], 1)
        self.assertEqual(keyword_result["items"][0]["id"], target["id"])

        for invalid_query in (
            {"contractAmount": "金额错误"},
            {"productCount": "2.5"},
        ):
            invalid = self.request("GET", "contracts", invalid_query)
            self.assertEqual(invalid.status_code, 400, invalid_query)
            self.assertEqual(self.payload(invalid)["code"], "INVALID_FILTER")

    def test_order_collection_clamps_an_out_of_range_page(self):
        first = self.create_order(order_no="SO-PAGE-FIRST")
        second = self.create_order(order_no="SO-PAGE-SECOND")

        response = self.request("GET", "contracts", {"page": 999, "pageSize": 1})

        self.assertEqual(response.status_code, 200, self.payload(response))
        payload = self.payload(response)
        self.assertEqual(payload["total"], 2)
        self.assertEqual(payload["totalPages"], 2)
        self.assertEqual(payload["page"], 2)
        self.assertEqual(len(payload["items"]), 1)
        self.assertIn(payload["items"][0]["id"], {first["id"], second["id"]})

    def test_unreviewed_order_saves_normalized_split_rows(self):
        created = self.create_order()
        split_row = self.split_product_row()

        response = self.request("PUT", f"contracts/{created['id']}", {
            "action": "save_split_products",
            "splitProductLines": [split_row],
            "updatedAt": created["updatedAt"],
        })

        self.assertEqual(response.status_code, 200, self.payload(response))
        item = self.payload(response)["item"]
        self.assertFalse(item["contractLocked"])
        self.assertEqual(item["splitProductLines"][0]["sourceGroup"], "contract")
        self.assertEqual(
            item["splitProductLines"][0]["sourceContractLineSnapshot"]["productName"],
            "教师讲台",
        )
        stored = SalesOrderRecord.objects.get(pk=created["id"])
        self.assertEqual(stored.split_product_lines, item["splitProductLines"])
        self.assertNotIn("splitProductLines", stored.details)

    def test_split_lock_materializes_fallback_and_preserves_review_lock(self):
        created = self.verified_order_fixture(self.create_order())

        response = self.request("PUT", f"contracts/{created['id']}", {
            "action": "lock_split_products",
            "updatedAt": created["updatedAt"],
        })

        self.assertEqual(response.status_code, 200, self.payload(response))
        item = self.payload(response)["item"]
        self.assertTrue(item["splitLocked"])
        self.assertTrue(item["splitLockedAt"])
        self.assertEqual(item["splitLockedBy"], "user-1")
        self.assertEqual(item["splitLockedByName"], "测试用户")
        self.assertTrue(item["contractLocked"])
        self.assertEqual(item["contractLockedAt"], created["contractLockedAt"])
        self.assertEqual(item["contractLockedBy"], created["contractLockedBy"])
        self.assertEqual(item["contractLockedByName"], created["contractLockedByName"])
        self.assertEqual(len(item["splitProductLines"]), 1)
        fallback = item["splitProductLines"][0]
        self.assertTrue(fallback["isContractFallback"])
        self.assertEqual(fallback["id"], "contract-fallback-LINE-1")
        self.assertEqual(fallback["sourceContractLineId"], "LINE-1")
        self.assertEqual(fallback["sourceGroup"], "contract")
        self.assertEqual(fallback["sourceContractLineSnapshot"]["productName"], "教师讲台")
        self.assertEqual(fallback["productId"], "PRODUCT-1")
        self.assertEqual(fallback["kingdeeCode"], "P-001")
        self.assertEqual(fallback["productName"], "教师讲台")
        self.assertEqual(fallback["perUnitQuantity"], 1)
        self.assertEqual(fallback["quantity"], 10)
        stored = SalesOrderRecord.objects.get(pk=created["id"])
        self.assertIsNotNone(stored.locked_at)
        self.assertEqual(stored.locked_by_id, "user-1")
        self.assertEqual(stored.locked_by_name, "测试用户")
        self.assertIsNotNone(stored.split_locked_at)
        self.assertEqual(stored.split_locked_by_id, "user-1")
        self.assertEqual(stored.split_locked_by_name, "测试用户")
        self.assertEqual(stored.split_product_lines, item["splitProductLines"])
        self.assertNotIn("splitProductLines", stored.details)

        AppPermissionRule.objects.create(
            permission=AppPermissionRule.PERMISSION_ADMIN,
            scope_type=AppPermissionRule.SCOPE_EMPLOYEE,
            target_id="user-1",
            target_name="测试用户",
        )
        unlock_response = self.request("PUT", f"contracts/{created['id']}", {
            "action": "unlock_split_products",
            "updatedAt": item["updatedAt"],
        })
        self.assertEqual(unlock_response.status_code, 200, self.payload(unlock_response))
        unlocked = self.payload(unlock_response)["item"]
        self.assertFalse(unlocked["splitLocked"])
        self.assertEqual(unlocked["splitProductLines"], [])
        stored.refresh_from_db()
        self.assertEqual(stored.split_product_lines, [])
        self.assertNotIn("splitProductLines", stored.details)

    def test_split_lock_preserves_explicit_rows_and_materializes_only_unsplit_contract_products(self):
        payload = self.order_payload(order_no="SO-MIXED-SPLIT")
        second_product = dict(payload["productLines"][0])
        second_product.update({
            "id": "LINE-2",
            "productId": "PRODUCT-2",
            "productName": "控制面板",
            "kingdeeCode": "P-002",
            "quantity": 3,
        })
        payload["productLines"].append(second_product)
        created_response = self.create_legacy_order_response(payload)
        self.assertEqual(created_response.status_code, 201, self.payload(created_response))
        created = self.payload(created_response)["item"]
        created = self.verified_order_fixture(created)
        split_response = self.request("PUT", f"contracts/{created['id']}", {
            "action": "save_split_products",
            "splitProductLines": [self.split_product_row()],
            "updatedAt": created["updatedAt"],
        })
        self.assertEqual(split_response.status_code, 200, self.payload(split_response))
        split_item = self.payload(split_response)["item"]
        explicit_row = split_item["splitProductLines"][0]

        lock_response = self.request("PUT", f"contracts/{created['id']}", {
            "action": "lock_split_products",
            "updatedAt": split_item["updatedAt"],
        })

        self.assertEqual(lock_response.status_code, 200, self.payload(lock_response))
        rows = self.payload(lock_response)["item"]["splitProductLines"]
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0], explicit_row)
        self.assertNotIn("isContractFallback", rows[0])
        self.assertTrue(rows[1]["isContractFallback"])
        self.assertEqual(rows[1]["sourceContractLineId"], "LINE-2")
        self.assertEqual(rows[1]["productName"], "控制面板")
        self.assertEqual(rows[1]["quantity"], 3)

    def test_split_lock_normalizes_legacy_explicit_row_before_materializing_fallback(self):
        payload = self.order_payload(order_no="SO-LEGACY-MIXED-SPLIT")
        second_product = dict(payload["productLines"][0])
        second_product.update({
            "id": "LINE-2",
            "productId": "PRODUCT-2",
            "productName": "控制面板",
            "kingdeeCode": "P-002",
            "quantity": 3,
        })
        payload["productLines"].append(second_product)
        created_response = self.create_legacy_order_response(payload)
        self.assertEqual(created_response.status_code, 201, self.payload(created_response))
        created = self.payload(created_response)["item"]
        created = self.verified_order_fixture(created)
        legacy_row = self.split_product_row()
        legacy_row.pop("id")
        stored = SalesOrderRecord.objects.get(pk=created["id"])
        stored.split_product_lines = [legacy_row]
        stored.save(update_fields=["split_product_lines"])

        lock_response = self.request("PUT", f"contracts/{created['id']}", {
            "action": "lock_split_products",
            "updatedAt": created["updatedAt"],
        })

        self.assertEqual(lock_response.status_code, 200, self.payload(lock_response))
        rows = self.payload(lock_response)["item"]["splitProductLines"]
        self.assertEqual(len(rows), 2)
        self.assertTrue(rows[0]["id"].startswith("split-line-"))
        self.assertEqual(rows[0]["sourceContractLineId"], "LINE-1")
        self.assertEqual(rows[0]["sourceGroup"], "contract")
        self.assertEqual(rows[0]["sourceContractLineSnapshot"]["productName"], "教师讲台")
        self.assertNotIn("isContractFallback", rows[0])
        self.assertTrue(rows[1]["isContractFallback"])
        self.assertEqual(rows[1]["sourceContractLineId"], "LINE-2")
        stored.refresh_from_db()
        self.assertEqual(stored.split_product_lines, rows)
        self.assertNotIn("splitProductLines", stored.details)

    def test_split_lock_rejects_empty_results_but_accepts_saved_non_contract_products(self):
        payload = self.order_payload(order_no="SO-EMPTY-SPLIT")
        payload["productLines"] = []
        created_response = self.create_legacy_order_response(payload)
        self.assertEqual(created_response.status_code, 201, self.payload(created_response))
        created = self.payload(created_response)["item"]
        created = self.verified_order_fixture(created)

        empty_response = self.request("PUT", f"contracts/{created['id']}", {
            "action": "lock_split_products",
            "updatedAt": created["updatedAt"],
        })
        self.assertEqual(empty_response.status_code, 400, self.payload(empty_response))
        self.assertEqual(self.payload(empty_response)["code"], "SPLIT_PRODUCTS_EMPTY")

        split_response = self.request("PUT", f"contracts/{created['id']}", {
            "action": "save_split_products",
            "splitProductLines": [self.split_product_row(source_id="REMOVED-LINE")],
            "updatedAt": created["updatedAt"],
        })
        self.assertEqual(split_response.status_code, 200, self.payload(split_response))
        split_item = self.payload(split_response)["item"]
        self.assertEqual(split_item["splitProductLines"][0]["sourceGroup"], "other")

        lock_response = self.request("PUT", f"contracts/{created['id']}", {
            "action": "lock_split_products",
            "updatedAt": split_item["updatedAt"],
        })
        self.assertEqual(lock_response.status_code, 200, self.payload(lock_response))
        self.assertTrue(self.payload(lock_response)["item"]["splitLocked"])

    def test_split_lock_blocks_writes_and_requires_admin_unlock(self):
        created = self.verified_order_fixture(self.create_order())
        split_response = self.request("PUT", f"contracts/{created['id']}", {
            "action": "save_split_products",
            "splitProductLines": [self.split_product_row()],
            "updatedAt": created["updatedAt"],
        })
        self.assertEqual(split_response.status_code, 200, self.payload(split_response))
        split_item = self.payload(split_response)["item"]

        stale_lock = self.request("PUT", f"contracts/{created['id']}", {
            "action": "lock_split_products",
            "updatedAt": created["updatedAt"],
        })
        self.assertEqual(stale_lock.status_code, 409, self.payload(stale_lock))
        self.assertEqual(self.payload(stale_lock)["code"], "SALES_RECORD_REVISION_CONFLICT")

        lock_response = self.request("PUT", f"contracts/{created['id']}", {
            "action": "lock_split_products",
            "updatedAt": split_item["updatedAt"],
        })
        self.assertEqual(lock_response.status_code, 200, self.payload(lock_response))
        locked_item = self.payload(lock_response)["item"]
        self.assertFalse(locked_item["canUnlockSplit"])

        repeated_lock = self.request("PUT", f"contracts/{created['id']}", {
            "action": "lock_split_products",
            "updatedAt": locked_item["updatedAt"],
        })
        self.assertEqual(repeated_lock.status_code, 409, self.payload(repeated_lock))
        self.assertEqual(self.payload(repeated_lock)["code"], "SPLIT_PRODUCTS_LOCKED")

        rejected_save = self.request("PUT", f"contracts/{created['id']}", {
            "action": "save_split_products",
            "splitProductLines": [],
            "updatedAt": locked_item["updatedAt"],
        })
        self.assertEqual(rejected_save.status_code, 409, self.payload(rejected_save))
        self.assertEqual(self.payload(rejected_save)["code"], "SPLIT_PRODUCTS_LOCKED")

        owner_unlock = self.request("PUT", f"contracts/{created['id']}", {
            "action": "unlock_split_products",
            "updatedAt": locked_item["updatedAt"],
        })
        self.assertEqual(owner_unlock.status_code, 403, self.payload(owner_unlock))
        self.assertEqual(self.payload(owner_unlock)["code"], "SPLIT_PRODUCTS_UNLOCK_FORBIDDEN")

        AppPermissionRule.objects.create(
            permission=AppPermissionRule.PERMISSION_ADMIN,
            scope_type=AppPermissionRule.SCOPE_EMPLOYEE,
            target_id="user-1",
            target_name="测试用户",
        )
        unlock_response = self.request("PUT", f"contracts/{created['id']}", {
            "action": "unlock_split_products",
            "updatedAt": locked_item["updatedAt"],
        })
        self.assertEqual(unlock_response.status_code, 200, self.payload(unlock_response))
        unlocked_item = self.payload(unlock_response)["item"]
        self.assertTrue(unlocked_item["canUnlockSplit"])
        self.assertFalse(unlocked_item["splitLocked"])
        self.assertEqual(unlocked_item["splitLockedAt"], "")
        self.assertEqual(unlocked_item["splitLockedBy"], "")
        self.assertEqual(unlocked_item["splitLockedByName"], "")
        self.assertTrue(unlocked_item["contractLocked"])
        self.assertEqual(unlocked_item["contractLockedAt"], created["contractLockedAt"])
        self.assertEqual(unlocked_item["splitProductLines"], locked_item["splitProductLines"])

    def test_historical_locked_fallback_survives_missing_source_and_becomes_other_after_split_unlock(self):
        created = self.verified_order_fixture(self.create_order(order_no="SO-SPLIT-INDEPENDENT"))
        lock_response = self.request("PUT", f"contracts/{created['id']}", {
            "action": "lock_split_products",
            "updatedAt": created["updatedAt"],
        })
        self.assertEqual(lock_response.status_code, 200, self.payload(lock_response))
        locked_item = self.payload(lock_response)["item"]
        original_split_rows = locked_item["splitProductLines"]

        update_payload = self.order_payload(order_no="SO-SPLIT-INDEPENDENT")
        update_payload["projectName"] = "拆单锁定后修改订单"
        update_payload["splitProductLines"] = [self.split_product_row(row_id="BYPASS-TOP")]
        update_payload["productLines"] = []
        update_payload["contractDetails"]["splitProductLines"] = [
            self.split_product_row(row_id="BYPASS-DETAILS")
        ]
        update_payload["updatedAt"] = locked_item["updatedAt"]

        update_response = self.request("PUT", f"contracts/{created['id']}", update_payload)

        self.assertEqual(update_response.status_code, 409, self.payload(update_response))
        self.assertEqual(self.payload(update_response)["code"], "ORDER_REVIEW_LOCKED")
        stored = SalesOrderRecord.objects.get(pk=created["id"])
        self.assertEqual(stored.lines.count(), 1)
        self.assertEqual(stored.split_product_lines, original_split_rows)
        # Reproduce an old imported record whose source line was removed before
        # review immutability was introduced; reads must preserve its snapshot.
        stored.lines.all().delete()
        updated = self.payload(self.request("GET", f"contracts/{created['id']}"))["item"]
        self.assertEqual(updated["name"], created["name"])
        self.assertEqual(updated["productCount"], 0)
        self.assertTrue(updated["splitLocked"])
        self.assertTrue(updated["contractLocked"])
        self.assertEqual(updated["splitProductLines"], original_split_rows)
        self.assertEqual(updated["contractDetails"]["splitProductLines"], original_split_rows)
        stored.refresh_from_db()
        self.assertEqual(stored.split_product_lines, original_split_rows)
        self.assertNotIn("splitProductLines", stored.details)
        self.assertEqual(stored.lines.count(), 0)

        AppPermissionRule.objects.create(
            permission=AppPermissionRule.PERMISSION_ADMIN,
            scope_type=AppPermissionRule.SCOPE_EMPLOYEE,
            target_id="user-1",
            target_name="测试用户",
        )
        unlock_response = self.request("PUT", f"contracts/{created['id']}", {
            "action": "unlock_split_products",
            "updatedAt": updated["updatedAt"],
        })
        self.assertEqual(unlock_response.status_code, 200, self.payload(unlock_response))
        unlocked = self.payload(unlock_response)["item"]
        self.assertFalse(unlocked["splitLocked"])
        self.assertEqual(len(unlocked["splitProductLines"]), 1)
        orphan = unlocked["splitProductLines"][0]
        self.assertNotIn("isContractFallback", orphan)
        self.assertEqual(orphan["sourceGroup"], "other")
        self.assertEqual(orphan["sourceContractLineId"], "LINE-1")
        self.assertEqual(orphan["sourceContractLineSnapshot"]["productName"], "教师讲台")
        stored.refresh_from_db()
        self.assertEqual(stored.split_product_lines, unlocked["splitProductLines"])
        self.assertNotIn("splitProductLines", stored.details)

    def test_review_cannot_be_unlocked_while_split_products_remain_locked(self):
        created = self.create_order(order_no="SO-INDEPENDENT-UNLOCK")
        contract_locked = self.lock_order(created)
        split_response = self.request("PUT", f"contracts/{created['id']}", {
            "action": "lock_split_products", "updatedAt": contract_locked["updatedAt"],
        })
        self.assertEqual(split_response.status_code, 200, self.payload(split_response))
        both_locked = self.payload(split_response)["item"]
        response = self.request("PUT", f"contracts/{created['id']}", {
            "action": "unlock_contract", "updatedAt": both_locked["updatedAt"],
        })
        self.assertEqual(response.status_code, 409, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "ORDER_REVIEW_LOCKED")
        current = self.payload(self.request("GET", f"contracts/{created['id']}"))["item"]
        self.assertEqual(current, both_locked)
        stored = SalesOrderRecord.objects.get(pk=created["id"])
        self.assertIsNotNone(stored.locked_at)
        self.assertIsNotNone(stored.split_locked_at)

    def test_locked_contract_number_can_be_saved_without_changing_lock_or_details(self):
        created = self.create_order(order_no="SO-LOCKED-NUMBER")
        contract_locked = self.lock_order(created)
        split_response = self.request("PUT", f"contracts/{created['id']}", {
            "action": "lock_split_products",
            "updatedAt": contract_locked["updatedAt"],
        })
        self.assertEqual(split_response.status_code, 200, self.payload(split_response))
        locked = self.payload(split_response)["item"]
        expected_response_details = {
            **locked["contractDetails"],
            "contractNo": "SO-LOCKED-NUMBER-UPDATED",
        }
        stored_before = SalesOrderRecord.objects.get(pk=created["id"])
        expected_stored_details = json.loads(json.dumps(stored_before.details, ensure_ascii=False))
        lock_metadata = {
            key: locked[key]
            for key in (
                "contractLocked",
                "contractLockedAt",
                "contractLockedBy",
                "contractLockedByName",
                "splitLocked",
                "splitLockedAt",
                "splitLockedBy",
                "splitLockedByName",
                "contractWorkflowStage",
            )
        }

        response = self.request("PUT", f"contracts/{created['id']}", {
            "action": "save_contract_number",
            "contractNo": "  SO-LOCKED-NUMBER-UPDATED  ",
            "updatedAt": locked["updatedAt"],
        })

        self.assertEqual(response.status_code, 200, self.payload(response))
        updated = self.payload(response)["item"]
        self.assertEqual(updated["contractNo"], "SO-LOCKED-NUMBER-UPDATED")
        self.assertEqual(updated["contractDetails"], expected_response_details)
        self.assertEqual(updated["splitProductLines"], locked["splitProductLines"])
        for key, value in lock_metadata.items():
            self.assertEqual(updated[key], value, key)
        self.assertNotEqual(updated["updatedAt"], locked["updatedAt"])

        refreshed_response = self.request("GET", f"contracts/{created['id']}")
        self.assertEqual(refreshed_response.status_code, 200, self.payload(refreshed_response))
        refreshed = self.payload(refreshed_response)["item"]
        self.assertEqual(refreshed["contractNo"], "SO-LOCKED-NUMBER-UPDATED")
        self.assertEqual(refreshed["contractDetails"], expected_response_details)
        stored = SalesOrderRecord.objects.get(pk=created["id"])
        self.assertEqual(stored.order_no, "SO-LOCKED-NUMBER-UPDATED")
        self.assertEqual(stored.details, expected_stored_details)
        self.assertNotIn("contractNo", stored.details)
        self.assertEqual(refreshed["contractDetails"]["productLines"], locked["contractDetails"]["productLines"])
        self.assertEqual(refreshed["contractDetails"]["attachments"], locked["contractDetails"]["attachments"])
        self.assertEqual(refreshed["contractDetails"]["sellerBusinessInfo"], locked["contractDetails"]["sellerBusinessInfo"])
        self.assertEqual(refreshed["contractDetails"]["splitProductLines"], locked["contractDetails"]["splitProductLines"])

        rejected_edit_payload = self.order_payload(order_no="SO-LOCKED-NUMBER-UPDATED")
        rejected_edit_payload.update({
            "projectName": "锁单后不应整单修改",
            "updatedAt": updated["updatedAt"],
        })
        rejected_edit = self.request(
            "PUT",
            f"contracts/{created['id']}",
            rejected_edit_payload,
        )
        self.assertEqual(rejected_edit.status_code, 409, self.payload(rejected_edit))
        self.assertEqual(self.payload(rejected_edit)["code"], "ORDER_REVIEW_LOCKED")
        stored.refresh_from_db()
        self.assertEqual(stored.project_name, "智慧教室项目")
        self.assertEqual(stored.order_no, "SO-LOCKED-NUMBER-UPDATED")

    def test_legacy_empty_contract_number_can_be_filled_after_locking(self):
        created = self.create_order(order_no="SO-LEGACY-LOCKED")
        self.lock_order(created)
        SalesOrderRecord.objects.filter(pk=created["id"]).update(order_no="")
        contract_locked = self.payload(self.request("GET", f"contracts/{created['id']}"))["item"]
        self.assertTrue(contract_locked["contractLocked"])
        self.assertEqual(contract_locked["contractNo"], "")
        lock_metadata = {
            key: contract_locked[key]
            for key in (
                "contractLocked",
                "contractLockedAt",
                "contractLockedBy",
                "contractLockedByName",
            )
        }
        stored_before = SalesOrderRecord.objects.get(pk=created["id"])
        expected_details = json.loads(json.dumps(stored_before.details, ensure_ascii=False))

        response = self.request("PUT", f"contracts/{created['id']}", {
            "action": "save_contract_number",
            "contractNo": "SO-FILLED-AFTER-LOCK",
            "updatedAt": contract_locked["updatedAt"],
        })

        self.assertEqual(response.status_code, 200, self.payload(response))
        updated = self.payload(response)["item"]
        self.assertEqual(updated["contractNo"], "SO-FILLED-AFTER-LOCK")
        for key, value in lock_metadata.items():
            self.assertEqual(updated[key], value, key)
        stored_before.refresh_from_db()
        self.assertEqual(stored_before.order_no, "SO-FILLED-AFTER-LOCK")
        self.assertEqual(stored_before.details, expected_details)
        self.assertNotIn("contractNo", stored_before.details)

    def test_contract_number_save_validates_input_uniqueness_and_revision(self):
        duplicate = self.create_order(order_no="SO-NUMBER-EXISTS")
        created = self.create_order(order_no="SO-NUMBER-VALIDATION")
        locked = self.lock_order(created)

        for contract_no, code in (
            (" \t ", "ORDER_NUMBER_REQUIRED"),
            ("N" * 129, "ORDER_NUMBER_TOO_LONG"),
        ):
            response = self.request("PUT", f"contracts/{created['id']}", {
                "action": "save_contract_number",
                "contractNo": contract_no,
                "updatedAt": locked["updatedAt"],
            })
            self.assertEqual(response.status_code, 400, self.payload(response))
            self.assertEqual(self.payload(response)["code"], code)

        duplicate_response = self.request("PUT", f"contracts/{created['id']}", {
            "action": "save_contract_number",
            "contractNo": duplicate["contractNo"],
            "updatedAt": locked["updatedAt"],
        })
        self.assertEqual(duplicate_response.status_code, 409, self.payload(duplicate_response))
        self.assertEqual(self.payload(duplicate_response)["code"], "ORDER_NUMBER_CONFLICT")
        stored = SalesOrderRecord.objects.get(pk=created["id"])
        self.assertEqual(stored.order_no, "SO-NUMBER-VALIDATION")
        self.assertNotEqual(stored.details.get("contractNo"), duplicate["contractNo"])

        saved_response = self.request("PUT", f"contracts/{created['id']}", {
            "action": "save_contract_number",
            "contractNo": "SO-NUMBER-CURRENT",
            "updatedAt": locked["updatedAt"],
        })
        self.assertEqual(saved_response.status_code, 200, self.payload(saved_response))
        stale_response = self.request("PUT", f"contracts/{created['id']}", {
            "action": "save_contract_number",
            "contractNo": "SO-NUMBER-STALE",
            "updatedAt": locked["updatedAt"],
        })
        self.assertEqual(stale_response.status_code, 409, self.payload(stale_response))
        self.assertEqual(self.payload(stale_response)["code"], "SALES_RECORD_REVISION_CONFLICT")
        stored.refresh_from_db()
        self.assertEqual(stored.order_no, "SO-NUMBER-CURRENT")
        self.assertNotIn("contractNo", stored.details)

    def test_contract_number_save_requires_order_edit_permission(self):
        created = self.create_order(order_no="SO-NUMBER-PERMISSION")
        locked = self.lock_order(created)

        response = self.request(
            "PUT",
            f"contracts/{created['id']}",
            {
                "action": "save_contract_number",
                "contractNo": "SO-NUMBER-FORBIDDEN",
                "updatedAt": locked["updatedAt"],
            },
            user_id="unrelated-user",
            user_name="无关用户",
        )

        self.assertEqual(response.status_code, 403, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "ORDER_FORBIDDEN")
        stored = SalesOrderRecord.objects.get(pk=created["id"])
        self.assertEqual(stored.order_no, "SO-NUMBER-PERMISSION")
        self.assertNotEqual(stored.details.get("contractNo"), "SO-NUMBER-FORBIDDEN")

    def test_split_lock_preserves_existing_contract_lock_metadata(self):
        created = self.create_order(order_no="SO-PRELOCKED")
        contract_locked = self.lock_order(created)

        split_lock_response = self.request("PUT", f"contracts/{created['id']}", {
            "action": "lock_split_products",
            "updatedAt": contract_locked["updatedAt"],
        })

        self.assertEqual(split_lock_response.status_code, 200, self.payload(split_lock_response))
        split_locked = self.payload(split_lock_response)["item"]
        self.assertTrue(split_locked["splitLocked"])
        self.assertEqual(split_locked["contractLockedAt"], contract_locked["contractLockedAt"])
        self.assertEqual(split_locked["contractLockedBy"], contract_locked["contractLockedBy"])
        self.assertEqual(split_locked["contractLockedByName"], contract_locked["contractLockedByName"])

    def test_contract_locked_order_allows_split_lock_cycle_without_changing_contract_lock(self):
        created = self.create_order(order_no="SO-CONTRACT-THEN-SPLIT")
        contract_locked = self.lock_order(created)
        contract_metadata = {
            "at": contract_locked["contractLockedAt"],
            "by": contract_locked["contractLockedBy"],
            "byName": contract_locked["contractLockedByName"],
        }

        split_save_response = self.request("PUT", f"contracts/{created['id']}", {
            "action": "save_split_products",
            "splitProductLines": [self.split_product_row()],
            "updatedAt": contract_locked["updatedAt"],
        })
        self.assertEqual(split_save_response.status_code, 200, self.payload(split_save_response))
        split_saved = self.payload(split_save_response)["item"]
        self.assertTrue(split_saved["contractLocked"])
        self.assertFalse(split_saved["splitLocked"])
        self.assertEqual(split_saved["contractLockedAt"], contract_metadata["at"])
        self.assertEqual(split_saved["contractLockedBy"], contract_metadata["by"])
        self.assertEqual(split_saved["contractLockedByName"], contract_metadata["byName"])

        split_lock_response = self.request("PUT", f"contracts/{created['id']}", {
            "action": "lock_split_products",
            "updatedAt": split_saved["updatedAt"],
        })
        self.assertEqual(split_lock_response.status_code, 200, self.payload(split_lock_response))
        both_locked = self.payload(split_lock_response)["item"]
        self.assertTrue(both_locked["contractLocked"])
        self.assertTrue(both_locked["splitLocked"])
        self.assertEqual(both_locked["contractLockedAt"], contract_metadata["at"])
        self.assertEqual(both_locked["contractLockedBy"], contract_metadata["by"])
        self.assertEqual(both_locked["contractLockedByName"], contract_metadata["byName"])

        AppPermissionRule.objects.create(
            permission=AppPermissionRule.PERMISSION_ADMIN,
            scope_type=AppPermissionRule.SCOPE_EMPLOYEE,
            target_id="user-1",
            target_name="测试用户",
        )
        split_unlock_response = self.request("PUT", f"contracts/{created['id']}", {
            "action": "unlock_split_products",
            "updatedAt": both_locked["updatedAt"],
        })
        self.assertEqual(split_unlock_response.status_code, 200, self.payload(split_unlock_response))
        contract_still_locked = self.payload(split_unlock_response)["item"]
        self.assertTrue(contract_still_locked["contractLocked"])
        self.assertFalse(contract_still_locked["splitLocked"])
        self.assertEqual(contract_still_locked["contractLockedAt"], contract_metadata["at"])
        self.assertEqual(contract_still_locked["contractLockedBy"], contract_metadata["by"])
        self.assertEqual(contract_still_locked["contractLockedByName"], contract_metadata["byName"])
        self.assertEqual(
            [row["id"] for row in contract_still_locked["splitProductLines"]],
            ["SPLIT-1"],
        )
        stored = SalesOrderRecord.objects.get(pk=created["id"])
        self.assertIsNotNone(stored.locked_at)
        self.assertEqual(stored.locked_by_id, contract_metadata["by"])
        self.assertEqual(stored.locked_by_name, contract_metadata["byName"])
        self.assertIsNone(stored.split_locked_at)
        self.assertEqual(stored.split_locked_by_id, "")
        self.assertEqual(stored.split_locked_by_name, "")

    def test_split_lock_cycle_keeps_review_immutable_and_split_snapshot_intact(self):
        created = self.create_order(order_no="SO-SPLIT-THEN-CONTRACT")
        saved = self.save_split_rows(created, [self.split_product_row()])
        response = self.request("PUT", f"contracts/{created['id']}", {
            "action": "lock_split_products", "updatedAt": saved["updatedAt"],
        })
        self.assertEqual(response.status_code, 200, self.payload(response))
        both_locked = self.payload(response)["item"]
        original_rows = both_locked["splitProductLines"]
        for action in ("", "lock_contract", "unlock_contract"):
            with self.subTest(action=action):
                payload = self.order_payload(order_no="SO-SPLIT-THEN-CONTRACT")
                payload.update({
                    "action": action, "projectName": "不应保存", "updatedAt": both_locked["updatedAt"],
                    "splitProductLines": [self.split_product_row(row_id="BYPASS-TOP")],
                })
                payload["contractDetails"]["splitProductLines"] = [self.split_product_row(row_id="BYPASS-DETAILS")]
                rejected = self.request("PUT", f"contracts/{created['id']}", payload)
                self.assertEqual(rejected.status_code, 409, self.payload(rejected))
                self.assertEqual(self.payload(rejected)["code"], "ORDER_REVIEW_LOCKED")
                current = self.payload(self.request("GET", f"contracts/{created['id']}"))["item"]
                self.assertEqual(current, both_locked)
        AppPermissionRule.objects.create(
            permission=AppPermissionRule.PERMISSION_ADMIN, scope_type=AppPermissionRule.SCOPE_EMPLOYEE,
            target_id="user-1", target_name="测试用户",
        )
        response = self.request("PUT", f"contracts/{created['id']}", {
            "action": "unlock_split_products", "updatedAt": both_locked["updatedAt"],
        })
        self.assertEqual(response.status_code, 200, self.payload(response))
        unlocked = self.payload(response)["item"]
        self.assertTrue(unlocked["contractLocked"])
        self.assertFalse(unlocked["splitLocked"])
        self.assertEqual(unlocked["splitProductLines"], original_rows)
        self.assertEqual(unlocked["contractLockedAt"], both_locked["contractLockedAt"])
        stored = SalesOrderRecord.objects.get(pk=created["id"])
        self.assertIsNotNone(stored.locked_at)
        self.assertIsNone(stored.split_locked_at)
        self.assertEqual(stored.split_product_lines, original_rows)

    @patch("production_order_new_api.permissions.get_auth_user_department_scope")
    def test_department_app_admin_can_unlock_split_products(self, department_scope):
        created = self.verified_order_fixture(self.create_order(order_no="SO-DEPARTMENT-ADMIN"))
        lock_response = self.request("PUT", f"contracts/{created['id']}", {
            "action": "lock_split_products",
            "updatedAt": created["updatedAt"],
        })
        self.assertEqual(lock_response.status_code, 200, self.payload(lock_response))
        locked_item = self.payload(lock_response)["item"]
        self.assertFalse(locked_item["canUnlockSplit"])
        AppPermissionRule.objects.create(
            permission=AppPermissionRule.PERMISSION_ADMIN,
            scope_type=AppPermissionRule.SCOPE_DEPARTMENT,
            target_id="DEPT-SALES",
            target_name="销售部",
        )
        department_scope.return_value = {
            "directDepartmentIds": {"DEPT-SALES"},
            "ancestorDepartmentIds": {"DEPT-ROOT", "DEPT-SALES"},
            "orgRevision": 1,
        }

        detail_response = self.request("GET", f"contracts/{created['id']}")
        self.assertEqual(detail_response.status_code, 200, self.payload(detail_response))
        self.assertTrue(self.payload(detail_response)["item"]["canUnlockSplit"])
        unlock_response = self.request("PUT", f"contracts/{created['id']}", {
            "action": "unlock_split_products",
            "updatedAt": locked_item["updatedAt"],
        })
        self.assertEqual(unlock_response.status_code, 200, self.payload(unlock_response))
        self.assertFalse(self.payload(unlock_response)["item"]["splitLocked"])
        self.assertGreaterEqual(department_scope.call_count, 2)

    @patch("production_order_new_api.permissions.get_auth_user_department_scope")
    def test_excluded_employee_cannot_unlock_through_department_rule(self, department_scope):
        created = self.verified_order_fixture(self.create_order(order_no="SO-EXCLUDED-ADMIN"))
        lock_response = self.request("PUT", f"contracts/{created['id']}", {
            "action": "lock_split_products",
            "updatedAt": created["updatedAt"],
        })
        self.assertEqual(lock_response.status_code, 200, self.payload(lock_response))
        locked_item = self.payload(lock_response)["item"]
        AppPermissionRule.objects.create(
            permission=AppPermissionRule.PERMISSION_ADMIN,
            scope_type=AppPermissionRule.SCOPE_DEPARTMENT_WITH_SUB,
            target_id="DEPT-ROOT",
            target_name="总部及下级",
        )
        AppPermissionRule.objects.create(
            permission=AppPermissionRule.PERMISSION_ADMIN,
            scope_type=AppPermissionRule.SCOPE_EXCLUDED_EMPLOYEE,
            target_id="user-1",
            target_name="测试用户",
        )
        department_scope.return_value = {
            "directDepartmentIds": {"DEPT-SALES"},
            "ancestorDepartmentIds": {"DEPT-ROOT", "DEPT-SALES"},
            "orgRevision": 1,
        }

        detail_response = self.request("GET", f"contracts/{created['id']}")
        self.assertEqual(detail_response.status_code, 200, self.payload(detail_response))
        self.assertFalse(self.payload(detail_response)["item"]["canUnlockSplit"])
        unlock_response = self.request("PUT", f"contracts/{created['id']}", {
            "action": "unlock_split_products",
            "updatedAt": locked_item["updatedAt"],
        })
        self.assertEqual(unlock_response.status_code, 403, self.payload(unlock_response))
        self.assertEqual(self.payload(unlock_response)["code"], "SPLIT_PRODUCTS_UNLOCK_FORBIDDEN")
        department_scope.assert_not_called()

    def test_proxy_session_uses_effective_users_app_permission(self):
        created = self.verified_order_fixture(self.create_order(order_no="SO-PROXY-PERMISSION"))
        lock_response = self.request("PUT", f"contracts/{created['id']}", {
            "action": "lock_split_products",
            "updatedAt": created["updatedAt"],
        })
        self.assertEqual(lock_response.status_code, 200, self.payload(lock_response))
        locked_item = self.payload(lock_response)["item"]
        proxy_identity = {
            "user_id": "proxy-user",
            "user_name": "被代理用户",
            "actor_user_id": "platform-admin",
            "actor_name": "平台管理员",
            "is_proxy": True,
            # Auth reports the effective user's capability, not the actor's.
            "can_use_system_admin": False,
        }

        detail_response = self.request("GET", f"contracts/{created['id']}", **proxy_identity)
        self.assertEqual(detail_response.status_code, 200, self.payload(detail_response))
        self.assertFalse(self.payload(detail_response)["item"]["canUnlockSplit"])

        AppPermissionRule.objects.create(
            permission=AppPermissionRule.PERMISSION_ADMIN,
            scope_type=AppPermissionRule.SCOPE_EMPLOYEE,
            target_id="proxy-user",
            target_name="被代理用户",
        )
        allowed_detail = self.request("GET", f"contracts/{created['id']}", **proxy_identity)
        self.assertEqual(allowed_detail.status_code, 200, self.payload(allowed_detail))
        self.assertTrue(self.payload(allowed_detail)["item"]["canUnlockSplit"])
        unlock_response = self.request("PUT", f"contracts/{created['id']}", {
            "action": "unlock_split_products",
            "updatedAt": locked_item["updatedAt"],
        }, **proxy_identity)
        self.assertEqual(unlock_response.status_code, 200, self.payload(unlock_response))
        unlocked_item = self.payload(unlock_response)["item"]
        self.assertFalse(unlocked_item["splitLocked"])
        stored = SalesOrderRecord.objects.get(pk=created["id"])
        self.assertEqual(stored.updated_by_id, "platform-admin")
        self.assertEqual(stored.updated_by_name, "平台管理员")

    def test_review_blocks_source_deletion_and_historical_missing_source_keeps_split(self):
        created = self.verified_order_fixture(self.create_order())
        split_row = self.split_product_row()
        split_response = self.request("PUT", f"contracts/{created['id']}", {
            "action": "save_split_products",
            "splitProductLines": [split_row],
            "updatedAt": created["updatedAt"],
        })
        self.assertEqual(split_response.status_code, 200, self.payload(split_response))
        split_item = self.payload(split_response)["item"]

        update_payload = self.order_payload()
        update_payload["productLines"] = []
        update_payload["updatedAt"] = split_item["updatedAt"]
        updated_response = self.request("PUT", f"contracts/{created['id']}", update_payload)

        self.assertEqual(updated_response.status_code, 409, self.payload(updated_response))
        self.assertEqual(self.payload(updated_response)["code"], "ORDER_REVIEW_LOCKED")
        stored = SalesOrderRecord.objects.get(pk=created["id"])
        self.assertEqual(stored.lines.count(), 1)
        self.assertEqual(stored.split_product_lines, split_item["splitProductLines"])
        # Simulate historical missing source data without weakening the API.
        stored.lines.all().delete()
        updated = self.payload(self.request("GET", f"contracts/{created['id']}"))["item"]
        self.assertEqual(len(updated["splitProductLines"]), 1)
        orphan = updated["splitProductLines"][0]
        self.assertEqual(orphan["id"], split_row["id"])
        self.assertEqual(orphan["productName"], split_row["productName"])
        self.assertEqual(orphan["quantity"], split_row["quantity"])
        self.assertEqual(orphan["sourceContractLineId"], "LINE-1")
        self.assertEqual(orphan["sourceGroup"], "other")
        self.assertEqual(orphan["sourceContractLineSnapshot"]["productName"], "教师讲台")

        refreshed_response = self.request("GET", f"contracts/{created['id']}")
        self.assertEqual(refreshed_response.status_code, 200, self.payload(refreshed_response))
        refreshed = self.payload(refreshed_response)["item"]
        self.assertEqual(refreshed["splitProductLines"], updated["splitProductLines"])
        self.assertEqual(refreshed["contractDetails"]["splitProductLines"], updated["splitProductLines"])
        saved = self.save_split_rows(updated, updated["splitProductLines"])
        stored.refresh_from_db()
        self.assertEqual(stored.split_product_lines, saved["splitProductLines"])

    def test_explicit_split_line_deletion_is_persisted(self):
        created = self.verified_order_fixture(self.create_order())
        first = self.split_product_row(row_id="SPLIT-1", product_name="讲台主机")
        second = self.split_product_row(row_id="SPLIT-2", product_name="讲台附件")
        saved_response = self.request("PUT", f"contracts/{created['id']}", {
            "action": "save_split_products",
            "splitProductLines": [first, second],
            "updatedAt": created["updatedAt"],
        })
        self.assertEqual(saved_response.status_code, 200, self.payload(saved_response))
        saved = self.payload(saved_response)["item"]

        deleted_response = self.request("PUT", f"contracts/{created['id']}", {
            "action": "save_split_products",
            "splitProductLines": [saved["splitProductLines"][1]],
            "updatedAt": saved["updatedAt"],
        })

        self.assertEqual(deleted_response.status_code, 200, self.payload(deleted_response))
        remaining = self.payload(deleted_response)["item"]["splitProductLines"]
        self.assertEqual([row["id"] for row in remaining], ["SPLIT-2"])
        refreshed = self.payload(self.request("GET", f"contracts/{created['id']}"))["item"]
        self.assertEqual([row["id"] for row in refreshed["splitProductLines"]], ["SPLIT-2"])
        stored = SalesOrderRecord.objects.get(pk=created["id"])
        self.assertEqual([row["id"] for row in stored.split_product_lines], ["SPLIT-2"])
        self.assertNotIn("splitProductLines", stored.details)

    def test_bound_order_resolves_opportunity_and_company_snapshots_from_crm_references(self):
        def reference_response(resource, *_args, **_kwargs):
            if resource == "opportunities/OPP-1":
                payload = {"item": {
                    "id": "OPP-1",
                    "name": "绑定商机",
                    "customerId": "CUSTOMER-1",
                    "customerName": "测试学校",
                    "customerShortName": "测试学校简称",
                    "customerFullName": "测试学校有限公司",
                    "customerBusinessInfo": {
                        "name": "测试学校缓存名",
                        "shortName": "测试学校缓存简称",
                        "fullName": "测试学校有限公司",
                    },
                    "dealerCustomerId": "DEALER-1",
                    "dealerCustomerName": "渠道客户",
                    "dealerCustomerShortName": "渠道简称",
                    "dealerCustomerFullName": "渠道客户有限公司",
                    "department": "销售一部",
                    "stage": "签约",
                }}
            elif resource == "company-entities":
                payload = {"items": [{
                    "id": "ENTITY-1",
                    "companyName": "迈杰教育",
                    "taxNumber": "9133",
                    "bankName": "测试银行",
                }]}
            else:
                raise AssertionError(f"unexpected CRM reference: {resource}")
            return {
                "body": json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                "statusCode": 200,
            }

        payload = self.order_payload(order_no="SO-BOUND")
        payload.update({
            "contractSource": "绑定商机",
            "opportunityId": "OPP-1",
            "projectName": "",
            "customerId": "",
            "customerName": "",
            "companyEntityId": "",
            "companyBusinessInfo": {},
        })
        payload["contractDetails"]["sellerBusinessInfo"] = {
            "fullName": "迈杰教育",
            "taxNumber": "9133",
        }
        payload["customerBusinessInfo"].update({
            "name": "不应保存的客户名",
            "shortName": "不应保存的客户简称",
        })
        with patch(
            "production_order_new_api.api.sales_records.proxy_crm_parity_request",
            side_effect=reference_response,
        ):
            created = self.create_legacy_order_response(payload)

        self.assertEqual(created.status_code, 201, self.payload(created))
        item = self.payload(created)["item"]
        self.assertEqual(item["name"], "绑定商机")
        self.assertEqual(item["customerId"], "CUSTOMER-1")
        self.assertEqual(item["customerName"], "测试学校")
        self.assertEqual(item["dealerCustomerName"], "")
        self.assertEqual(item["department"], "销售一部")
        self.assertEqual(item["companyEntityId"], "ENTITY-1")
        order = SalesOrderRecord.objects.get(pk=item["id"])
        self.assertEqual(order.crm_opportunity_snapshot["stage"], "签约")
        self.assertEqual(order.crm_opportunity_snapshot["dealerCustomerId"], "DEALER-1")
        for key in (
            "customerName",
            "customerShortName",
            "customerFullName",
            "dealerCustomerName",
            "dealerCustomerShortName",
            "dealerCustomerFullName",
        ):
            self.assertNotIn(key, order.crm_opportunity_snapshot)
        self.assertEqual(
            order.crm_opportunity_snapshot["customerBusinessInfo"],
            {"fullName": "测试学校有限公司"},
        )
        self.assertNotIn("name", order.crm_customer_snapshot)
        self.assertNotIn("shortName", order.crm_customer_snapshot["businessInfo"])
        self.assertNotIn("name", order.crm_customer_snapshot["businessInfo"])
        self.assertEqual(
            order.crm_customer_snapshot["businessInfo"]["fullName"],
            "测试学校有限公司",
        )
        self.assertEqual(order.crm_company_entity_snapshot["bankName"], "测试银行")

    def test_direct_order_can_bind_change_and_unbind_opportunity_by_id(self):
        created = self.create_order(order_no="SO-OPPORTUNITY-LIFECYCLE")

        def opportunity_response(resource, *_args, **_kwargs):
            opportunity_id = resource.rsplit("/", 1)[-1]
            payload = {"item": {
                "id": opportunity_id,
                "name": f"商机 {opportunity_id}",
                "customerId": "CUSTOMER-1",
                "customerName": "测试学校",
                "dealerCustomerId": f"DEALER-{opportunity_id}",
                "dealerCustomerName": f"渠道 {opportunity_id}",
                "stage": f"阶段 {opportunity_id}",
            }}
            return {
                "body": json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                "statusCode": 200,
            }

        first_payload = self.order_payload(order_no="SO-OPPORTUNITY-LIFECYCLE")
        first_payload.update({
            "opportunityId": "OPP-1",
            "updatedAt": created["updatedAt"],
        })
        with patch(
            "production_order_new_api.api.sales_records.proxy_crm_parity_request",
            side_effect=opportunity_response,
        ) as reference:
            first_response = self.request("PUT", f"contracts/{created['id']}", first_payload)
        self.assertEqual(first_response.status_code, 200, self.payload(first_response))
        first = self.payload(first_response)["item"]
        self.assertEqual(first["opportunityId"], "OPP-1")
        self.assertEqual(first["dealerCustomerName"], "")
        reference.assert_called_once()

        second_payload = self.order_payload(order_no="SO-OPPORTUNITY-LIFECYCLE")
        second_payload.update({
            "opportunityId": "OPP-2",
            "updatedAt": first["updatedAt"],
        })
        with patch(
            "production_order_new_api.api.sales_records.proxy_crm_parity_request",
            side_effect=opportunity_response,
        ) as reference:
            second_response = self.request("PUT", f"contracts/{created['id']}", second_payload)
        self.assertEqual(second_response.status_code, 200, self.payload(second_response))
        second = self.payload(second_response)["item"]
        self.assertEqual(second["opportunityId"], "OPP-2")
        self.assertEqual(second["stage"], "阶段 OPP-2")
        reference.assert_called_once()
        stored = SalesOrderRecord.objects.get(pk=created["id"])
        self.assertEqual(stored.crm_opportunity_id, "OPP-2")
        self.assertEqual(stored.crm_opportunity_snapshot["dealerCustomerId"], "DEALER-OPP-2")
        self.assertNotIn("customerName", stored.crm_opportunity_snapshot)
        self.assertNotIn("dealerCustomerName", stored.crm_opportunity_snapshot)

        unbind_payload = self.order_payload(order_no="SO-OPPORTUNITY-LIFECYCLE")
        unbind_payload.update({
            "contractSource": "绑定商机",
            "opportunityId": "",
            "updatedAt": second["updatedAt"],
        })
        unbind_response = self.request("PUT", f"contracts/{created['id']}", unbind_payload)
        self.assertEqual(unbind_response.status_code, 200, self.payload(unbind_response))
        unbound = self.payload(unbind_response)["item"]
        self.assertEqual(unbound["opportunityId"], "")
        self.assertEqual(unbound["contractSource"], "直接新增")
        self.assertEqual(unbound["dealerCustomerName"], "")
        stored.refresh_from_db()
        self.assertEqual(stored.crm_opportunity_id, "")
        self.assertEqual(stored.crm_opportunity_snapshot, {})

    def test_shipment_rejects_overage_releases_void_quantity_and_blocks_void_edits(self):
        order = self.create_order(order_no="SO-SHIP-LIMIT", quantity=10)
        order = self.save_split_rows(order, [self.split_product_row(quantity=10)])
        order = self.lock_order(order, quantity=10)
        order_id = order["id"]
        base = {
            "contractId": order_id,
            "shipmentDate": "2026-09-02",
            "items": [{"productLineId": "SPLIT-1", "quantity": 6}],
        }
        overage = self.request("POST", "shipments", {
            **base,
            "items": [{"productLineId": "SPLIT-1", "quantity": 11}],
        })
        self.assertEqual(overage.status_code, 409)
        self.assertEqual(self.payload(overage)["code"], "SHIPMENT_QUANTITY_EXCEEDED")
        self.assertEqual(SalesShipmentRecord.objects.count(), 0)

        first = self.request("POST", "shipments", base)
        self.assertEqual(first.status_code, 201, self.payload(first))
        first_item = self.payload(first)["item"]
        exhausted = self.request("POST", "shipments", {
            **base,
            "items": [{"productLineId": "SPLIT-1", "quantity": 5}],
        })
        self.assertEqual(exhausted.status_code, 409)
        self.assertEqual(self.payload(exhausted)["code"], "SHIPMENT_QUANTITY_EXCEEDED")

        voided = self.request("DELETE", f"shipments/{first_item['id']}")
        self.assertEqual(voided.status_code, 200)
        self.assertTrue(self.payload(voided)["voided"])
        edit_void = self.request("PUT", f"shipments/{first_item['id']}", {
            **base,
            "updatedAt": self.payload(voided)["item"]["updatedAt"],
        })
        self.assertEqual(edit_void.status_code, 409)
        self.assertEqual(self.payload(edit_void)["code"], "SHIPMENT_VOID")

        replacement = self.request("POST", "shipments", {
            **base,
            "items": [{"productLineId": "SPLIT-1", "quantity": 10}],
        })
        self.assertEqual(replacement.status_code, 201, self.payload(replacement))

    def test_shipment_registrar_and_actual_freight_persist_validate_and_default(self):
        order = self.create_order(order_no="SO-SHIP-FIELDS", quantity=10)
        order = self.save_split_rows(order, [self.split_product_row(quantity=10)])
        order = self.lock_order(order, quantity=10)
        created_response = self.request("POST", "shipments", {
            "contractId": order["id"],
            "shipmentDate": "2026-09-04",
            "logisticsCompany": "顺丰",
            "trackingNo": "SF-FIELDS-001",
            "items": [{"splitProductLineId": "SPLIT-1", "quantity": 1}],
        }, user_name="默认登记人")
        self.assertEqual(created_response.status_code, 201, self.payload(created_response))
        created = self.payload(created_response)["item"]
        self.assertEqual(created["registrar"], "默认登记人")
        self.assertEqual(created["actualFreight"], 0.0)

        stored = SalesShipmentRecord.objects.get(pk=created["id"])
        self.assertEqual(stored.registrar, "默认登记人")
        self.assertEqual(stored.actual_freight, Decimal("0.00"))

        updated_response = self.request("PUT", f"shipments/{created['id']}", {
            "registrar": "仓储登记员",
            "actualFreight": "1234567890.12",
            "updatedAt": created["updatedAt"],
        })
        self.assertEqual(updated_response.status_code, 200, self.payload(updated_response))
        updated = self.payload(updated_response)["item"]
        self.assertEqual(updated["registrar"], "仓储登记员")
        self.assertEqual(updated["actualFreight"], 1234567890.12)

        stored.refresh_from_db()
        self.assertEqual(stored.registrar, "仓储登记员")
        self.assertEqual(stored.actual_freight, Decimal("1234567890.12"))

        detail = self.payload(self.request("GET", f"shipments/{created['id']}"))["item"]
        ledger = self.payload(self.request("GET", "shipments", {"contractId": order["id"]}))["items"][0]
        registrar_search = self.payload(self.request("GET", "shipments", {"q": "仓储登记员"}))
        self.assertEqual(registrar_search["total"], 1)
        self.assertEqual(registrar_search["items"][0]["id"], created["id"])
        for item in (detail, ledger):
            self.assertEqual(item["registrar"], "仓储登记员")
            self.assertEqual(item["actualFreight"], 1234567890.12)

        for invalid_value, expected_error in ((-0.01, "非负数"), ("1.001", "两位小数")):
            with self.subTest(actual_freight=invalid_value):
                rejected = self.request("PUT", f"shipments/{created['id']}", {
                    "actualFreight": invalid_value,
                    "updatedAt": updated["updatedAt"],
                })
                self.assertEqual(rejected.status_code, 400, self.payload(rejected))
                self.assertIn(expected_error, self.payload(rejected)["error"])

        stored.refresh_from_db()
        self.assertEqual(stored.actual_freight, Decimal("1234567890.12"))

    def test_shipment_summary_uses_reviewed_split_rows_and_filters_exact_order(self):
        order = self.create_order(order_no="SO-SPLIT-SUMMARY", quantity=10)
        first = self.split_product_row(row_id="SPLIT-A", product_name="拆单产品甲")
        first["quantity"] = 6.125
        second = self.split_product_row(row_id="SPLIT-B", product_name="拆单产品乙")
        second.update({"productId": "SPLIT-PRODUCT-2", "quantity": 3.875})
        order = self.save_split_rows(order, [first, second])
        other = self.create_order(order_no="SO-SPLIT-OTHER", quantity=2)

        unlocked_response = self.request("GET", "shipment-contracts", {"contractId": order["id"]})
        self.assertEqual(unlocked_response.status_code, 200, self.payload(unlocked_response))
        unlocked_payload = self.payload(unlocked_response)
        self.assertEqual(unlocked_payload["total"], 1)
        unlocked = unlocked_payload["items"][0]
        self.assertTrue(unlocked["canShip"])
        self.assertEqual(unlocked["totalProductQuantity"], 10.0)
        self.assertEqual(
            [row["splitProductLineId"] for row in unlocked["shipmentProducts"]],
            ["SPLIT-A", "SPLIT-B"],
        )
        self.assertEqual(
            [row["productLineId"] for row in unlocked["shipmentProducts"]],
            ["SPLIT-A", "SPLIT-B"],
        )
        self.assertEqual(unlocked["shipmentProducts"][0]["splitQuantity"], 6.125)
        self.assertEqual(unlocked["shipmentProducts"][0]["sourceContractLineId"], "LINE-1")
        self.assertEqual(unlocked["shipmentProducts"][0]["sourceContractProductName"], "教师讲台")

        order = self.lock_order(order, quantity=10)
        locked_response = self.request("GET", "shipment-contracts", {"contractId": order["id"]})
        self.assertTrue(self.payload(locked_response)["items"][0]["canShip"])

        other_response = self.request("GET", "shipment-contracts", {"contractId": other["id"]})
        self.assertEqual(self.payload(other_response)["total"], 1)
        self.assertEqual(self.payload(other_response)["items"][0]["id"], other["id"])
        missing_response = self.request("GET", "shipment-contracts", {"contractId": "missing-order"})
        self.assertEqual(self.payload(missing_response)["total"], 0)

    def test_shipment_collections_filter_exact_order_and_customer_context(self):
        order = self.create_order(order_no="SO-SHIP-SCOPE", quantity=10)
        order = self.save_split_rows(order, [self.split_product_row(quantity=10)])
        similar = self.create_order(order_no="SO-SHIP-SCOPE-EXTRA", quantity=4)
        similar = self.save_split_rows(similar, [
            self.split_product_row(row_id="SPLIT-SIMILAR", quantity=4),
        ])
        SalesOrderRecord.objects.filter(pk=similar["id"]).update(
            crm_customer_id="CUSTOMER-2",
            customer_name="其他客户",
        )

        first_shipment = self.request("POST", "shipments", {
            "contractId": order["id"],
            "shipmentDate": "2026-09-04",
            "items": [{"splitProductLineId": "SPLIT-1", "quantity": 1}],
        })
        self.assertEqual(first_shipment.status_code, 201, self.payload(first_shipment))
        similar_shipment = self.request("POST", "shipments", {
            "contractId": similar["id"],
            "shipmentDate": "2026-09-04",
            "items": [{"splitProductLineId": "SPLIT-SIMILAR", "quantity": 1}],
        })
        self.assertEqual(similar_shipment.status_code, 201, self.payload(similar_shipment))

        scope = {"orderNo": "SO-SHIP-SCOPE", "crmCustomerId": "CUSTOMER-1"}
        contracts = self.payload(self.request("GET", "shipment-contracts", scope))
        shipments = self.payload(self.request("GET", "shipments", scope))
        self.assertEqual(contracts["total"], 1)
        self.assertEqual(contracts["items"][0]["contractNo"], "SO-SHIP-SCOPE")
        self.assertEqual(shipments["total"], 1)
        self.assertEqual(shipments["items"][0]["contractNo"], "SO-SHIP-SCOPE")

        wrong_customer_scope = {"orderNo": "SO-SHIP-SCOPE", "customerId": "CUSTOMER-2"}
        self.assertEqual(
            self.payload(self.request("GET", "shipment-contracts", wrong_customer_scope))["total"],
            0,
        )
        self.assertEqual(
            self.payload(self.request("GET", "shipments", wrong_customer_scope))["total"],
            0,
        )

    def test_single_order_and_collection_include_active_shipment_progress(self):
        created_response = self.create_legacy_order_response(
            self.order_payload(order_no="SO-DETAIL-SHIPMENT-PROGRESS", quantity=10),
        )
        self.assertEqual(created_response.status_code, 201, self.payload(created_response))
        created = self.payload(created_response)["item"]
        self.assertEqual(created["totalProductQuantity"], 10.0)
        self.assertEqual(created["shippedProductQuantity"], 0.0)
        self.assertEqual(created["remainingProductQuantity"], 10.0)
        self.assertEqual(created["shipmentCount"], 0)

        collection_response = self.request("GET", "contracts")
        self.assertEqual(collection_response.status_code, 200, self.payload(collection_response))
        collection_item = self.payload(collection_response)["items"][0]
        self.assertEqual(collection_item["totalProductQuantity"], 10.0)
        self.assertEqual(collection_item["shippedProductQuantity"], 0.0)
        self.assertEqual(collection_item["remainingProductQuantity"], 10.0)
        self.assertEqual(collection_item["shipmentProgressPercent"], 0.0)

        locked = self.lock_order(created, quantity=10)
        self.assertEqual(locked["totalProductQuantity"], 10.0)
        self.assertEqual(locked["shippedProductQuantity"], 0.0)

        shipment_response = self.request("POST", "shipments", {
            "contractId": locked["id"],
            "shipmentDate": "2026-09-04",
            "items": [{
                "splitProductLineId": "contract-fallback-LINE-1",
                "quantity": 3.25,
            }],
        })
        self.assertEqual(shipment_response.status_code, 201, self.payload(shipment_response))
        shipment = self.payload(shipment_response)["item"]

        detail_response = self.request("GET", f"contracts/{locked['id']}")
        self.assertEqual(detail_response.status_code, 200, self.payload(detail_response))
        detail = self.payload(detail_response)["item"]
        self.assertEqual(detail["totalProductQuantity"], 10.0)
        self.assertEqual(detail["shippedProductQuantity"], 3.25)
        self.assertEqual(detail["remainingProductQuantity"], 6.75)
        self.assertEqual(detail["shipmentProgressPercent"], 32.5)
        self.assertEqual(detail["shipmentCount"], 1)

        updated_response = self.request("PUT", f"contracts/{locked['id']}", {
            "action": "save_contract_attachments",
            "attachments": [],
            "updatedAt": detail["updatedAt"],
        })
        self.assertEqual(updated_response.status_code, 200, self.payload(updated_response))
        updated = self.payload(updated_response)["item"]
        self.assertEqual(updated["totalProductQuantity"], 10.0)
        self.assertEqual(updated["shippedProductQuantity"], 3.25)
        self.assertEqual(updated["remainingProductQuantity"], 6.75)

        void_response = self.request("DELETE", f"shipments/{shipment['id']}")
        self.assertEqual(void_response.status_code, 200, self.payload(void_response))
        refreshed_response = self.request("GET", f"contracts/{locked['id']}")
        self.assertEqual(refreshed_response.status_code, 200, self.payload(refreshed_response))
        refreshed = self.payload(refreshed_response)["item"]
        self.assertEqual(refreshed["shippedProductQuantity"], 0.0)
        self.assertEqual(refreshed["remainingProductQuantity"], 10.0)
        self.assertEqual(refreshed["shipmentProgressPercent"], 0.0)
        self.assertEqual(refreshed["shipmentCount"], 0)

    def test_shipment_summary_includes_stable_unsplit_contract_fallback(self):
        order = self.create_order(order_no="SO-SHIP-FALLBACK", amount=212, quantity=2.12)
        order = self.lock_order(order, amount=212, quantity=2.12)

        first_response = self.request("GET", "shipment-contracts", {"contractId": order["id"]})
        second_response = self.request("GET", "shipment-contracts", {"contractId": order["id"]})
        first = self.payload(first_response)["items"][0]
        second = self.payload(second_response)["items"][0]

        self.assertTrue(first["canShip"])
        self.assertEqual(len(first["shipmentProducts"]), 1)
        fallback = first["shipmentProducts"][0]
        self.assertEqual(fallback["splitProductLineId"], "contract-fallback-LINE-1")
        self.assertEqual(fallback["splitProductLineId"], second["shipmentProducts"][0]["splitProductLineId"])
        self.assertEqual(fallback["sourceContractLineId"], "LINE-1")
        self.assertEqual(fallback["sourceContractProductName"], "教师讲台")
        self.assertEqual(fallback["splitQuantity"], 2.12)

        created_response = self.request("POST", "shipments", {
            "contractId": order["id"],
            "shipmentDate": "2026-09-04",
            "items": [{"splitProductLineId": fallback["splitProductLineId"], "quantity": 0.125}],
        })
        self.assertEqual(created_response.status_code, 201, self.payload(created_response))
        self.assertEqual(
            self.payload(created_response)["item"]["items"][0]["splitProductLineId"],
            "contract-fallback-LINE-1",
        )

        unchanged_response = self.request("PUT", f"contracts/{order['id']}", {
            "action": "save_split_products",
            "splitProductLines": [],
            "updatedAt": order["updatedAt"],
        })
        self.assertEqual(unchanged_response.status_code, 200, self.payload(unchanged_response))
        unchanged = self.payload(unchanged_response)["item"]
        replacement_response = self.request("PUT", f"contracts/{order['id']}", {
            "action": "save_split_products",
            "splitProductLines": [self.split_product_row(row_id="REPLACEMENT")],
            "updatedAt": unchanged["updatedAt"],
        })
        self.assertEqual(replacement_response.status_code, 409, self.payload(replacement_response))
        self.assertEqual(self.payload(replacement_response)["code"], "SPLIT_PRODUCT_HAS_SHIPMENTS")

    def test_reviewed_order_shipment_persists_selected_split_rows_and_three_decimal_quantities(self):
        order = self.create_order(order_no="SO-SPLIT-MULTI", quantity=10)
        first = self.split_product_row(row_id="SPLIT-A", product_name="拆单产品甲")
        first["quantity"] = 6.125
        second = self.split_product_row(row_id="SPLIT-B", product_name="拆单产品乙")
        second.update({"productId": "SPLIT-PRODUCT-2", "quantity": 3.875})
        order = self.save_split_rows(order, [first, second])
        payload = {
            "contractId": order["id"],
            "shipmentDate": "2026-09-04",
            "items": [
                {"splitProductLineId": "SPLIT-A", "quantity": 1.125},
                {"productLineId": "SPLIT-B", "quantity": 2.345},
            ],
        }

        created_response = self.request("POST", "shipments", payload)
        self.assertEqual(created_response.status_code, 201, self.payload(created_response))
        created = self.payload(created_response)["item"]
        self.assertEqual(created["totalQuantity"], 3.47)
        self.assertEqual(
            [row["splitProductLineId"] for row in created["items"]],
            ["SPLIT-A", "SPLIT-B"],
        )
        self.assertEqual(created["items"][0]["sourceContractLineId"], "LINE-1")
        self.assertEqual(created["items"][0]["splitQuantity"], 6.125)

        stored = SalesShipmentRecord.objects.get(pk=created["id"])
        stored_lines = list(stored.lines.order_by("sort_order"))
        self.assertEqual([row.crm_product_line_id for row in stored_lines], ["SPLIT-A", "SPLIT-B"])
        self.assertEqual(str(stored_lines[0].shipped_quantity), "1.125")
        self.assertEqual(stored_lines[0].crm_product_id, "SPLIT-PRODUCT-1")
        self.assertEqual(stored_lines[0].source_contract_line_id, "LINE-1")

        ledger_response = self.request("GET", "shipments", {"contractId": order["id"]})
        self.assertEqual(self.payload(ledger_response)["total"], 1)
        summary_response = self.request("GET", "shipment-contracts", {"contractId": order["id"]})
        products = self.payload(summary_response)["items"][0]["shipmentProducts"]
        self.assertEqual(products[0]["shippedQuantity"], 1.125)
        self.assertEqual(products[0]["remainingQuantity"], 5.0)
        self.assertEqual(products[1]["shippedQuantity"], 2.345)
        self.assertEqual(products[1]["remainingQuantity"], 1.53)

        excessive_precision = self.request("POST", "shipments", {
            **payload,
            "items": [{"splitProductLineId": "SPLIT-A", "quantity": 0.0001}],
        })
        self.assertEqual(excessive_precision.status_code, 400, self.payload(excessive_precision))
        self.assertIn("三位小数", self.payload(excessive_precision)["error"])

    def test_active_shipment_protects_split_row_until_shipment_is_void(self):
        order = self.create_order(order_no="SO-SPLIT-PROTECT", quantity=2.5)
        split = self.split_product_row(row_id="SPLIT-PROTECTED", product_name="已发拆单产品")
        split["quantity"] = 2.5
        order = self.save_split_rows(order, [split])
        order = self.lock_order(order, quantity=2.5)
        shipment_response = self.request("POST", "shipments", {
            "contractId": order["id"],
            "shipmentDate": "2026-09-04",
            "items": [{"splitProductLineId": "SPLIT-PROTECTED", "quantity": 1.25}],
        })
        self.assertEqual(shipment_response.status_code, 201, self.payload(shipment_response))
        shipment = self.payload(shipment_response)["item"]

        deleted = self.request("PUT", f"contracts/{order['id']}", {
            "action": "save_split_products",
            "splitProductLines": [],
            "updatedAt": order["updatedAt"],
        })
        self.assertEqual(deleted.status_code, 409, self.payload(deleted))
        self.assertEqual(self.payload(deleted)["code"], "SPLIT_PRODUCT_HAS_SHIPMENTS")

        reduced = dict(split)
        reduced["quantity"] = 1.249
        reduced_response = self.request("PUT", f"contracts/{order['id']}", {
            "action": "save_split_products",
            "splitProductLines": [reduced],
            "updatedAt": order["updatedAt"],
        })
        self.assertEqual(reduced_response.status_code, 409, self.payload(reduced_response))
        self.assertEqual(
            self.payload(reduced_response)["code"],
            "SPLIT_PRODUCT_QUANTITY_BELOW_SHIPPED",
        )

        equal = dict(split)
        equal["quantity"] = 1.25
        equal_response = self.request("PUT", f"contracts/{order['id']}", {
            "action": "save_split_products",
            "splitProductLines": [equal],
            "updatedAt": order["updatedAt"],
        })
        self.assertEqual(equal_response.status_code, 200, self.payload(equal_response))
        order = self.payload(equal_response)["item"]
        self.assertTrue(order["contractLocked"])
        self.assertFalse(order["splitLocked"])

        voided = self.request("DELETE", f"shipments/{shipment['id']}")
        self.assertEqual(voided.status_code, 200, self.payload(voided))
        released = self.request("PUT", f"contracts/{order['id']}", {
            "action": "save_split_products",
            "splitProductLines": [],
            "updatedAt": order["updatedAt"],
        })
        self.assertEqual(released.status_code, 200, self.payload(released))
        released_order = self.payload(released)["item"]
        self.assertEqual(released_order["splitProductLines"], [])
        self.assertTrue(released_order["contractLocked"])
        self.assertFalse(released_order["splitLocked"])

    def test_legacy_contract_line_shipment_maps_once_to_the_unsplit_fallback(self):
        order = self.create_order(order_no="SO-SHIP-LEGACY-FALLBACK", quantity=10)
        order = self.lock_order(order, quantity=10)
        self.create_contract_line_shipment(order, quantity="4.125")

        summary_response = self.request("GET", "shipment-contracts", {"contractId": order["id"]})
        self.assertEqual(summary_response.status_code, 200, self.payload(summary_response))
        summary = self.payload(summary_response)["items"][0]
        self.assertTrue(summary["canShip"])
        self.assertFalse(summary["requiresShipmentReconciliation"])
        self.assertEqual(summary["shippedProductQuantity"], 4.125)
        self.assertEqual(summary["remainingProductQuantity"], 5.875)
        fallback = summary["shipmentProducts"][0]
        self.assertEqual(fallback["splitProductLineId"], "contract-fallback-LINE-1")
        self.assertEqual(fallback["shippedQuantity"], 4.125)
        self.assertEqual(fallback["remainingQuantity"], 5.875)

        overage = self.request("POST", "shipments", {
            "contractId": order["id"],
            "shipmentDate": "2026-09-04",
            "items": [{"splitProductLineId": fallback["splitProductLineId"], "quantity": 5.876}],
        })
        self.assertEqual(overage.status_code, 409, self.payload(overage))
        self.assertEqual(self.payload(overage)["code"], "SHIPMENT_QUANTITY_EXCEEDED")

    def test_ambiguous_legacy_shipment_requires_reconciliation_before_split_shipping(self):
        order = self.create_order(order_no="SO-SHIP-LEGACY-SPLIT", quantity=10)
        first = self.split_product_row(row_id="SPLIT-LEGACY-A", product_name="历史拆单甲", quantity=6)
        second = self.split_product_row(row_id="SPLIT-LEGACY-B", product_name="历史拆单乙", quantity=4)
        order = self.save_split_rows(order, [first, second])
        order = self.lock_order(order, quantity=10)
        legacy = self.create_contract_line_shipment(order, quantity="2.000")

        summary_response = self.request("GET", "shipment-contracts", {"contractId": order["id"]})
        summary = self.payload(summary_response)["items"][0]
        self.assertFalse(summary["canShip"])
        self.assertTrue(summary["requiresShipmentReconciliation"])
        self.assertIn("历史发货", summary["shipmentDisabledReason"])
        self.assertEqual(summary["shippedProductQuantity"], 0.0)

        blocked = self.request("POST", "shipments", {
            "contractId": order["id"],
            "shipmentDate": "2026-09-04",
            "items": [{"splitProductLineId": "SPLIT-LEGACY-A", "quantity": 1}],
        })
        self.assertEqual(blocked.status_code, 409, self.payload(blocked))
        self.assertEqual(self.payload(blocked)["code"], "LEGACY_SHIPMENT_MAPPING_REQUIRED")

        legacy.lines.update(
            crm_product_line_id="SPLIT-LEGACY-A",
            source_contract_line_id="LINE-1",
        )
        reconciled_response = self.request("GET", "shipment-contracts", {"contractId": order["id"]})
        reconciled = self.payload(reconciled_response)["items"][0]
        self.assertTrue(reconciled["canShip"])
        self.assertFalse(reconciled["requiresShipmentReconciliation"])
        self.assertEqual(reconciled["shippedProductQuantity"], 2.0)
        self.assertEqual(reconciled["shipmentProducts"][0]["shippedQuantity"], 2.0)
        self.assertEqual(reconciled["shipmentProducts"][1]["shippedQuantity"], 0.0)

    def test_scaled_single_split_product_does_not_guess_legacy_quantity_conversion(self):
        order = self.create_order(order_no="SO-SHIP-LEGACY-SCALED", quantity=10)
        scaled = self.split_product_row(
            row_id="SPLIT-LEGACY-SCALED",
            product_name="比例拆单产品",
            quantity=20,
        )
        scaled["perUnitQuantity"] = 2
        order = self.save_split_rows(order, [scaled])
        order = self.lock_order(order, quantity=10)
        self.create_contract_line_shipment(order, quantity="6.000")

        summary_response = self.request("GET", "shipment-contracts", {"contractId": order["id"]})
        summary = self.payload(summary_response)["items"][0]
        self.assertFalse(summary["canShip"])
        self.assertTrue(summary["requiresShipmentReconciliation"])
        self.assertEqual(summary["shippedProductQuantity"], 0.0)

        blocked = self.request("POST", "shipments", {
            "contractId": order["id"],
            "shipmentDate": "2026-09-04",
            "items": [{"splitProductLineId": "SPLIT-LEGACY-SCALED", "quantity": 14}],
        })
        self.assertEqual(blocked.status_code, 409, self.payload(blocked))
        self.assertEqual(self.payload(blocked)["code"], "LEGACY_SHIPMENT_MAPPING_REQUIRED")

    def test_unmatched_legacy_shipment_blocks_new_shipping_instead_of_being_ignored(self):
        order = self.create_order(order_no="SO-SHIP-LEGACY-UNMATCHED", quantity=10)
        order = self.lock_order(order, quantity=10)
        legacy = self.create_contract_line_shipment(order, quantity="1.000")
        legacy.lines.update(
            crm_product_line_id="REMOVED-CONTRACT-LINE",
            source_contract_line_id="REMOVED-CONTRACT-LINE",
        )

        summary_response = self.request("GET", "shipment-contracts", {"contractId": order["id"]})
        summary = self.payload(summary_response)["items"][0]
        self.assertFalse(summary["canShip"])
        self.assertTrue(summary["requiresShipmentReconciliation"])

        blocked = self.request("POST", "shipments", {
            "contractId": order["id"],
            "shipmentDate": "2026-09-04",
            "items": [{"splitProductLineId": "contract-fallback-LINE-1", "quantity": 1}],
        })
        self.assertEqual(blocked.status_code, 409, self.payload(blocked))
        self.assertEqual(self.payload(blocked)["code"], "LEGACY_SHIPMENT_MAPPING_REQUIRED")

    def test_proxy_permissions_use_effective_user_and_keep_actor_for_shipment_audit(self):
        order = self.create_order(order_no="SO-SHIP-PROXY", quantity=2)
        order = self.lock_order(order, quantity=2)
        payload = {
            "contractId": order["id"],
            "shipmentDate": "2026-09-04",
            "items": [{"splitProductLineId": "contract-fallback-LINE-1", "quantity": 1}],
        }

        denied = self.request(
            "POST",
            "shipments",
            payload,
            user_id="unrelated-user",
            actor_user_id="user-1",
            actor_name="系统管理员",
            is_proxy=True,
            can_use_system_admin=False,
        )
        self.assertEqual(denied.status_code, 403, self.payload(denied))

        allowed = self.request(
            "POST",
            "shipments",
            payload,
            user_id="user-1",
            actor_user_id="platform-admin",
            actor_name="系统管理员",
            is_proxy=True,
            can_use_system_admin=False,
        )
        self.assertEqual(allowed.status_code, 201, self.payload(allowed))
        saved = self.payload(allowed)["item"]
        self.assertEqual(saved["createdBy"], "platform-admin")
        self.assertEqual(saved["createdByName"], "系统管理员")

    def test_invoice_and_payment_allocations_enforce_independent_order_balances(self):
        order = self.create_order(amount=100)
        order_id = order["id"]
        common = {
            "customerId": "CUSTOMER-1",
            "customerName": "测试学校",
            "companyEntityId": "ENTITY-1",
            "companyName": "迈杰教育",
            "companyBusinessInfo": {"id": "ENTITY-1", "taxNumber": "9133"},
            "nonContractAmount": 0,
        }
        invoice_payload = {
            **common,
            "invoiceType": "增值税专用发票",
            "contractItems": [{"contractId": order_id, "amount": 60}],
        }
        invoice = self.request("POST", "invoice-applications", invoice_payload)
        self.assertEqual(invoice.status_code, 201, self.payload(invoice))
        invoice_item = self.payload(invoice)["item"]
        invoice_overage = self.request("POST", "invoice-applications", {
            **invoice_payload,
            "contractItems": [{"contractId": order_id, "amount": 50}],
        })
        self.assertEqual(invoice_overage.status_code, 400)

        voided = self.request("PUT", f"invoice-applications/{invoice_item['id']}", {
            "status": "已作废",
            "updatedAt": invoice_item["updatedAt"],
        })
        self.assertEqual(voided.status_code, 200, self.payload(voided))
        full_invoice = self.request("POST", "invoice-applications", {
            **invoice_payload,
            "contractItems": [{"contractId": order_id, "amount": 100}],
        })
        self.assertEqual(full_invoice.status_code, 201, self.payload(full_invoice))

        payment_payload = {
            **common,
            "paymentMethod": "银行转账",
            "paymentDate": "2026-09-02",
            "paymentNumber": "PAY-001",
            "contractItems": [{"contractId": order_id, "amount": 70}],
        }
        payment = self.request("POST", "payment-records", payment_payload)
        self.assertEqual(payment.status_code, 201, self.payload(payment))
        payment_overage = self.request("POST", "payment-records", {
            **payment_payload,
            "paymentNumber": "PAY-002",
            "contractItems": [{"contractId": order_id, "amount": 31}],
        })
        self.assertEqual(payment_overage.status_code, 400)
        self.assertEqual(SalesInvoiceRecord.objects.count(), 2)
        self.assertEqual(SalesPaymentRecord.objects.count(), 1)

    def test_order_finance_progress_counts_only_completed_active_allocations(self):
        order = self.create_order(order_no="SO-FINANCE-PROGRESS", amount=200)
        self.assertEqual(order["invoiceCompletedAmount"], 0.0)
        self.assertEqual(order["invoicePendingAmount"], 0.0)
        self.assertEqual(order["paymentCompletedAmount"], 0.0)
        self.assertEqual(order["expenseCompletedAmount"], 0.0)
        stored_order = SalesOrderRecord.objects.get(pk=order["id"])
        other_order = SalesOrderRecord.objects.get(
            pk=self.create_order(order_no="SO-FINANCE-PROGRESS-OTHER", amount=200)["id"]
        )

        def add_invoice(status, amount):
            invoice = SalesInvoiceRecord.objects.create(
                status=status,
                total_amount=Decimal(amount),
            )
            SalesInvoiceAllocation.objects.create(
                invoice=invoice,
                order=stored_order,
                amount=Decimal(amount),
            )

        def add_payment(status, amount):
            payment = SalesPaymentRecord.objects.create(
                status=status,
                total_amount=Decimal(amount),
            )
            SalesPaymentAllocation.objects.create(
                payment=payment,
                order=stored_order,
                amount=Decimal(amount),
            )

        def add_expense(total, allocations, *, deleted=False):
            expense = SalesExpenseRecord.objects.create(
                name="订单费用",
                expense_date=date(2026, 9, 4),
                total_amount=Decimal(total),
                status=SalesExpenseRecord.STATUS_ARCHIVED,
                deleted_at=timezone.now() if deleted else None,
            )
            for allocation_order, amount in allocations:
                SalesExpenseAllocation.objects.create(
                    expense=expense,
                    target_level=SalesExpenseAllocation.TARGET_ORDER,
                    order=allocation_order,
                    amount=Decimal(amount),
                )

        add_invoice(SalesInvoiceRecord.STATUS_APPLICATION, "10")
        add_invoice(SalesInvoiceRecord.STATUS_ISSUED, "20")
        add_invoice(SalesInvoiceRecord.STATUS_ISSUED, "30")
        add_invoice(SalesInvoiceRecord.STATUS_VOID, "40")
        add_payment(SalesPaymentRecord.STATUS_RECEIVED, "15")
        add_payment(SalesPaymentRecord.STATUS_RECEIVED, "25")
        add_payment(SalesPaymentRecord.STATUS_VOID, "35")
        add_expense("60", [(stored_order, "40"), (other_order, "20")])
        add_expense("15.50", [(stored_order, "15.50")])
        add_expense("90", [(stored_order, "90")], deleted=True)

        detail_response = self.request("GET", f"contracts/{order['id']}")
        self.assertEqual(detail_response.status_code, 200, self.payload(detail_response))
        detail = self.payload(detail_response)["item"]
        self.assertEqual(detail["invoiceCompletedAmount"], 50.0)
        self.assertEqual(detail["invoicePendingAmount"], 10.0)
        self.assertEqual(detail["invoiceProgressPercent"], 25.0)
        self.assertEqual(detail["paymentCompletedAmount"], 40.0)
        self.assertEqual(detail["paymentProgressPercent"], 20.0)
        self.assertEqual(detail["expenseCompletedAmount"], 55.5)
        self.assertEqual(detail["expenseProgressPercent"], 27.75)

        with CaptureQueriesContext(connection) as captured_queries:
            list_response = self.request("GET", "shipment-contracts")
        self.assertEqual(list_response.status_code, 200, self.payload(list_response))
        expense_queries = [
            query["sql"]
            for query in captured_queries.captured_queries
            if "production_sales_expense_allocations" in query["sql"]
        ]
        self.assertEqual(len(expense_queries), 1, expense_queries)
        summaries = self.payload(list_response)["items"]
        summary = next(item for item in summaries if item["id"] == order["id"])
        other_summary = next(item for item in summaries if item["id"] == str(other_order.id))
        self.assertEqual(summary["invoiceCompletedAmount"], 50.0)
        self.assertEqual(summary["invoicePendingAmount"], 10.0)
        self.assertEqual(summary["invoiceProgressPercent"], 25.0)
        self.assertEqual(summary["paymentCompletedAmount"], 40.0)
        self.assertEqual(summary["paymentProgressPercent"], 20.0)
        self.assertEqual(summary["expenseCompletedAmount"], 55.5)
        self.assertEqual(summary["expenseProgressPercent"], 27.75)
        self.assertEqual(other_summary["expenseCompletedAmount"], 20.0)

    def test_order_collection_progress_summaries_and_filters_use_active_local_records(self):
        not_started = self.create_order(order_no="SO-PROGRESS-NONE", amount=100, quantity=10)
        partial = self.create_order(order_no="SO-PROGRESS-PARTIAL", amount=100, quantity=10)
        completed = self.create_order(order_no="SO-PROGRESS-DONE", amount=100, quantity=10)
        zero_total = self.create_order(order_no="SO-PROGRESS-ZERO", amount=0, quantity=10)
        pending_invoice = self.create_order(order_no="SO-PROGRESS-PENDING-INVOICE", amount=100, quantity=10)
        split_started = self.create_order(order_no="SO-PROGRESS-SPLIT", amount=100, quantity=10)
        self.save_split_rows(split_started, [self.split_product_row()])

        void_shipment = self.create_contract_line_shipment(not_started, quantity=9)
        void_shipment.status = SalesShipmentRecord.STATUS_VOID
        void_shipment.save(update_fields=["status", "updated_at"])
        self.create_contract_line_shipment(partial, quantity=4)
        self.create_contract_line_shipment(completed, quantity=12)

        stored = {
            item["contractNo"]: SalesOrderRecord.objects.get(pk=item["id"])
            for item in (not_started, partial, completed, zero_total, pending_invoice)
        }

        def add_invoice(order_no, status, amount):
            invoice = SalesInvoiceRecord.objects.create(status=status, total_amount=Decimal(amount))
            SalesInvoiceAllocation.objects.create(
                invoice=invoice,
                order=stored[order_no],
                amount=Decimal(amount),
            )

        def add_payment(order_no, status, amount):
            payment = SalesPaymentRecord.objects.create(status=status, total_amount=Decimal(amount))
            SalesPaymentAllocation.objects.create(
                payment=payment,
                order=stored[order_no],
                amount=Decimal(amount),
            )

        add_invoice("SO-PROGRESS-NONE", SalesInvoiceRecord.STATUS_VOID, "90")
        add_invoice("SO-PROGRESS-PARTIAL", SalesInvoiceRecord.STATUS_ISSUED, "25")
        add_invoice("SO-PROGRESS-DONE", SalesInvoiceRecord.STATUS_ISSUED, "125")
        add_invoice("SO-PROGRESS-ZERO", SalesInvoiceRecord.STATUS_ISSUED, "10")
        add_invoice("SO-PROGRESS-PENDING-INVOICE", SalesInvoiceRecord.STATUS_APPLICATION, "15")
        add_payment("SO-PROGRESS-NONE", SalesPaymentRecord.STATUS_VOID, "90")
        add_payment("SO-PROGRESS-PARTIAL", SalesPaymentRecord.STATUS_RECEIVED, "30")
        add_payment("SO-PROGRESS-DONE", SalesPaymentRecord.STATUS_RECEIVED, "100")

        active_expense = SalesExpenseRecord.objects.create(
            name="有效订单费用",
            expense_date=date(2026, 9, 5),
            total_amount=Decimal("12.50"),
        )
        SalesExpenseAllocation.objects.create(
            expense=active_expense,
            target_level=SalesExpenseAllocation.TARGET_ORDER,
            order=stored["SO-PROGRESS-PARTIAL"],
            amount=Decimal("12.50"),
        )
        deleted_expense = SalesExpenseRecord.objects.create(
            name="已删除订单费用",
            expense_date=date(2026, 9, 5),
            total_amount=Decimal("80"),
            deleted_at=timezone.now(),
        )
        SalesExpenseAllocation.objects.create(
            expense=deleted_expense,
            target_level=SalesExpenseAllocation.TARGET_ORDER,
            order=stored["SO-PROGRESS-NONE"],
            amount=Decimal("80"),
        )

        response = self.request("GET", "contracts", {
            "pageSize": 100,
            "includeWorkflowOverview": 1,
        })
        self.assertEqual(response.status_code, 200, self.payload(response))
        expected_workflow_overview = {
            "contract": 5,
            "split": 1,
            "production": 0,
            "shipping": 2,
            "invoice": 4,
            "payment": 2,
            "expense": 1,
            "archive": 0,
        }
        self.assertEqual(
            self.payload(response)["workflowInProgressCounts"],
            expected_workflow_overview,
        )
        expected_workflow_stage_orders = {
            "contract": {
                "SO-PROGRESS-NONE",
                "SO-PROGRESS-PARTIAL",
                "SO-PROGRESS-DONE",
                "SO-PROGRESS-ZERO",
                "SO-PROGRESS-PENDING-INVOICE",
            },
            "split": {"SO-PROGRESS-SPLIT"},
            "production": set(),
            "shipping": {"SO-PROGRESS-PARTIAL", "SO-PROGRESS-DONE"},
            "invoice": {
                "SO-PROGRESS-DONE",
                "SO-PROGRESS-PARTIAL",
                "SO-PROGRESS-ZERO",
                "SO-PROGRESS-PENDING-INVOICE",
            },
            "payment": {"SO-PROGRESS-PARTIAL", "SO-PROGRESS-DONE"},
            "expense": {"SO-PROGRESS-PARTIAL"},
            "archive": set(),
        }
        for stage, expected_order_nos in expected_workflow_stage_orders.items():
            with self.subTest(workflow_in_progress_stage=stage):
                stage_response = self.request("GET", "contracts", {
                    "workflowInProgressStage": stage,
                    "includeWorkflowOverview": 1,
                    "pageSize": 100,
                })
                self.assertEqual(
                    stage_response.status_code,
                    200,
                    self.payload(stage_response),
                )
                stage_payload = self.payload(stage_response)
                self.assertEqual(stage_payload["total"], len(expected_order_nos))
                self.assertEqual(
                    {item["contractNo"] for item in stage_payload["items"]},
                    expected_order_nos,
                )
                self.assertEqual(
                    stage_payload["workflowInProgressCounts"],
                    expected_workflow_overview,
                    "stage drill-down must use the same global overview snapshot",
                )

        invalid_workflow_stage = self.request("GET", "contracts", {
            "workflowInProgressStage": "invalid",
        })
        self.assertEqual(invalid_workflow_stage.status_code, 400)
        self.assertEqual(self.payload(invalid_workflow_stage)["code"], "INVALID_FILTER")

        paged_stage_response = self.request("GET", "contracts", {
            "workflowInProgressStage": "invoice",
            "contractAmount": "100",
            "includeWorkflowOverview": 1,
            "page": 2,
            "pageSize": 1,
        })
        self.assertEqual(
            paged_stage_response.status_code,
            200,
            self.payload(paged_stage_response),
        )
        paged_stage_payload = self.payload(paged_stage_response)
        self.assertEqual(paged_stage_payload["total"], 3)
        self.assertEqual(paged_stage_payload["page"], 2)
        self.assertEqual(len(paged_stage_payload["items"]), 1)
        self.assertIn(
            paged_stage_payload["items"][0]["contractNo"],
            {"SO-PROGRESS-PARTIAL", "SO-PROGRESS-PENDING-INVOICE", "SO-PROGRESS-DONE"},
        )
        self.assertEqual(
            paged_stage_payload["workflowInProgressCounts"],
            expected_workflow_overview,
            "workflow overview must remain global under stage, field, and page filters",
        )
        summaries = {
            item["contractNo"]: item
            for item in self.payload(response)["items"]
            if item["contractNo"].startswith("SO-PROGRESS-")
        }
        self.assertEqual(summaries["SO-PROGRESS-NONE"]["shippedProductQuantity"], 0.0)
        self.assertEqual(summaries["SO-PROGRESS-NONE"]["expenseCompletedAmount"], 0.0)
        self.assertEqual(summaries["SO-PROGRESS-PARTIAL"]["shipmentProgressPercent"], 40.0)
        self.assertEqual(summaries["SO-PROGRESS-PARTIAL"]["invoiceProgressPercent"], 25.0)
        self.assertEqual(summaries["SO-PROGRESS-PARTIAL"]["paymentProgressPercent"], 30.0)
        self.assertEqual(summaries["SO-PROGRESS-PARTIAL"]["expenseProgressPercent"], 12.5)
        self.assertEqual(summaries["SO-PROGRESS-DONE"]["shippedProductQuantity"], 12.0)
        self.assertEqual(summaries["SO-PROGRESS-DONE"]["remainingProductQuantity"], 0.0)
        self.assertEqual(summaries["SO-PROGRESS-DONE"]["shipmentProgressPercent"], 120.0)
        self.assertEqual(summaries["SO-PROGRESS-DONE"]["invoiceProgressPercent"], 125.0)
        self.assertEqual(summaries["SO-PROGRESS-ZERO"]["invoiceProgressPercent"], 0.0)
        self.assertEqual(summaries["SO-PROGRESS-PENDING-INVOICE"]["invoiceCompletedAmount"], 0.0)
        self.assertEqual(summaries["SO-PROGRESS-PENDING-INVOICE"]["invoicePendingAmount"], 15.0)

        expected = {
            "shipmentProgress": {
                "not_started": {"SO-PROGRESS-NONE", "SO-PROGRESS-ZERO", "SO-PROGRESS-PENDING-INVOICE"},
                "in_progress": {"SO-PROGRESS-PARTIAL"},
                "completed": {"SO-PROGRESS-DONE"},
            },
            "invoiceProgress": {
                "not_started": {"SO-PROGRESS-NONE"},
                "in_progress": {
                    "SO-PROGRESS-PARTIAL",
                    "SO-PROGRESS-ZERO",
                    "SO-PROGRESS-PENDING-INVOICE",
                },
                "completed": {"SO-PROGRESS-DONE"},
            },
            "paymentProgress": {
                "not_started": {
                    "SO-PROGRESS-NONE",
                    "SO-PROGRESS-ZERO",
                    "SO-PROGRESS-PENDING-INVOICE",
                },
                "in_progress": {"SO-PROGRESS-PARTIAL"},
                "completed": {"SO-PROGRESS-DONE"},
            },
            "expensePresence": {
                "none": {
                    "SO-PROGRESS-NONE",
                    "SO-PROGRESS-DONE",
                    "SO-PROGRESS-ZERO",
                    "SO-PROGRESS-PENDING-INVOICE",
                },
                "present": {"SO-PROGRESS-PARTIAL"},
            },
        }
        all_progress_ids = {
            item["id"]
            for item in (not_started, partial, completed, zero_total, pending_invoice)
        }
        for parameter, values in expected.items():
            for value, expected_order_nos in values.items():
                with self.subTest(parameter=parameter, value=value):
                    filtered = self.payload(self.request("GET", "contracts", {
                        parameter: value,
                        "pageSize": 100,
                    }))
                    actual = {
                        item["contractNo"]
                        for item in filtered["items"]
                        if item["id"] in all_progress_ids
                    }
                    self.assertEqual(actual, expected_order_nos)

        composed = self.payload(self.request("GET", "contracts", {
            "shipmentProgress": "in_progress",
            "invoiceProgress": "in_progress",
            "paymentProgress": "in_progress",
            "expensePresence": "present",
            "includeWorkflowOverview": 1,
            "page": 1,
            "pageSize": 1,
        }))
        self.assertEqual(composed["total"], 1)
        self.assertEqual(composed["items"][0]["id"], partial["id"])
        self.assertEqual(
            composed["workflowInProgressCounts"],
            expected_workflow_overview,
            "workflow overview must remain global when the order table is filtered and paged",
        )
        for parameter in expected:
            invalid = self.request("GET", "contracts", {parameter: "invalid"})
            self.assertEqual(invalid.status_code, 400, parameter)
            self.assertEqual(self.payload(invalid)["code"], "INVALID_FILTER")

    def test_order_collection_summary_query_count_does_not_scale_with_page_rows(self):
        for index in range(5):
            SalesOrderRecord.objects.create(
                order_no=f"SO-QUERY-SMALL-{index}",
                project_name=f"查询数测试{index}",
                buyer_name="查询数甲方",
                contract_amount=Decimal("100"),
                created_by_id="user-1",
            )

        with CaptureQueriesContext(connection) as small_queries:
            small_response = self.request("GET", "contracts", {
                "includeWorkflowOverview": 1,
                "workflowInProgressStage": "contract",
                "pageSize": 100,
            })
        self.assertEqual(small_response.status_code, 200, self.payload(small_response))
        self.assertIn("workflowInProgressCounts", self.payload(small_response))

        for index in range(20):
            SalesOrderRecord.objects.create(
                order_no=f"SO-QUERY-LARGE-{index}",
                project_name=f"查询数测试扩展{index}",
                buyer_name="查询数甲方",
                contract_amount=Decimal("100"),
                created_by_id="user-1",
            )

        with CaptureQueriesContext(connection) as large_queries:
            large_response = self.request("GET", "contracts", {
                "includeWorkflowOverview": 1,
                "workflowInProgressStage": "contract",
                "pageSize": 100,
            })
        self.assertEqual(large_response.status_code, 200, self.payload(large_response))
        self.assertEqual(len(small_queries), len(large_queries))

    def test_workflow_overview_respects_locked_archived_and_deleted_orders(self):
        active_contract = self.create_order(order_no="SO-OVERVIEW-ACTIVE-CONTRACT")

        locked_contract = self.create_order(order_no="SO-OVERVIEW-LOCKED-CONTRACT")
        self.lock_order(locked_contract)

        active_split = self.create_order(order_no="SO-OVERVIEW-ACTIVE-SPLIT")
        active_split = self.lock_order(active_split)
        self.save_split_rows(active_split, [
            self.split_product_row(row_id="SPLIT-OVERVIEW-ACTIVE"),
        ])

        locked_split = self.create_order(order_no="SO-OVERVIEW-LOCKED-SPLIT")
        locked_split = self.lock_order(locked_split)
        locked_split = self.save_split_rows(locked_split, [
            self.split_product_row(row_id="SPLIT-OVERVIEW-LOCKED"),
        ])
        locked_split_response = self.request("PUT", f"contracts/{locked_split['id']}", {
            "action": "lock_split_products",
            "updatedAt": locked_split["updatedAt"],
        })
        self.assertEqual(
            locked_split_response.status_code,
            200,
            self.payload(locked_split_response),
        )

        archived = self.create_order(order_no="SO-OVERVIEW-ARCHIVED")
        archived = self.lock_order(archived)
        archived_response = self.request("PUT", f"contracts/{archived['id']}", {
            "action": "archive_contract",
            "updatedAt": archived["updatedAt"],
        })
        self.assertEqual(archived_response.status_code, 200, self.payload(archived_response))

        deleted = self.create_order(order_no="SO-OVERVIEW-DELETED")
        deleted = self.save_split_rows(deleted, [
            self.split_product_row(row_id="SPLIT-OVERVIEW-DELETED"),
        ])
        self.create_contract_line_shipment(deleted, quantity=1)
        deleted_order = SalesOrderRecord.objects.get(pk=deleted["id"])
        deleted_invoice = SalesInvoiceRecord.objects.create(
            status=SalesInvoiceRecord.STATUS_APPLICATION,
            total_amount=Decimal("10"),
        )
        SalesInvoiceAllocation.objects.create(
            invoice=deleted_invoice,
            order=deleted_order,
            amount=Decimal("10"),
        )
        deleted_payment = SalesPaymentRecord.objects.create(
            status=SalesPaymentRecord.STATUS_RECEIVED,
            total_amount=Decimal("10"),
        )
        SalesPaymentAllocation.objects.create(
            payment=deleted_payment,
            order=deleted_order,
            amount=Decimal("10"),
        )
        deleted_expense = SalesExpenseRecord.objects.create(
            name="已删除订单费用",
            expense_date=date(2026, 9, 6),
            total_amount=Decimal("10"),
        )
        SalesExpenseAllocation.objects.create(
            expense=deleted_expense,
            target_level=SalesExpenseAllocation.TARGET_ORDER,
            order=deleted_order,
            amount=Decimal("10"),
        )
        deleted_order.deleted_at = timezone.now()
        deleted_order.save(update_fields=["deleted_at", "updated_at"])

        response = self.request("GET", "contracts", {
            "includeWorkflowOverview": 1,
            "page": 1,
            "pageSize": 1,
        })
        self.assertEqual(response.status_code, 200, self.payload(response))
        self.assertEqual(
            self.payload(response)["workflowInProgressCounts"],
            {
                "contract": 1,
                "split": 1,
                "production": 0,
                "shipping": 0,
                "invoice": 0,
                "payment": 0,
                "expense": 0,
                "archive": 0,
            },
        )

    def test_invoice_collection_filters_by_contract_with_composed_filters_and_paging(self):
        first_order = self.create_order(order_no="SO-FINANCE-A", amount=100)
        second_order = self.create_order(order_no="SO-FINANCE-B", amount=100)
        common = {
            "customerId": "CUSTOMER-1",
            "customerName": "测试学校",
            "companyEntityId": "ENTITY-1",
            "companyName": "迈杰教育",
            "invoiceType": "增值税专用发票",
        }
        first_response = self.request("POST", "invoice-applications", {
            **common,
            "note": "合同甲专项筛选",
            "contractItems": [{"contractId": first_order["id"], "amount": 20}],
        })
        second_response = self.request("POST", "invoice-applications", {
            **common,
            "note": "合同乙专项筛选",
            "contractItems": [{"contractId": second_order["id"], "amount": 20}],
        })
        self.assertEqual(first_response.status_code, 201, self.payload(first_response))
        self.assertEqual(second_response.status_code, 201, self.payload(second_response))
        first_invoice = SalesInvoiceRecord.objects.get(pk=self.payload(first_response)["item"]["id"])

        filtered_response = self.request("GET", "invoice-applications", {
            "contractId": first_order["id"],
            "customerId": "CUSTOMER-1",
            "status": SalesInvoiceRecord.STATUS_APPLICATION,
            "q": "合同甲专项筛选",
            "page": 1,
            "pageSize": 1,
        })
        self.assertEqual(filtered_response.status_code, 200, self.payload(filtered_response))
        filtered = self.payload(filtered_response)
        self.assertEqual(filtered["total"], 1)
        self.assertEqual(len(filtered["items"]), 1)
        self.assertEqual(filtered["items"][0]["id"], str(first_invoice.id))

        second = self.payload(self.request("GET", "invoice-applications", {
            "contractId": second_order["id"],
        }))
        self.assertEqual(second["total"], 1)
        self.assertEqual(second["items"][0]["id"], self.payload(second_response)["item"]["id"])

        missing = self.payload(self.request("GET", "invoice-applications", {
            "contractId": "missing-contract",
        }))
        self.assertEqual(missing["items"], [])
        self.assertEqual(missing["total"], 0)

    def test_invoice_collection_contract_filter_keeps_void_records(self):
        linked_order = self.create_order(order_no="SO-INVOICE-LINKED", amount=100)
        common = {
            "customerId": "CUSTOMER-1",
            "customerName": "测试学校",
            "companyEntityId": "ENTITY-1",
            "companyName": "迈杰教育",
            "invoiceType": "增值税专用发票",
        }
        linked_response = self.request("POST", "invoice-applications", {
            **common,
            "note": "已作废发票仍应显示",
            "contractItems": [{"contractId": linked_order["id"], "amount": 20}],
        })
        self.assertEqual(linked_response.status_code, 201, self.payload(linked_response))

        linked_item = self.payload(linked_response)["item"]
        void_response = self.request("PUT", f"invoice-applications/{linked_item['id']}", {
            "status": SalesInvoiceRecord.STATUS_VOID,
            "updatedAt": linked_item["updatedAt"],
        })
        self.assertEqual(void_response.status_code, 200, self.payload(void_response))

        default_filtered = self.payload(self.request("GET", "invoice-applications", {
            "contractId": linked_order["id"],
        }))
        self.assertEqual(default_filtered["total"], 1)
        self.assertEqual(default_filtered["items"][0]["id"], linked_item["id"])
        self.assertEqual(default_filtered["items"][0]["status"], SalesInvoiceRecord.STATUS_VOID)

        void_filtered = self.payload(self.request("GET", "invoice-applications", {
            "contractId": linked_order["id"],
            "customerId": "CUSTOMER-1",
            "status": SalesInvoiceRecord.STATUS_VOID,
            "q": "已作废发票仍应显示",
        }))
        self.assertEqual(void_filtered["total"], 1)
        self.assertEqual(void_filtered["items"][0]["id"], linked_item["id"])
        self.assertEqual(void_filtered["items"][0]["status"], SalesInvoiceRecord.STATUS_VOID)

    def test_payment_collection_contract_filter_keeps_void_records(self):
        linked_order = self.create_order(order_no="SO-PAYMENT-LINKED", amount=100)
        common = {
            "customerId": "CUSTOMER-1",
            "customerName": "测试学校",
            "companyEntityId": "ENTITY-1",
            "companyName": "迈杰教育",
            "paymentMethod": "银行转账",
            "paymentDate": "2026-09-05",
        }
        linked_response = self.request("POST", "payment-records", {
            **common,
            "paymentNumber": "PAY-LINKED",
            "note": "已作废仍应显示",
            "contractItems": [{"contractId": linked_order["id"], "amount": 20}],
        })
        self.assertEqual(linked_response.status_code, 201, self.payload(linked_response))

        linked_item = self.payload(linked_response)["item"]
        void_response = self.request("PUT", f"payment-records/{linked_item['id']}", {
            "status": SalesPaymentRecord.STATUS_VOID,
            "updatedAt": linked_item["updatedAt"],
        })
        self.assertEqual(void_response.status_code, 200, self.payload(void_response))

        void_filtered = self.payload(self.request("GET", "payment-records", {
            "contractId": linked_order["id"],
            "status": SalesPaymentRecord.STATUS_VOID,
            "q": "已作废仍应显示",
        }))
        self.assertEqual(void_filtered["total"], 1)
        self.assertEqual(void_filtered["items"][0]["id"], linked_item["id"])
        self.assertEqual(void_filtered["items"][0]["status"], SalesPaymentRecord.STATUS_VOID)

    def test_expense_collection_prefetches_children_with_constant_queries_and_stable_order(self):
        order = SalesOrderRecord.objects.get(
            pk=self.create_order(order_no="SO-EXPENSE-PREFETCH", amount=100)["id"]
        )

        def add_expense(index):
            expense = SalesExpenseRecord.objects.create(
                name=f"预取费用{index}",
                expense_date=date(2026, 9, 5),
                crm_company_entity_id="ENTITY-1",
                company_name="迈杰教育",
                total_amount=Decimal("10"),
                status=SalesExpenseRecord.STATUS_ARCHIVED,
                created_by_id="user-1",
                created_by_name="测试用户",
            )
            SalesExpenseAllocation.objects.create(
                expense=expense,
                target_level=SalesExpenseAllocation.TARGET_ORDER,
                order=order,
                amount=Decimal("10"),
            )
            SalesRecordAttachment.objects.create(
                owner_type=SalesRecordAttachment.OWNER_EXPENSE,
                expense=expense,
                name=f"费用附件{index}.pdf",
                size=1,
            )
            return expense

        add_expense(0)
        with CaptureQueriesContext(connection) as single_queries:
            single_response = self.request(
                "GET",
                "expense-records",
                {"pageSize": 100},
                can_use_system_admin=True,
            )
        self.assertEqual(single_response.status_code, 200, self.payload(single_response))

        for index in range(1, 10):
            add_expense(index)
        fixed_revision = timezone.now()
        SalesExpenseRecord.objects.update(updated_at=fixed_revision)
        with CaptureQueriesContext(connection) as many_queries:
            many_response = self.request(
                "GET",
                "expense-records",
                {"pageSize": 100},
                can_use_system_admin=True,
            )
        self.assertEqual(many_response.status_code, 200, self.payload(many_response))
        many_payload = self.payload(many_response)
        self.assertEqual(many_payload["total"], 10)
        self.assertTrue(all(len(item["allocations"]) == 1 for item in many_payload["items"]))
        self.assertTrue(all(len(item["attachments"]) == 1 for item in many_payload["items"]))
        self.assertEqual(
            [item["id"] for item in many_payload["items"]],
            sorted(item["id"] for item in many_payload["items"]),
        )
        self.assertLessEqual(len(many_queries), len(single_queries) + 1)
        allocation_queries = [
            query["sql"] for query in many_queries.captured_queries
            if "production_sales_expense_allocations" in query["sql"]
        ]
        attachment_queries = [
            query["sql"] for query in many_queries.captured_queries
            if "production_sales_attachments" in query["sql"]
        ]
        self.assertEqual(len(allocation_queries), 1, allocation_queries)
        self.assertEqual(len(attachment_queries), 1, attachment_queries)

    def test_expense_routes_scope_records_and_reject_unauthorized_order_allocations(self):
        order = self.create_order(order_no="SO-EXPENSE-PERMISSION", amount=100)
        payload = {
            "name": "权限费用",
            "expenseType": "服务费",
            "expenseDate": "2026-09-05",
            "companyEntityId": "ENTITY-1",
            "companyName": "迈杰教育",
            "totalAmount": 20,
            "allocations": [{
                "targetLevel": "contract",
                "targetId": order["id"],
                "amount": 20,
            }],
        }

        forbidden = self.request(
            "POST",
            "expense-records",
            payload,
            user_id="unrelated-user",
        )
        self.assertEqual(forbidden.status_code, 403, self.payload(forbidden))
        self.assertEqual(self.payload(forbidden)["code"], "EXPENSE_ORDER_FORBIDDEN")
        self.assertEqual(SalesExpenseRecord.objects.count(), 0)

        created_response = self.request("POST", "expense-records", payload)
        self.assertEqual(created_response.status_code, 201, self.payload(created_response))
        created = self.payload(created_response)["item"]

        unrelated_list = self.request(
            "GET",
            "expense-records",
            user_id="unrelated-user",
        )
        self.assertEqual(unrelated_list.status_code, 200, self.payload(unrelated_list))
        self.assertEqual(self.payload(unrelated_list)["total"], 0)
        self.assertEqual(
            self.request(
                "GET",
                f"expense-records/{created['id']}",
                user_id="unrelated-user",
            ).status_code,
            404,
        )
        self.assertEqual(
            self.request(
                "GET",
                f"expense-records/{created['id']}/attachments",
                user_id="unrelated-user",
            ).status_code,
            404,
        )
        denied_attachment = self.request(
            "POST",
            f"expense-records/{created['id']}/attachments",
            {
                "files": SimpleUploadedFile(
                    "forbidden-expense.pdf",
                    b"forbidden-expense",
                    content_type="application/pdf",
                ),
            },
            multipart=True,
            user_id="unrelated-user",
        )
        self.assertEqual(denied_attachment.status_code, 404, self.payload(denied_attachment))
        self.assertEqual(SalesRecordAttachment.objects.count(), 0)

        admin_list = self.request(
            "GET",
            "expense-records",
            user_id="platform-admin",
            can_use_system_admin=True,
        )
        self.assertEqual(admin_list.status_code, 200, self.payload(admin_list))
        self.assertEqual(self.payload(admin_list)["total"], 1)

        denied_access = self.request("GET", "expense-records", user_id="")
        self.assertEqual(denied_access.status_code, 403, self.payload(denied_access))
        self.assertEqual(self.payload(denied_access)["code"], "EXPENSE_ACCESS_FORBIDDEN")

    def test_proxy_expense_uses_effective_owner_and_real_actor_audit(self):
        order = self.create_order(order_no="SO-EXPENSE-PROXY", amount=100)
        proxy_args = {
            "user_id": "user-1",
            "user_name": "测试用户",
            "actor_user_id": "platform-admin",
            "actor_name": "平台管理员",
            "is_proxy": True,
            "can_use_system_admin": True,
        }
        created_response = self.request("POST", "expense-records", {
            "name": "代理登记费用",
            "expenseType": "服务费",
            "expenseDate": "2026-09-05",
            "companyEntityId": "ENTITY-1",
            "companyName": "迈杰教育",
            "totalAmount": 20,
            "allocations": [{
                "targetLevel": "contract",
                "targetId": order["id"],
                "amount": 20,
            }],
        }, **proxy_args)
        self.assertEqual(created_response.status_code, 201, self.payload(created_response))
        created = self.payload(created_response)["item"]
        self.assertTrue(created["canEdit"])
        self.assertEqual(created["ownerUserId"], "user-1")
        self.assertEqual(created["createdBy"], "platform-admin")

        stored = SalesExpenseRecord.objects.get(pk=created["id"])
        self.assertEqual(stored.owner_user_id, "user-1")
        self.assertEqual(stored.created_by_id, "platform-admin")

        uploaded = self.request(
            "POST",
            f"expense-records/{created['id']}/attachments",
            {
                "files": SimpleUploadedFile(
                    "proxy-expense.pdf",
                    b"proxy-expense",
                    content_type="application/pdf",
                ),
            },
            multipart=True,
            **proxy_args,
        )
        self.assertEqual(uploaded.status_code, 201, self.payload(uploaded))
        attachment = SalesRecordAttachment.objects.get(expense=stored)
        self.assertEqual(attachment.uploaded_by_id, "platform-admin")

    def test_allocated_salesperson_can_view_edit_and_attach_to_expense(self):
        expense = SalesExpenseRecord.objects.create(
            owner_user_id="expense-owner",
            owner_name="费用登记人",
            name="业务员承担费用",
            expense_date=date(2026, 9, 5),
            crm_company_entity_id="ENTITY-1",
            company_name="迈杰教育",
            total_amount=Decimal("20"),
            created_by_id="expense-owner",
            created_by_name="费用登记人",
        )
        SalesExpenseAllocation.objects.create(
            expense=expense,
            target_level=SalesExpenseAllocation.TARGET_SALESPERSON,
            salesperson_user_id="allocated-salesperson",
            salesperson_name="被分摊业务员",
            amount=Decimal("20"),
        )

        listed = self.request(
            "GET",
            "expense-records",
            user_id="allocated-salesperson",
            user_name="被分摊业务员",
        )
        self.assertEqual(listed.status_code, 200, self.payload(listed))
        self.assertEqual(self.payload(listed)["total"], 1)
        current = self.payload(listed)["items"][0]
        self.assertTrue(current["canEdit"])

        updated = self.request(
            "PUT",
            f"expense-records/{expense.id}",
            {"note": "业务员补充说明", "updatedAt": current["updatedAt"]},
            user_id="allocated-salesperson",
            user_name="被分摊业务员",
        )
        self.assertEqual(updated.status_code, 200, self.payload(updated))
        self.assertEqual(self.payload(updated)["item"]["note"], "业务员补充说明")

        uploaded = self.request(
            "POST",
            f"expense-records/{expense.id}/attachments",
            {
                "files": SimpleUploadedFile(
                    "salesperson-expense.pdf",
                    b"salesperson-expense",
                    content_type="application/pdf",
                ),
            },
            multipart=True,
            user_id="allocated-salesperson",
            user_name="被分摊业务员",
        )
        self.assertEqual(uploaded.status_code, 201, self.payload(uploaded))
        self.assertEqual(
            SalesRecordAttachment.objects.get(expense=expense).uploaded_by_id,
            "allocated-salesperson",
        )

    def test_expense_update_rechecks_permission_after_lock(self):
        expense = SalesExpenseRecord.objects.create(
            owner_user_id="user-1",
            owner_name="测试用户",
            name="锁后权限复核费用",
            expense_date=date(2026, 9, 5),
            crm_company_entity_id="ENTITY-1",
            company_name="迈杰教育",
            total_amount=Decimal("20"),
            created_by_id="user-1",
            created_by_name="测试用户",
        )
        with patch(
            "production_order_new_api.api.sales_records._can_edit_record",
            side_effect=[True, False],
        ) as can_edit:
            response = self.request("PUT", f"expense-records/{expense.id}", {
                "note": "不应写入",
                "updatedAt": expense.updated_at.isoformat(),
            })
        self.assertEqual(response.status_code, 403, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "EXPENSE_FORBIDDEN")
        self.assertEqual(can_edit.call_count, 2)
        expense.refresh_from_db()
        self.assertEqual(expense.note, "")

    def test_expense_create_resolves_canonical_company_and_rejects_mismatched_name(self):
        canonical_payload = {
            "items": [{
                "id": "ENTITY-CANONICAL",
                "companyName": "规范主体",
                "fullName": "规范主体有限公司",
                "taxNumber": "CANONICAL-TAX",
            }],
        }
        upstream_response = {
            "body": json.dumps(canonical_payload, ensure_ascii=False).encode("utf-8"),
            "statusCode": 200,
        }
        payload = {
            "name": "新建主体校验费用",
            "expenseType": "服务费",
            "expenseDate": "2026-09-05",
            "companyEntityId": "ENTITY-CANONICAL",
            "totalAmount": 20,
            "allocations": [],
        }

        with patch(
            "production_order_new_api.api.sales_records.proxy_crm_parity_request",
            return_value=upstream_response,
        ) as resolve_company:
            mismatch = self.request("POST", "expense-records", {
                **payload,
                "companyName": "伪造主体名",
                "companyBusinessInfo": {"taxNumber": "FORGED-TAX"},
            })
            created_response = self.request("POST", "expense-records", payload)

        self.assertEqual(mismatch.status_code, 409, self.payload(mismatch))
        self.assertEqual(self.payload(mismatch)["code"], "COMPANY_ENTITY_MISMATCH")
        self.assertEqual(created_response.status_code, 201, self.payload(created_response))
        created = self.payload(created_response)["item"]
        self.assertEqual(created["companyName"], "规范主体")
        self.assertEqual(created["companyBusinessInfo"]["fullName"], "规范主体有限公司")
        self.assertEqual(created["companyBusinessInfo"]["taxNumber"], "CANONICAL-TAX")
        self.assertEqual(resolve_company.call_count, 2)
        self.assertEqual(SalesExpenseRecord.objects.count(), 1)

    def test_expense_company_change_resolves_canonical_reference(self):
        created_response = self.request("POST", "expense-records", {
            "name": "主体切换费用",
            "expenseType": "服务费",
            "expenseDate": "2026-09-05",
            "companyEntityId": "ENTITY-A",
            "companyName": "主体A",
            "companyBusinessInfo": {"id": "ENTITY-A", "companyName": "主体A", "taxNumber": "A-TAX"},
            "totalAmount": 20,
            "allocations": [],
        })
        self.assertEqual(created_response.status_code, 201, self.payload(created_response))
        created = self.payload(created_response)["item"]

        canonical_payload = {
            "items": [{
                "id": "ENTITY-B",
                "companyName": "主体B",
                "fullName": "主体B有限公司",
                "taxNumber": "B-TAX",
            }],
        }
        upstream_response = {
            "body": json.dumps(canonical_payload, ensure_ascii=False).encode("utf-8"),
            "statusCode": 200,
        }
        with patch(
            "production_order_new_api.api.sales_records.proxy_crm_parity_request",
            return_value=upstream_response,
        ):
            mismatch = self.request("PUT", f"expense-records/{created['id']}", {
                "companyEntityId": "ENTITY-B",
                "companyName": "伪造主体名",
                "updatedAt": created["updatedAt"],
            })
        self.assertEqual(mismatch.status_code, 409, self.payload(mismatch))
        self.assertEqual(self.payload(mismatch)["code"], "COMPANY_ENTITY_MISMATCH")

        with patch(
            "production_order_new_api.api.sales_records.proxy_crm_parity_request",
            return_value=upstream_response,
        ) as resolve_company:
            updated_response = self.request("PUT", f"expense-records/{created['id']}", {
                "companyEntityId": "ENTITY-B",
                "updatedAt": created["updatedAt"],
            })
        self.assertEqual(updated_response.status_code, 200, self.payload(updated_response))
        updated = self.payload(updated_response)["item"]
        self.assertEqual(updated["companyEntityId"], "ENTITY-B")
        self.assertEqual(updated["companyName"], "主体B")
        self.assertEqual(updated["companyBusinessInfo"]["taxNumber"], "B-TAX")
        self.assertEqual(updated["companyBusinessInfo"]["fullName"], "主体B有限公司")
        resolve_company.assert_called_once()

        stored = SalesExpenseRecord.objects.get(pk=created["id"])
        self.assertEqual(stored.company_name, "主体B")
        self.assertEqual(stored.crm_company_entity_snapshot["id"], "ENTITY-B")

    def test_expense_permission_resolution_is_cached_per_request(self):
        AppPermissionRule.objects.create(
            permission=AppPermissionRule.PERMISSION_ADMIN,
            scope_type=AppPermissionRule.SCOPE_DEPARTMENT_WITH_SUB,
            target_id="1",
            target_name="总部",
        )
        for index in range(10):
            SalesExpenseRecord.objects.create(
                owner_user_id="user-1",
                owner_name="测试用户",
                name=f"权限缓存费用{index}",
                expense_date=date(2026, 9, 5),
                crm_company_entity_id="ENTITY-1",
                company_name="迈杰教育",
                total_amount=Decimal("10"),
                created_by_id="user-1",
                created_by_name="测试用户",
            )
        with patch(
            "production_order_new_api.permissions.get_auth_user_department_scope",
            return_value={
                "directDepartmentIds": {"2"},
                "ancestorDepartmentIds": {"1", "2"},
                "orgRevision": 1,
            },
        ) as department_scope, CaptureQueriesContext(connection) as queries:
            response = self.request("GET", "expense-records", {"pageSize": 100})
        self.assertEqual(response.status_code, 200, self.payload(response))
        self.assertEqual(self.payload(response)["total"], 10)
        self.assertTrue(all(item["canEdit"] for item in self.payload(response)["items"]))
        permission_queries = [
            query["sql"] for query in queries.captured_queries
            if "app_permission_rules" in query["sql"]
        ]
        self.assertEqual(len(permission_queries), 1, permission_queries)
        department_scope.assert_called_once_with("user-1")

    def test_expense_rejects_canonical_duplicate_allocations_and_maps_integrity_conflicts(self):
        order = self.create_order(order_no="SO-EXPENSE-DUPLICATE", amount=100)
        payload = {
            "name": "规范去重费用",
            "expenseType": "服务费",
            "expenseDate": "2026-09-05",
            "companyEntityId": "ENTITY-1",
            "companyName": "迈杰教育",
            "totalAmount": 20,
            "allocations": [
                {"targetLevel": "contract", "targetId": order["id"], "amount": 10},
                {"targetLevel": "order", "targetId": f"{{{order['id']}}}", "amount": 10},
            ],
        }
        duplicate = self.request("POST", "expense-records", payload)
        self.assertEqual(duplicate.status_code, 400, self.payload(duplicate))
        self.assertEqual(self.payload(duplicate)["code"], "EXPENSE_ALLOCATION_DUPLICATE")
        self.assertEqual(SalesExpenseRecord.objects.count(), 0)

        payload["allocations"] = [
            {"targetLevel": "contract", "targetId": order["id"], "amount": 20},
        ]
        with patch(
            "production_order_new_api.api.sales_records._replace_expense_allocations",
            side_effect=IntegrityError("forced allocation conflict"),
        ):
            conflict = self.request("POST", "expense-records", payload)
        self.assertEqual(conflict.status_code, 409, self.payload(conflict))
        self.assertEqual(self.payload(conflict)["code"], "EXPENSE_ALLOCATION_CONFLICT")
        self.assertEqual(SalesExpenseRecord.objects.count(), 0)

    def test_expense_update_requires_revision_and_preserves_omitted_allocations(self):
        order = self.create_order(order_no="SO-EXPENSE-REVISION", amount=100)
        created_response = self.request("POST", "expense-records", {
            "name": "版本费用",
            "expenseType": "材料费",
            "expenseDate": "2026-09-05",
            "companyEntityId": "ENTITY-1",
            "companyName": "迈杰教育",
            "totalAmount": 30,
            "allocations": [{
                "targetLevel": "contract",
                "targetId": order["id"],
                "amount": 30,
            }],
        })
        self.assertEqual(created_response.status_code, 201, self.payload(created_response))
        created = self.payload(created_response)["item"]
        allocation_id = created["allocations"][0]["id"]

        missing_revision = self.request("PUT", f"expense-records/{created['id']}", {
            "note": "不应保存",
        })
        self.assertEqual(missing_revision.status_code, 400, self.payload(missing_revision))
        self.assertEqual(
            self.payload(missing_revision)["code"],
            "SALES_RECORD_REVISION_REQUIRED",
        )

        partial_update = self.request("PUT", f"expense-records/{created['id']}", {
            "note": "只更新备注",
            "updatedAt": created["updatedAt"],
        })
        self.assertEqual(partial_update.status_code, 200, self.payload(partial_update))
        updated = self.payload(partial_update)["item"]
        self.assertEqual(updated["note"], "只更新备注")
        self.assertEqual(updated["status"], SalesExpenseRecord.STATUS_ARCHIVED)
        self.assertEqual(updated["allocatedAmount"], 30.0)
        self.assertEqual(updated["allocations"][0]["id"], allocation_id)

        stale_update = self.request("PUT", f"expense-records/{created['id']}", {
            "note": "陈旧版本不应覆盖",
            "updatedAt": created["updatedAt"],
        })
        self.assertEqual(stale_update.status_code, 409, self.payload(stale_update))
        self.assertEqual(
            self.payload(stale_update)["code"],
            "SALES_RECORD_REVISION_CONFLICT",
        )
        stored = SalesExpenseRecord.objects.get(pk=created["id"])
        self.assertEqual(stored.note, "只更新备注")
        self.assertEqual(str(stored.allocations.get().id), allocation_id)

    def test_expense_accepts_frontend_contract_level_and_enforces_total(self):
        order = self.create_order()
        payload = {
            "name": "项目差旅费",
            "expenseType": "差旅费",
            "expenseDate": "2026-09-02",
            "companyEntityId": "ENTITY-1",
            "companyName": "迈杰教育",
            "companyBusinessInfo": {"id": "ENTITY-1", "taxNumber": "9133"},
            "totalAmount": 50,
            "allocations": [{
                "targetLevel": "contract",
                "targetId": order["id"],
                "amount": 30,
            }],
        }
        created = self.request("POST", "expense-records", payload)
        self.assertEqual(created.status_code, 201, self.payload(created))
        item = self.payload(created)["item"]
        self.assertEqual(item["status"], "分摊中")
        self.assertEqual(item["allocations"][0]["targetLevel"], "contract")
        expense = SalesExpenseRecord.objects.get(pk=item["id"])
        self.assertEqual(expense.crm_company_entity_snapshot["taxNumber"], "9133")
        self.assertEqual(expense.allocations.get().target_level, "order")

        overage = self.request("POST", "expense-records", {
            **payload,
            "allocations": [{
                "targetLevel": "contract",
                "targetId": order["id"],
                "amount": 51,
            }],
        })
        self.assertEqual(overage.status_code, 400)

    def test_expense_collection_filters_exact_local_order_links(self):
        linked_order = self.create_order(order_no="SO-EXPENSE-LINKED", amount=100)
        similar_order = self.create_order(order_no="SO-EXPENSE-LINKED-EXTRA", amount=100)
        common = {
            "expenseType": "差旅费",
            "expenseDate": "2026-09-05",
            "companyEntityId": "ENTITY-1",
            "companyName": "迈杰教育",
            "companyBusinessInfo": {"id": "ENTITY-1", "taxNumber": "9133"},
            "totalAmount": 20,
        }
        linked_response = self.request("POST", "expense-records", {
            **common,
            "name": "当前订单费用",
            "allocations": [{
                "targetLevel": "contract",
                "targetId": linked_order["id"],
                "amount": 20,
            }],
        })
        similar_response = self.request("POST", "expense-records", {
            **common,
            "name": "相似订单号费用",
            "allocations": [{
                "targetLevel": "contract",
                "targetId": similar_order["id"],
                "amount": 20,
            }],
        })
        self.assertEqual(linked_response.status_code, 201, self.payload(linked_response))
        self.assertEqual(similar_response.status_code, 201, self.payload(similar_response))

        linked_item = self.payload(linked_response)["item"]

        current = self.payload(self.request("GET", "expense-records", {
            "contractId": linked_order["id"],
            "status": "已归集",
        }))
        self.assertEqual(current["total"], 1)
        self.assertEqual(current["items"][0]["id"], linked_item["id"])
        self.assertEqual(current["items"][0]["allocations"][0]["amount"], 20.0)

        order_context = self.payload(self.request("GET", "expense-records", {
            "orderNo": "SO-EXPENSE-LINKED",
            "customerId": "CUSTOMER-1",
            "status": "已归集",
        }))
        self.assertEqual(order_context["total"], 1)
        self.assertEqual(order_context["items"][0]["id"], linked_item["id"])
        self.assertNotEqual(
            order_context["items"][0]["id"],
            self.payload(similar_response)["item"]["id"],
        )

        mismatched_customer = self.payload(self.request("GET", "expense-records", {
            "contractId": linked_order["id"],
            "orderNo": "SO-EXPENSE-LINKED",
            "customerId": "CUSTOMER-OTHER",
        }))
        self.assertEqual(mismatched_customer["total"], 0)

        other_customer_order = self.create_order(order_no="SO-EXPENSE-OTHER-CUSTOMER", amount=100)
        stored_other_order = SalesOrderRecord.objects.get(pk=other_customer_order["id"])
        stored_other_order.crm_customer_id = "CUSTOMER-2"
        stored_other_order.customer_name = "第二客户"
        stored_other_order.save(update_fields=["crm_customer_id", "customer_name", "updated_at"])
        cross_allocation_response = self.request("POST", "expense-records", {
            **common,
            "name": "跨订单分摊费用",
            "totalAmount": 40,
            "allocations": [
                {
                    "targetLevel": "contract",
                    "targetId": linked_order["id"],
                    "amount": 20,
                },
                {
                    "targetLevel": "contract",
                    "targetId": other_customer_order["id"],
                    "amount": 20,
                },
            ],
        })
        self.assertEqual(
            cross_allocation_response.status_code,
            201,
            self.payload(cross_allocation_response),
        )
        cross_row_mismatch = self.payload(self.request("GET", "expense-records", {
            "orderNo": "SO-EXPENSE-LINKED",
            "customerId": "CUSTOMER-2",
        }))
        self.assertEqual(cross_row_mismatch["total"], 0)

    def test_expense_resolves_frontend_only_reference_ids_and_keeps_allocation_dimensions(self):
        order = self.create_order()

        def reference_response(resource, *_args, **_kwargs):
            if resource == "company-entities":
                payload = {"items": [{
                    "id": "ENTITY-1",
                    "companyName": "迈杰教育",
                    "taxNumber": "9133",
                }]}
            elif resource == "directory/employees":
                payload = {"items": [{"userId": "USER-2", "name": "销售二部"}]}
            elif resource == "customers/CUSTOMER-2":
                payload = {"item": {
                    "id": "CUSTOMER-2",
                    "shortName": "第二客户",
                    "fullName": "第二客户有限公司",
                    "ownerUserId": "USER-3",
                    "owner": "客户经理",
                }}
            else:
                raise AssertionError(f"unexpected CRM reference: {resource}")
            return {
                "body": json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                "statusCode": 200,
            }

        with patch(
            "production_order_new_api.api.sales_records.proxy_crm_parity_request",
            side_effect=reference_response,
        ):
            created = self.request("POST", "expense-records", {
                "name": "市场活动费用",
                "expenseType": "市场费",
                "expenseDate": "2026-09-02",
                "companyEntityId": "ENTITY-1",
                "totalAmount": 90,
                "allocations": [
                    {"targetLevel": "salesperson", "targetId": "USER-2", "amount": 20},
                    {"targetLevel": "customer", "targetId": "CUSTOMER-2", "amount": 30},
                    {"targetLevel": "contract", "targetId": order["id"], "amount": 40},
                ],
            })

        self.assertEqual(created.status_code, 201, self.payload(created))
        item = self.payload(created)["item"]
        self.assertEqual(item["companyName"], "迈杰教育")
        self.assertEqual(item["companyBusinessInfo"]["taxNumber"], "9133")
        by_level = {row["targetLevel"]: row for row in item["allocations"]}
        self.assertEqual(by_level["salesperson"]["salespersonName"], "销售二部")
        self.assertEqual(by_level["customer"]["customerName"], "第二客户")
        self.assertEqual(by_level["customer"]["salespersonName"], "客户经理")
        self.assertEqual(by_level["contract"]["customerId"], "CUSTOMER-1")
        self.assertEqual(by_level["contract"]["salespersonUserId"], "user-1")

        expense = SalesExpenseRecord.objects.get(pk=item["id"])
        customer_allocation = expense.allocations.get(target_level="customer")
        order_allocation = expense.allocations.get(target_level="order")
        self.assertEqual(customer_allocation.crm_customer_snapshot["fullName"], "第二客户有限公司")
        self.assertEqual(customer_allocation.salesperson_user_id, "USER-3")
        self.assertEqual(order_allocation.crm_customer_id, "CUSTOMER-1")
        self.assertEqual(order_allocation.order_no_snapshot, "SO-001")
        self.assertEqual(order_allocation.project_name_snapshot, "智慧教室项目")

    def test_invoice_attachment_issue_upload_and_download_remain_local(self):
        order = self.create_order()
        invoice = self.request("POST", "invoice-applications", {
            "customerId": "CUSTOMER-1",
            "customerName": "测试学校",
            "companyEntityId": "ENTITY-1",
            "companyName": "迈杰教育",
            "invoiceType": "增值税专用发票",
            "contractItems": [{"contractId": order["id"], "amount": 20}],
        })
        invoice_id = self.payload(invoice)["item"]["id"]
        file_content = b"local-invoice-pdf"
        direct_upload = self.request(
            "POST",
            f"invoice-applications/{invoice_id}/attachment",
            {
                "file": SimpleUploadedFile(
                    "invoice.pdf",
                    file_content,
                    content_type="application/pdf",
                ),
            },
            multipart=True,
        )
        self.assertEqual(direct_upload.status_code, 400)
        self.assertEqual(SalesRecordAttachment.objects.count(), 0)
        issued = self.request(
            "POST",
            f"invoice-applications/{invoice_id}/attachment",
            {
                "action": "issue",
                "invoiceNumber": "INV-2026-001",
                "file": SimpleUploadedFile(
                    "invoice.pdf",
                    file_content,
                    content_type="application/pdf",
                ),
            },
            multipart=True,
        )
        self.assertEqual(issued.status_code, 200, self.payload(issued))
        self.assertEqual(self.payload(issued)["item"]["status"], "已开票")
        self.assertEqual(SalesRecordAttachment.objects.count(), 1)

        download = self.request("GET", f"invoice-applications/{invoice_id}/attachment")
        self.assertEqual(download.status_code, 200)
        self.assertEqual(b"".join(download.streaming_content), file_content)
        self.assertIn("attachment", download["Content-Disposition"])
        download.file_to_stream.close()

    def test_saved_order_contract_attachment_uses_existing_frontend_urls_locally(self):
        order = self.verified_order_fixture(self.create_order())
        file_content = b"local-signed-contract"
        uploaded = self.request(
            "POST",
            "opportunities/contract-attachments/upload",
            {
                "opportunityId": order["id"],
                "files": SimpleUploadedFile(
                    "signed-contract.pdf",
                    file_content,
                    content_type="application/pdf",
                ),
            },
            multipart=True,
        )
        self.assertEqual(uploaded.status_code, 201, self.payload(uploaded))
        attachment = self.payload(uploaded)["items"][0]
        self.assertIn(
            f"opportunities/{order['id']}/contract-attachments/",
            attachment["url"],
        )

        downloaded = self.request(
            "GET",
            f"opportunities/{order['id']}/contract-attachments/{attachment['id']}",
        )
        self.assertEqual(downloaded.status_code, 200)
        self.assertEqual(b"".join(downloaded.streaming_content), file_content)
        downloaded.file_to_stream.close()
        current = self.payload(self.request("GET", f"contracts/{order['id']}"))["item"]
        update_payload = {"action": "save_contract_attachments", "attachments": [attachment], "updatedAt": current["updatedAt"]}
        saved = self.request("PUT", f"contracts/{order['id']}", update_payload)
        self.assertEqual(saved.status_code, 200, self.payload(saved))
        self.assertEqual(SalesRecordAttachment.objects.count(), 1)
        self.assertIsNone(SalesRecordAttachment.objects.get().deleted_at)

        remove_payload = {"action": "save_contract_attachments", "attachments": [], "updatedAt": self.payload(saved)["item"]["updatedAt"]}
        removed = self.request("PUT", f"contracts/{order['id']}", remove_payload)
        self.assertEqual(removed.status_code, 200, self.payload(removed))
        self.assertIsNotNone(SalesRecordAttachment.objects.get().deleted_at)
        self.assertEqual(
            self.request(
                "GET",
                f"opportunities/{order['id']}/contract-attachments/{attachment['id']}",
            ).status_code,
            404,
        )

    def test_new_order_attachment_is_staged_and_adopted_without_crm_binary_write(self):
        file_content = b"new-order-local-contract"
        uploaded = self.request(
            "POST",
            "opportunities/contract-attachments/upload",
            {
                "opportunityId": "",
                "files": SimpleUploadedFile(
                    "new-order-contract.pdf",
                    file_content,
                    content_type="application/pdf",
                ),
            },
            multipart=True,
        )
        self.assertEqual(uploaded.status_code, 201, self.payload(uploaded))
        attachment = self.payload(uploaded)["items"][0]
        self.assertEqual(SalesRecordAttachment.objects.count(), 0)

        payload = self.order_payload(order_no="")
        created = self.create_legacy_order_response(payload)
        self.assertEqual(created.status_code, 201, self.payload(created))
        order = self.payload(created)["item"]
        self.assertEqual(SalesRecordAttachment.objects.count(), 0)
        order = self.lock_order(order)
        saved = self.request("PUT", f"contracts/{order['id']}", {
            "action": "save_contract_info", "contractNo": "SO-PENDING-ATTACHMENT",
            "contractType": "标准合同", "attachments": [attachment], "updatedAt": order["updatedAt"],
        })
        self.assertEqual(saved.status_code, 200, self.payload(saved))
        row = SalesRecordAttachment.objects.get()
        self.assertEqual(str(row.id), attachment["id"])
        self.assertTrue(row.storage_key.startswith("_pending-order/"))
        stored_path = Path(self.attachment_directory.name) / "sales-records" / row.storage_key
        self.assertEqual(stored_path.read_bytes(), file_content)

        downloaded = self.request(
            "GET",
            f"opportunities/{order['id']}/contract-attachments/{attachment['id']}",
        )
        self.assertEqual(downloaded.status_code, 200)
        self.assertEqual(b"".join(downloaded.streaming_content), file_content)
        downloaded.file_to_stream.close()
