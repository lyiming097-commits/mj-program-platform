import json
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, TestCase, override_settings

from .api.crm_parity import crm_parity
from .models import AppConfigurationRevision, SalesOrderRecord, SalesShipmentRecord


@override_settings(LOCAL_SALES_RECORDS_ENABLED=True)
class SalesShipmentPermissionTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.attachment_directory = TemporaryDirectory()
        self.attachment_settings = override_settings(
            FINANCE_ATTACHMENT_ROOT=Path(self.attachment_directory.name),
        )
        self.attachment_settings.enable()
        AppConfigurationRevision.objects.get_or_create(key="sales-record-cutover-ready")
        self.upstream_patcher = patch(
            "production_order_new_api.api.crm_parity.proxy_crm_parity_request",
        )
        self.upstream = self.upstream_patcher.start()

    def tearDown(self):
        self.upstream_patcher.stop()
        self.attachment_settings.disable()
        self.attachment_directory.cleanup()

    def request(
        self,
        method,
        resource,
        payload=None,
        *,
        user_id="owner-user",
        user_name="订单负责人",
        actor_user_id=None,
        actor_name=None,
        is_proxy=False,
        can_use_system_admin=False,
    ):
        path = f"/api/production-order-new/crm-parity/{resource}"
        if method == "GET":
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

    def upload(self, resource, uploaded, **identity):
        request = self.factory.post(
            f"/api/production-order-new/crm-parity/{resource}",
            data={"files": [uploaded]},
        )
        request.auth_user_id = identity.get("user_id", "owner-user")
        request.auth_user_name = identity.get("user_name", "订单负责人")
        request.auth_actor_user_id = identity.get(
            "actor_user_id",
            request.auth_user_id,
        )
        request.auth_actor_name = identity.get(
            "actor_name",
            request.auth_user_name,
        )
        request.auth_is_proxy = identity.get("is_proxy", False)
        request.auth_can_use_system_admin = identity.get(
            "can_use_system_admin",
            False,
        )
        response = crm_parity(request, resource)
        self.upstream.assert_not_called()
        return response

    @staticmethod
    def body(response):
        return json.loads(response.content.decode("utf-8"))

    @staticmethod
    def create_order(**overrides):
        values = {
            "order_no": "SO-SHIPMENT-PERMISSION",
            "project_name": "发货权限订单",
            "crm_customer_id": "CUSTOMER-CANONICAL",
            "customer_name": "合同客户简称",
            "crm_customer_snapshot": {
                "businessInfo": {
                    "fullName": "合同客户有限公司",
                    "taxNumber": "CUSTOMER-TAX",
                },
            },
            "crm_company_entity_id": "COMPANY-CANONICAL",
            "seller_name": "合同我司主体",
            "crm_company_entity_snapshot": {
                "id": "COMPANY-CANONICAL",
                "companyName": "合同我司主体",
                "taxNumber": "COMPANY-TAX",
            },
            "owner_user_id": "owner-user",
            "owner_name": "订单负责人",
            "business_user_id": "business-user",
            "business_user_name": "订单商务",
            "created_by_id": "creator-user",
            "created_by_name": "订单创建人",
            "split_product_lines": [{
                "id": "SPLIT-PERMISSION-1",
                "sourceContractLineId": "SOURCE-PERMISSION-1",
                "productId": "PRODUCT-PERMISSION-1",
                "productName": "权限测试产品",
                "unit": "台",
                "quantity": 3,
            }],
        }
        values.update(overrides)
        return SalesOrderRecord.objects.create(**values)

    @staticmethod
    def create_shipment(*, order=None, owner_user_id="owner-user", created_by_id="actor-user"):
        return SalesShipmentRecord.objects.create(
            order=order,
            owner_user_id=owner_user_id,
            owner_name=owner_user_id,
            crm_customer_id="CUSTOMER-CANONICAL",
            customer_name="合同客户简称",
            crm_company_entity_id="COMPANY-CANONICAL",
            company_name="合同我司主体",
            shipment_date=date(2026, 9, 10),
            created_by_id=created_by_id,
            created_by_name=created_by_id,
        )

    @staticmethod
    def bound_payload(order, **overrides):
        payload = {
            "contractId": str(order.id),
            "customerId": order.crm_customer_id,
            "customerName": order.customer_name,
            "customerBusinessInfo": {"taxNumber": "REQUEST-MUST-NOT-WIN"},
            "companyEntityId": order.crm_company_entity_id,
            "companyName": order.seller_name,
            "companyBusinessInfo": {"taxNumber": "REQUEST-MUST-NOT-WIN"},
            "shipmentDate": "2026-09-10",
            "items": [{
                "splitProductLineId": "SPLIT-PERMISSION-1",
                "quantity": 1,
            }],
        }
        payload.update(overrides)
        return payload

    def test_list_and_detail_are_scoped_to_effective_user_and_admin(self):
        owned_order = self.create_order()
        foreign_order = self.create_order(
            order_no="SO-FOREIGN",
            owner_user_id="foreign-owner",
            business_user_id="foreign-business",
            created_by_id="foreign-creator",
        )
        bound = self.create_shipment(order=owned_order)
        foreign_bound = self.create_shipment(
            order=foreign_order,
            owner_user_id="foreign-owner",
            created_by_id="foreign-actor",
        )
        unbound = self.create_shipment(order=None)
        legacy_unbound = self.create_shipment(
            order=None,
            owner_user_id="",
            created_by_id="owner-user",
        )
        foreign_unbound = self.create_shipment(
            order=None,
            owner_user_id="foreign-owner",
            created_by_id="foreign-actor",
        )

        owner_items = self.body(self.request("GET", "shipments"))["items"]
        self.assertEqual(
            {row["id"] for row in owner_items},
            {str(bound.id), str(unbound.id), str(legacy_unbound.id)},
        )
        for role_user in ("business-user", "creator-user"):
            role_items = self.body(self.request(
                "GET",
                "shipments",
                user_id=role_user,
            ))["items"]
            self.assertEqual({row["id"] for row in role_items}, {str(bound.id)})

        hidden = self.request(
            "GET",
            f"shipments/{foreign_bound.id}",
            user_id="owner-user",
        )
        self.assertEqual(hidden.status_code, 404, self.body(hidden))
        self.assertEqual(self.body(hidden)["code"], "SHIPMENT_NOT_FOUND")
        self.assertEqual(
            self.request("GET", f"shipments/{bound.id}").status_code,
            200,
        )

        admin_items = self.body(self.request(
            "GET",
            "shipments",
            user_id="system-admin",
            can_use_system_admin=True,
        ))["items"]
        self.assertEqual(
            {row["id"] for row in admin_items},
            {
                str(bound.id),
                str(foreign_bound.id),
                str(unbound.id),
                str(legacy_unbound.id),
                str(foreign_unbound.id),
            },
        )

    def test_attachment_metadata_and_download_follow_shipment_visibility(self):
        shipment = self.create_shipment(order=None, owner_user_id="foreign-owner")
        uploaded = self.upload(
            f"shipments/{shipment.id}/attachments",
            SimpleUploadedFile(
                "shipping-proof.pdf",
                b"private shipping proof",
                content_type="application/pdf",
            ),
            user_id="foreign-owner",
            user_name="外部负责人",
        )
        self.assertEqual(uploaded.status_code, 201, self.body(uploaded))
        attachment_id = self.body(uploaded)["items"][0]["id"]

        for resource in (
            f"shipments/{shipment.id}/attachments",
            f"shipments/{shipment.id}/attachments/{attachment_id}",
        ):
            hidden = self.request("GET", resource, user_id="other-user")
            self.assertEqual(hidden.status_code, 404, self.body(hidden))
            self.assertEqual(self.body(hidden)["code"], "SHIPMENT_NOT_FOUND")

        metadata = self.request(
            "GET",
            f"shipments/{shipment.id}/attachments",
            user_id="foreign-owner",
        )
        self.assertEqual(metadata.status_code, 200, self.body(metadata))
        download = self.request(
            "GET",
            f"shipments/{shipment.id}/attachments/{attachment_id}",
            user_id="foreign-owner",
        )
        self.assertEqual(download.status_code, 200)
        # This is a direct RequestFactory view call, not a finished HTTP
        # request: do not emit request_finished inside TestCase's transaction.
        download.file_to_stream.close()

    def test_shipment_contract_candidates_are_scoped_to_order_roles(self):
        owned_order = self.create_order()
        foreign_order = self.create_order(
            order_no="SO-CANDIDATE-FOREIGN",
            owner_user_id="foreign-owner",
            business_user_id="foreign-business",
            created_by_id="foreign-creator",
        )
        for role_user in ("owner-user", "business-user", "creator-user"):
            items = self.body(self.request(
                "GET",
                "shipment-contracts",
                user_id=role_user,
            ))["items"]
            self.assertEqual({row["id"] for row in items}, {str(owned_order.id)})
        self.assertEqual(
            self.body(self.request(
                "GET",
                "shipment-contracts",
                user_id="unrelated-user",
            ))["items"],
            [],
        )
        admin_items = self.body(self.request(
            "GET",
            "shipment-contracts",
            user_id="system-admin",
            can_use_system_admin=True,
        ))["items"]
        self.assertEqual(
            {row["id"] for row in admin_items},
            {str(owned_order.id), str(foreign_order.id)},
        )

    def test_contractless_create_requires_effective_identity_and_proxy_owner_isolated(self):
        no_identity = self.request(
            "POST",
            "shipments",
            {},
            user_id="",
            user_name="",
            actor_user_id="",
            actor_name="",
        )
        self.assertEqual(no_identity.status_code, 403, self.body(no_identity))
        self.assertEqual(self.body(no_identity)["code"], "SHIPMENT_ACCESS_FORBIDDEN")

        payload = {
            "contractId": "",
            "customerId": "CUSTOMER-PROXY",
            "customerName": "代理客户",
            "companyEntityId": "COMPANY-PROXY",
            "companyName": "代理主体",
            "shipmentDate": "2026-09-10",
            "items": [{"productName": "代理发货产品", "quantity": 1}],
        }
        created_response = self.request(
            "POST",
            "shipments",
            payload,
            user_id="proxy-target",
            user_name="被代理用户",
            actor_user_id="platform-admin",
            actor_name="平台管理员",
            is_proxy=True,
            can_use_system_admin=True,
        )
        self.assertEqual(created_response.status_code, 201, self.body(created_response))
        created = self.body(created_response)["item"]
        self.assertEqual(created["ownerUserId"], "proxy-target")
        self.assertEqual(created["createdBy"], "platform-admin")
        self.assertEqual(
            self.request(
                "GET",
                f"shipments/{created['id']}",
                user_id="proxy-target",
            ).status_code,
            200,
        )
        actor_read = self.request(
            "GET",
            f"shipments/{created['id']}",
            user_id="platform-admin",
        )
        self.assertEqual(actor_read.status_code, 404, self.body(actor_read))

    def test_bound_shipment_uses_order_parties_and_rejects_rebinding(self):
        order = self.create_order()
        other_order = self.create_order(order_no="SO-OTHER")
        created_response = self.request(
            "POST",
            "shipments",
            self.bound_payload(order),
        )
        self.assertEqual(created_response.status_code, 201, self.body(created_response))
        created = self.body(created_response)["item"]
        self.assertEqual(created["customerBusinessInfo"]["taxNumber"], "CUSTOMER-TAX")
        self.assertEqual(created["companyBusinessInfo"]["taxNumber"], "COMPANY-TAX")

        base_update = {
            **self.bound_payload(order),
            "items": created["items"],
            "updatedAt": created["updatedAt"],
        }
        mismatch_cases = (
            ({"customerId": "CUSTOMER-ATTACK"}, "SHIPMENT_CUSTOMER_MISMATCH"),
            ({"companyEntityId": "COMPANY-ATTACK"}, "SHIPMENT_COMPANY_MISMATCH"),
        )
        for changes, code in mismatch_cases:
            with self.subTest(code=code, changes=changes):
                response = self.request(
                    "PUT",
                    f"shipments/{created['id']}",
                    {**base_update, **changes},
                )
                self.assertEqual(response.status_code, 409, self.body(response))
                self.assertEqual(self.body(response)["code"], code)

        rebound = self.request(
            "PUT",
            f"shipments/{created['id']}",
            {
                **base_update,
                "contractId": str(other_order.id),
            },
        )
        self.assertEqual(rebound.status_code, 400, self.body(rebound))

        canonical_update = self.request(
            "PUT",
            f"shipments/{created['id']}",
            {
                **base_update,
                "customerName": "历史客户名称",
                "companyName": "历史主体名称",
                "customerBusinessInfo": {"taxNumber": "CUSTOMER-ATTACK"},
                "companyBusinessInfo": {"taxNumber": "COMPANY-ATTACK"},
            },
        )
        self.assertEqual(canonical_update.status_code, 200, self.body(canonical_update))
        canonical = self.body(canonical_update)["item"]
        self.assertEqual(canonical["contractId"], str(order.id))
        self.assertEqual(canonical["customerName"], order.customer_name)
        self.assertEqual(canonical["companyName"], order.seller_name)
        self.assertEqual(canonical["customerBusinessInfo"]["taxNumber"], "CUSTOMER-TAX")
        self.assertEqual(canonical["companyBusinessInfo"]["taxNumber"], "COMPANY-TAX")

        stored = SalesShipmentRecord.objects.get(pk=created["id"])
        self.assertEqual(stored.order_id, order.id)
        self.assertEqual(stored.crm_customer_id, order.crm_customer_id)
        self.assertEqual(stored.crm_company_entity_id, order.crm_company_entity_id)

    def test_cannot_create_shipment_for_another_users_order(self):
        foreign_order = self.create_order(owner_user_id="foreign-owner")
        response = self.request(
            "POST",
            "shipments",
            self.bound_payload(foreign_order),
            user_id="unrelated-user",
        )
        self.assertEqual(response.status_code, 403, self.body(response))
        self.assertEqual(self.body(response)["code"], "ORDER_FORBIDDEN")
        self.assertFalse(SalesShipmentRecord.objects.exists())
