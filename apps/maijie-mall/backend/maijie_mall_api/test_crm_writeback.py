import json
from unittest.mock import patch

from django.test import TestCase, override_settings

from .crm_writeback import sync_opportunity_to_crm
from .models import AppUser, Opportunity


class _Response:
    def __enter__(self):
        return self

    def __exit__(self, _exc_type, _exc, _traceback):
        return False

    def read(self):
        return b'{"ok":true,"item":{"id":"mall-fixed"}}'


@override_settings(
    SERVICE_NAME="maijie-mall-backend",
    AUTH_SERVICE_INTROSPECTION_SECRET="test-secret",
    CRM_PROJECT_WRITEBACK={
        "BASE_URL": "http://crm-backend:8000/api/internal/crm/v1/mall-projects",
        "TIMEOUT_SECONDS": 8,
    },
)
class CrmWritebackTests(TestCase):
    @patch("maijie_mall_api.crm_writeback.urllib.request.urlopen", return_value=_Response())
    def test_project_payload_uses_stable_auth_ids_and_linked_crm_id(self, urlopen):
        creator = AppUser.objects.create(auth_user_id="creator-1", name="创建人")
        owner = AppUser.objects.create(auth_user_id="owner-1", name="负责人")
        opportunity = Opportunity.objects.create(
            name="商城项目",
            customer_name="测试学校",
            stage="following",
            order_type="项目销售",
            owner=owner,
            created_by=creator,
            participants=[creator.auth_user_id],
            participant_names=[creator.name],
            linked_crm_opportunity_id="mall-fixed",
        )

        result = sync_opportunity_to_crm(opportunity)

        self.assertTrue(result["ok"])
        source_request = urlopen.call_args.args[0]
        payload = json.loads(source_request.data.decode("utf-8"))
        self.assertEqual(
            source_request.full_url,
            "http://crm-backend:8000/api/internal/crm/v1/mall-projects/mall-fixed",
        )
        self.assertEqual(source_request.method, "PUT")
        self.assertEqual(source_request.get_header("X-internal-service"), "maijie-mall-backend")
        self.assertEqual(payload["ownerUserId"], "owner-1")
        self.assertEqual(payload["creatorUserId"], "creator-1")
        self.assertEqual(payload["participantUserIds"], ["creator-1"])
