import io
import json
import os
from unittest.mock import patch
from urllib.error import HTTPError

from django.test import SimpleTestCase

from ..shared.errors import DomainError
from ..warehouse_sync.client import WarehouseClient


class WarehouseClientTests(SimpleTestCase):
    def rejected(self, body, status=409):
        response = HTTPError('http://warehouse.test/bindings', status, 'rejected', {}, io.BytesIO(body))
        with patch.dict(os.environ, {
            'AUTH_SERVICE_INTROSPECTION_SECRET': 'isolated-test-only',
            'AUTH_SERVICE_INTROSPECTION_SECRET_FILE': '',
        }), patch('urllib.request.urlopen', side_effect=response), self.assertRaises(DomainError) as caught:
            WarehouseClient().page('bindings', 'ledger-test')
        return caught.exception

    def test_missing_binding_explains_required_configuration(self):
        error = self.rejected(json.dumps({
            'ok': False, 'code': 'BINDING_REQUIRED', 'error': '未找到有效账套与公司绑定',
        }).encode())
        self.assertEqual(error.status, 409)
        self.assertEqual(error.code, 'BINDING_REQUIRED')
        self.assertIn('当前采购账套未在仓储配置有效的公司绑定', str(error))
        self.assertIn('基础参数设置 → 公司管理 → 采购对接', str(error))
        self.assertIn('允许仓库', str(error))

    def test_unrecognized_rejection_keeps_safe_fallback_and_error_code(self):
        error = self.rejected(json.dumps({
            'code': 'OTHER_REJECTION', 'error': 'internal diagnostic content',
        }).encode(), status=403)
        self.assertEqual(error.status, 403)
        self.assertEqual(error.code, 'OTHER_REJECTION')
        self.assertEqual(str(error), '仓储读取失败；已保存事实保持不变')

    def test_non_json_rejection_uses_safe_fallback(self):
        error = self.rejected(b'<html>internal diagnostic content</html>', status=502)
        self.assertEqual(error.status, 502)
        self.assertEqual(error.code, 'WAREHOUSE_REJECTED')
        self.assertEqual(str(error), '仓储读取失败；已保存事实保持不变')
