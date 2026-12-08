"""Reporting contracts over isolated ORM data, with CRM transport mocked."""
from datetime import date, datetime, timezone as dt_timezone
from decimal import Decimal
from unittest.mock import patch

from django.core.cache import cache
from django.test import RequestFactory, TestCase
from django.urls import resolve
from django.utils import timezone

from . import crm_source, services, views
from .models import PresalesTask, PresalesWorkLog
from .presales_reports import monthly_report
from .tests import CleanDomainMixin, RequestMixin


class MonthlyReportTests(RequestMixin, CleanDomainMixin, TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.clear_domain()
        cache.clear()
        self.addCleanup(cache.clear)

    def project(self, code, *, started=None, source='', amount=None):
        return services.create_project(self.request('post', '/'), {
            'code': code, 'name': code, 'customer': '测试学校', 'service_type': 'presales',
            'actual_start_date': started, 'source_crm_id': source,
            'crm_snapshot': {'stage': '已签合同', 'amount': amount},
            'business_data': {'projectInfo': {'amount': amount}},
        })

    def task(self, project, code, planned=None, status='in_progress', **kwargs):
        return PresalesTask.objects.create(project=project, code=code, title=code,
            assignee_user_id='report-user', assignee_name='报表测试人',
            planned_start_date=planned, status=status, **kwargs)

    def log(self, task, key, day, hours='1.25', **kwargs):
        return PresalesWorkLog.objects.create(task=task, request_key=key,
            contributor_user_id='report-user', contributor_name='报表测试人',
            work_date=day, hours=Decimal(hours), **kwargs)

    def report(self, *, admin=True, allowed=(), **query):
        request = self.request('get', '/api/after-sales-2/presales/reports/monthly', query=query, admin=admin)
        crm_source._remember_scope(request, list(allowed), synced=True)
        with patch.object(views, 'sync_crm_presales'):
            return monthly_report(request)

    def test_twelve_months_use_independent_project_task_and_work_dates(self):
        project = self.project('跨年度项目', started=date(2025, 12, 31), amount='999')
        zero = self.project('零金额项目', started=date(2026, 1, 1), amount='0')
        self.project('未知金额项目', started=date(2026, 2, 1))
        self.project('有权查看的合同项目', started=date(2026, 3, 1), source='visible', amount='250000')
        hidden = self.project('无权查看', started=date(2026, 1, 1), source='hidden', amount='999999')
        hidden_task = self.task(hidden, 'hidden-task', date(2026, 1, 1))
        self.log(hidden_task, 'hidden-work', date(2026, 1, 1), '24')
        crossing = self.task(project, 'cross-month', date(2026, 1, 31), 'completed')
        self.log(crossing, 'jan-work', date(2026, 1, 31), '2')
        self.log(crossing, 'feb-work', date(2026, 2, 1), '3')
        self.log(crossing, 'prior-work', date(2025, 12, 31), '5')
        self.log(crossing, 'voided-work', date(2026, 2, 1), '8', voided_at=timezone.now())
        unplanned = self.task(zero, 'unplanned')
        self.log(unplanned, 'unplanned-work', date(2026, 2, 2), '4')
        cancelled = self.task(project, 'cancelled', date(2026, 1, 1), 'cancelled')
        self.log(cancelled, 'cancelled-valid-work', date(2026, 2, 2), '1.5')
        deleted = self.task(zero, 'deleted', date(2026, 1, 1), deleted_at=timezone.now())
        self.log(deleted, 'deleted-work', date(2026, 2, 2), '24')
        response = self.report(year='2026', allowed=['visible'])
        self.assertEqual(response.status_code, 200)
        payload = self.data(response)
        self.assertEqual([r['month'] for r in payload['items']], list(range(1, 13)))
        jan, feb, mar = payload['items'][:3]
        self.assertEqual((jan['projectCount'], jan['projectAmount'], jan['knownProjectAmountCount']), (1, '0.00', 1))
        self.assertEqual((feb['projectCount'], feb['projectAmount'], feb['knownProjectAmountCount']), (1, None, 0))
        self.assertEqual(mar['projectAmount'], '250000.00')
        self.assertEqual((jan['taskCount'], jan['completedCount'], jan['completionRate']), (1, 1, 100.0))
        self.assertEqual((jan['actualHours'], feb['actualHours']), ('2.00', '8.50'))
        self.assertEqual(payload['summary']['actualHours'], '10.50')
        self.assertEqual(payload['summary']['projectCount'], 3)
        self.assertEqual(payload['summary']['projectAmount'], '250000.00')
        self.assertEqual(payload['summary']['taskCount'], 1)
        self.assertEqual(payload['unplannedCount'], 1)
        self.assertEqual(payload['taskDateBasis'], 'plannedStartDate')
        self.assertEqual(payload['hoursDateBasis'], 'workDate')

    def test_shanghai_created_date_fallback_and_empty_totals(self):
        project = self.project('上海跨年')
        type(project).objects.filter(pk=project.pk).update(actual_start_date=None,
            created_at=datetime(2025, 12, 31, 16, 30, tzinfo=dt_timezone.utc))
        payload = self.data(self.report(year='2026'))
        self.assertEqual(payload['items'][0]['projectCount'], 1)
        self.assertIsNone(payload['summary']['projectAmount'])
        self.assertEqual(payload['summary']['taskCount'], 0)
        self.assertEqual(payload['summary']['completionRate'], 0)
        self.assertEqual(payload['summary']['actualHours'], '0.00')
        self.assertEqual(self.data(self.report(year='2025'))['summary']['projectCount'], 0)

    def test_read_only_permission_and_year_validation(self):
        self.assertIs(resolve('/api/after-sales-2/presales/reports/monthly').func, monthly_report)
        self.assertEqual(self.report(admin=False, year='2026').status_code, 403)
        for year in ('20x6', '0', '10000'):
            self.assertEqual(self.report(year=year).status_code, 400)
        request = self.request('post', '/api/after-sales-2/presales/reports/monthly')
        self.assertEqual(monthly_report(request).status_code, 405)
