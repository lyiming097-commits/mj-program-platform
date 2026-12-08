from unittest.mock import patch

from django.db import connection
from django.http import JsonResponse
from django.test import RequestFactory, TestCase, override_settings

from .performance import RequestTimingMiddleware, organization_timing, route_template


@override_settings(APPROVAL_SLOW_REQUEST_MS=0)
class RequestTimingTests(TestCase):
    def test_slow_log_is_redacted_and_counts_failed_dependency_and_sql(self):
        def response(request):
            with connection.cursor() as cursor:
                cursor.execute('SELECT %s', ['private-value'])
            try:
                with organization_timing():
                    raise ValueError('private-response')
            except ValueError:
                pass
            return JsonResponse({'private': 'response'}, status=503)
        request = RequestFactory().get('/api/form-designer/approval-records/private-id?token=private-token',
                                       HTTP_COOKIE='mj_auth_token=private-cookie')
        with self.assertLogs('form_designer.performance', 'WARNING') as captured:
            self.assertEqual(RequestTimingMiddleware(response)(request).status_code, 503)
        message = captured.output[0]
        self.assertNotIn('private-', message)
        self.assertIn('approval-records/{run_id}', message)
        self.assertIn('"organization_calls": 1', message)
        self.assertIn('"sql_count": 1', message)
        self.assertIn('"status": 503', message)

    def test_timings_do_not_leak_between_requests_and_fast_requests_are_quiet(self):
        def response(request):
            with organization_timing():
                pass
            return JsonResponse({'ok': True})
        request = RequestFactory().get('/api/form-designer/auth/me')
        with self.assertLogs('form_designer.performance', 'WARNING') as captured:
            RequestTimingMiddleware(response)(request)
            RequestTimingMiddleware(lambda req: JsonResponse({}))(request)
        self.assertIn('"organization_calls": 1', captured.output[0])
        self.assertIn('"organization_calls": 0', captured.output[1])
        with override_settings(APPROVAL_SLOW_REQUEST_MS=100000), \
             patch('form_designer_api.performance.logger.warning') as warning:
            RequestTimingMiddleware(response)(request)
        warning.assert_not_called()

    def test_unknown_paths_and_upload_ids_are_not_logged(self):
        self.assertEqual(route_template('/api/form-designer/uploads/private-id/content'), 'uploads/{id}/content')
        self.assertEqual(route_template('/api/form-designer/private-token/path'), '<unknown>')
