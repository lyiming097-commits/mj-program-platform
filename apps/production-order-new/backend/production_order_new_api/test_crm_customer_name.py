from unittest import TestCase
from unittest.mock import patch

from . import crm_client


class CrmCanonicalCustomerNameTests(TestCase):
    def test_read_adapts_order_forms_without_changing_crm_payload(self):
        original = crm_client.CrmProjectClientPayload({"item": {"id": "c", "name": "统一客户名称"}}, status_code=200)
        with patch.object(crm_client, '_request_json', return_value=original):
            response = crm_client.get_crm_customer('c', 'test-token')
        self.assertEqual(response['item']['name'], '统一客户名称')
        self.assertEqual(response['item']['fullName'], '统一客户名称')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(original['item'], {'id': 'c', 'name': '统一客户名称'})

    def test_order_editor_sends_only_canonical_name_to_crm(self):
        source = {'fullName': '新的客户名称', 'shortName': '废弃简称', 'businessInfoOnly': True, 'bankName': '银行'}
        with patch.object(crm_client, '_request_json', return_value={'item': {'id': 'c', 'name': '新的客户名称'}}) as request:
            crm_client.update_crm_customer('c', source, 'test-token')
        self.assertEqual(request.call_args.kwargs['payload'], {'name': '新的客户名称', 'businessInfoOnly': True, 'bankName': '银行'})
        self.assertEqual(source['fullName'], '新的客户名称')

    def test_search_results_use_current_name(self):
        with patch.object(crm_client, '_request_json', return_value={'items': [{'id': 'c', 'name': '统一名称'}], 'total': 1}):
            response = crm_client.list_crm_customers({'q': '统一'}, 'test-token')
        self.assertEqual(response['items'][0]['fullName'], '统一名称')
        self.assertEqual(response['total'], 1)
