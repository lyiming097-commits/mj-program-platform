import json
from unittest.mock import patch

from django.test import RequestFactory, TestCase
from django.utils import timezone

from product_identity.service_auth import InternalServiceAuthError
from .internal_prices import product_price_lookup
from .models import ProductArchiveProduct


class InternalPriceLookupTests(TestCase):
    def request(self, codes):
        return RequestFactory().post('/api/internal/product-catalog/prices/lookup/',
                                     json.dumps({'kingdeeCodes': codes}), content_type='application/json')

    @patch('product_archive.internal_catalog.validate_internal_service_request', return_value={'serviceName': 'maijie-mall-backend'})
    def test_cooperative_lookup_uses_domain_rules_without_extra_queries(self, _auth):
        for code, domain in [('COOP-1', '合作设备'), ('COOP-2', '合作设备'), ('SELF-1', '自制设备')]:
            ProductArchiveProduct.objects.create(kingdee_code=code, name=code, product_domain=domain,
                payload={'priceInfo': {'bomPrice': '1234.56', 'a0Factor': 1, 'a0Base': 18250}})
        with self.assertNumQueries(1):
            response = product_price_lookup(self.request(['COOP-1', 'COOP-2', 'SELF-1']))
        self.assertEqual(response.status_code, 200)
        rows = {row['kingdee_code']: row for row in json.loads(response.content)['items']}
        self.assertEqual(rows['COOP-1']['prices']['a0_price'], '1234.56')
        self.assertEqual(rows['COOP-2']['prices']['a0_price'], '1234.56')
        self.assertEqual(rows['SELF-1']['prices']['a0_price'], '1300.00')
        self.assertNotIn('a0Base', response.content.decode())

    @patch('product_archive.internal_catalog.validate_internal_service_request', return_value={'serviceName': 'maijie-mall-backend'})
    def test_exact_codes_nullable_prices_and_only_mall_authorization(self, auth):
        ProductArchiveProduct.objects.create(kingdee_code='001.02', name='测试设备', payload={'priceInfo': {
            'a1Approved': '0', 'bomPrice': '100', 'a0Factor': '0.8',
        }})
        ProductArchiveProduct.objects.create(kingdee_code='EMPTY', name='未定价', payload={'priceInfo': {'a0Auto': 999}})
        ProductArchiveProduct.objects.create(kingdee_code='DELETED', name='已删除', deleted_at=timezone.now())
        response = product_price_lookup(self.request([' 001.02 ', '001.02', '00102', 'EMPTY', 'DELETED']))
        self.assertEqual(response.status_code, 200)
        rows = {row['kingdee_code']: row for row in json.loads(response.content)['items']}
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows['001.02']['prices'], {'a1_price': '0.00', 'a0_price': '130.00', 'bom_price': '100.00'})
        self.assertEqual(rows['EMPTY']['prices'], dict.fromkeys(['a1_price', 'a0_price', 'bom_price']))
        self.assertFalse(rows['00102']['found'])
        self.assertFalse(rows['DELETED']['found'])
        self.assertEqual(auth.call_args.kwargs['allowed_services'], ('maijie-mall-backend',))
        self.assertNotIn('a0Factor', response.content.decode())

    @patch('product_archive.internal_catalog.validate_internal_service_request', return_value={})
    def test_invalid_requests_are_rejected(self, _auth):
        for codes in [[], [''] , [123], ['A'] * 201, ['X' * 129], 'A']:
            with self.subTest(codes=str(codes)[:30]):
                self.assertEqual(product_price_lookup(self.request(codes)).status_code, 422)

    @patch('product_archive.internal_catalog.validate_internal_service_request')
    def test_service_denial_returns_no_prices(self, auth):
        auth.side_effect = InternalServiceAuthError('Denied', status_code=403, code='FORBIDDEN')
        response = product_price_lookup(self.request(['001']))
        self.assertEqual(response.status_code, 403)
        self.assertNotIn('prices', json.loads(response.content))
