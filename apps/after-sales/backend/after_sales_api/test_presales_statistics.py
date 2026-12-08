from unittest.mock import patch
from datetime import date, datetime
from decimal import Decimal

from django.core.cache import cache
from django.db import connection
from django.test import RequestFactory, TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from . import crm_source, services, views
from .models import AppPermissionRule, PrivateAttachment, ProjectNode, ServiceProject
from .presales_task_models import PresalesTask, PresalesWorkLog
from .presales_task_schedule import sync_presales_task_schedules
from .presales_overview import presales_overview
from .presales_statistics import _number, presales_statistics
from .tests import CleanDomainMixin, RequestMixin


class PresalesStatisticsTests(RequestMixin, CleanDomainMixin, TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.clear_domain()
        cache.clear()
        self.addCleanup(cache.clear)

    def project(self, code, *, source="", snapshot=None, info=None, owner="sales-a", name="销售甲"):
        return services.create_project(self.request("post", "/"), {
            "code": code, "name": code, "customer": "测试学校", "service_type": "presales",
            "owner_user_id": owner, "owner_name": name, "source_crm_id": source,
            "crm_snapshot": snapshot or {}, "business_data": {"projectInfo": info or {}},
        })

    def listing(self, *, allowed=(), admin=True, **query):
        request = self.request("get", "/api/after-sales/presales/statistics", query=query, admin=admin)
        crm_source._remember_scope(request, list(allowed), synced=True)
        with patch.object(views, "sync_crm_presales"), CaptureQueriesContext(connection) as queries:
            response = presales_statistics(request)
        return response, len(queries)

    def overview(self, *, allowed=(), admin=True, **query):
        request = self.request("get", "/api/after-sales/presales/overview", query=query, admin=admin)
        crm_source._remember_scope(request, list(allowed), synced=True)
        with patch.object(views, "sync_crm_presales"), CaptureQueriesContext(connection) as queries:
            response = presales_overview(request)
        return response, len(queries)

    def test_overview_combines_authorized_projects_nodes_tasks_and_year_work_logs(self):
        first = self.project("年度本地项目", info={"amount": "100000", "nature": ["集成", "图文"]})
        first.actual_start_date = date(2026, 3, 3)
        first.save(update_fields=["actual_start_date"])
        first.status = ServiceProject.STATUS_IN_PROGRESS
        first.save(update_fields=["status"])
        first.nodes.filter(node_key="early-plan").update(status=ProjectNode.STATUS_COMPLETED)
        crm = self.project("年度 CRM 项目", source="overview-visible", snapshot={
            "stage": "方案渗透", "amount": "250000", "integrationWorkTypes": ["家具"],
        })
        crm.actual_start_date = date(2026, 10, 1)
        crm.status = ServiceProject.STATUS_COMPLETED
        crm.save(update_fields=["actual_start_date", "status"])
        old = self.project("往年项目", info={"amount": "999999"})
        old.actual_start_date = date(2025, 12, 31)
        old.save(update_fields=["actual_start_date"])
        self.project("未授权 CRM 项目", source="overview-hidden", snapshot={"stage": "挂网投标", "amount": "888888"})

        task_rows = [
            ("OV-NEW", "not_started", "not_submitted"),
            ("OV-DOING", "in_progress", "rejected"),
            ("OV-REVIEW", "pending_review", "pending"),
            ("OV-DONE", "completed", "approved"),
            ("OV-PAUSED", "paused", "not_submitted"),
            ("OV-CANCELLED", "cancelled", "withdrawn"),
        ]
        created_tasks = []
        for code, status, review_status in task_rows:
            created_tasks.append(PresalesTask.objects.create(
                code=code, project=first, title=code, category="其他", priority="normal", urgency="一般",
                assignee_user_id="overview-person", assignee_name="统计人员", status=status,
                review_status=review_status,
            ))
        deleted = PresalesTask.objects.create(
            code="OV-DELETED", project=first, title="已删除", category="其他", priority="normal", urgency="一般",
            assignee_user_id="overview-person", assignee_name="统计人员", status="not_started", deleted_at=timezone.now(),
        )
        work = PresalesWorkLog.objects.create(
            task=created_tasks[0], contributor_user_id="overview-person", contributor_name="统计人员",
            work_date=date(2026, 6, 7), hours=Decimal("2.50"), request_key="overview-valid",
        )
        PresalesWorkLog.objects.create(
            task=created_tasks[1], contributor_user_id="overview-person", contributor_name="统计人员",
            work_date=date(2025, 12, 31), hours=Decimal("4.00"), request_key="overview-outside-year",
        )
        PresalesWorkLog.objects.create(
            task=created_tasks[1], contributor_user_id="overview-person", contributor_name="统计人员",
            work_date=date(2026, 7, 1), hours=Decimal("1.00"), request_key="overview-voided", voided_at=timezone.now(),
        )
        self.assertTrue(deleted.deleted_at)
        self.assertTrue(work.pk)

        response, query_count = self.overview(year="2026", allowed=["overview-visible"])
        self.assertEqual(response.status_code, 200, self.data(response))
        payload = self.data(response)
        self.assertLess(query_count, 12)
        self.assertEqual(payload["dateBasis"], "actualStartDateOrLocalCreatedDate")
        self.assertEqual(payload["metrics"], {
            "projectCount": 2, "projectAmount": "350000.00", "knownProjectAmountCount": 2,
            "projectTotalArea": None, "designTotalArea": None,
            "knownProjectAreaCount": 0, "knownDesignAreaCount": 0,
            "designContractAmount": None, "designFeeReceived": None, "activeProjectCount": 1,
            "taskCount": 5, "taskCompletionRate": 20.0, "workHours": "2.50",
        })
        self.assertEqual([(row["month"], row["projectCount"], row["amount"]) for row in payload["monthlyProjectAmounts"] if row["projectCount"]], [
            (3, 1, "100000.00"), (10, 1, "250000.00"),
        ])
        self.assertEqual({row["label"]: row["projectCount"] for row in payload["natureDistribution"]}, {
            "集成": 1, "图文": 1, "家具": 1,
        })
        self.assertEqual({row["label"]: row["projectCount"] for row in payload["crmStageDistribution"]}, {
            "未关联 CRM": 1, "方案渗透": 1,
        })
        early_plan = next(row for row in payload["nodeProgress"] if row["nodeKey"] == "early-plan")
        self.assertEqual((early_plan["completedCount"], early_plan["enabledProjectCount"]), (1, 2))
        self.assertEqual({row["key"]: row["count"] for row in payload["taskExecution"]["statuses"]}, {
            "not_started": 1, "in_progress": 0, "pending_review": 1, "completed": 1,
            "rejected": 1, "paused": 1,
        })
        self.assertEqual(payload["workloadRanking"][0]["actualHours"], "2.50")
        self.assertEqual([row["name"] for row in payload["recentProjects"]], ["年度 CRM 项目", "年度本地项目"])
        self.assertEqual(payload["crmScopeReady"], True)

    def test_overview_rejects_invalid_year_and_is_a_read_only_management_route(self):
        response, _ = self.overview(year="20x6")
        self.assertEqual(response.status_code, 400)
        response, _ = self.overview(period="invalid")
        self.assertEqual(self.data(response)["code"], "INVALID_OVERVIEW_PERIOD")
        response, _ = self.overview(basis="invalid")
        self.assertEqual(self.data(response)["code"], "INVALID_OVERVIEW_BASIS")
        request = self.request("post", "/api/after-sales/presales/overview")
        self.assertEqual(presales_overview(request).status_code, 405)
        from django.urls import resolve
        route = resolve("/api/after-sales/presales/overview")
        self.assertEqual(route.func, presales_overview)

    def test_overview_periods_filter_project_cohorts_using_shanghai_calendar_ranges(self):
        rows = {}
        for label, started in (("week-before", date(2026, 11, 1)), ("week-start", date(2026, 11, 2)),
                               ("week-end", date(2026, 11, 8)), ("next-week", date(2026, 11, 9)),
                               ("previous-month", date(2026, 10, 31)), ("next-quarter", date(2027, 1, 1))):
            rows[label] = self.project(label)
            rows[label].actual_start_date = started
            rows[label].save(update_fields=["actual_start_date"])

        with patch("after_sales_api.presales_overview.timezone.localdate", return_value=date(2026, 11, 6)):
            week, _ = self.overview(period="week")
            month, _ = self.overview(period="month")
            quarter, _ = self.overview(period="quarter")
            year, _ = self.overview(period="year", year="2026")
            all_time, _ = self.overview(period="all")

        week_payload = self.data(week)
        self.assertEqual(week_payload["dateRange"], {"start": "2026-11-02", "endExclusive": "2026-11-09"})
        self.assertEqual(week_payload["metrics"]["projectCount"], 2)
        self.assertEqual(sum(row["projectCount"] for row in week_payload["monthlyProjectAmounts"]), 2)
        self.assertEqual(self.data(month)["dateRange"], {"start": "2026-11-01", "endExclusive": "2026-12-01"})
        self.assertEqual(self.data(month)["metrics"]["projectCount"], 4)
        self.assertEqual(self.data(quarter)["dateRange"], {"start": "2026-10-01", "endExclusive": "2027-01-01"})
        self.assertEqual(self.data(quarter)["metrics"]["projectCount"], 5)
        self.assertEqual(self.data(year)["dateRange"], {"start": "2026-01-01", "endExclusive": "2027-01-01"})
        self.assertEqual(self.data(year)["metrics"]["projectCount"], 5)
        self.assertEqual(self.data(all_time)["dateRange"], {"start": None, "endExclusive": None})
        self.assertEqual(self.data(all_time)["metrics"]["projectCount"], 6)

    def test_overview_scheme_penetration_basis_uses_only_crm_stage_history_dates(self):
        started = self.project("CRM方案渗透-本周", source="crm-scheme-started", snapshot={
            "stage": "方案渗透", "schemePenetrationAt": "2026-11-03T08:00:00+08:00",
        })
        completed = self.project("CRM方案渗透-本周末", source="crm-scheme-completed", snapshot={
            "stage": "标前准备", "schemePenetrationAt": "2026-11-08T17:00:00+08:00",
        })
        before_range = self.project("CRM方案渗透-周期外", source="crm-scheme-before", snapshot={
            "stage": "方案渗透", "schemePenetrationAt": "2026-11-01T23:59:00+08:00",
        })
        unknown = self.project("CRM方案渗透-历史缺失", source="crm-scheme-unknown", snapshot={
            "stage": "方案渗透",
        })
        next_week = self.project("CRM方案渗透-下周", source="crm-scheme-next", snapshot={
            "stage": "方案渗透", "schemePenetrationAt": "2026-11-09T00:00:00+08:00",
        })
        local_project = self.project("独立本地项目", info={"amount": "123"})
        for project in (started, completed, before_range, unknown, next_week, local_project):
            project.actual_start_date = date(2025, 1, 1)
            project.save(update_fields=["actual_start_date"])
        # Service workflow milestone dates must not substitute for CRM history.
        ProjectNode.objects.filter(project=unknown, node_key="early-plan").update(
            status=ProjectNode.STATUS_COMPLETED,
            actual_start_at=timezone.make_aware(datetime(2026, 11, 4, 9, 0)),
        )

        with patch("after_sales_api.presales_overview.timezone.localdate", return_value=date(2026, 11, 6)):
            response, _ = self.overview(
                period="week", basis="scheme_penetration",
                allowed=["crm-scheme-started", "crm-scheme-completed", "crm-scheme-before",
                         "crm-scheme-unknown", "crm-scheme-next"],
            )

        payload = self.data(response)
        self.assertEqual(response.status_code, 200, payload)
        self.assertEqual(payload["dateBasis"], "crmOpportunitySchemePenetrationAt")
        self.assertEqual(payload["metrics"]["projectCount"], 2)
        self.assertEqual(payload["metrics"]["projectAmount"], None)
        self.assertEqual([row["statDate"] for row in payload["recentProjects"]], ["2026-11-08", "2026-11-03"])
        self.assertEqual(sum(row["projectCount"] for row in payload["monthlyProjectAmounts"]), 2)

    def test_all_projects_are_counted_before_detail_pagination_and_deleted_or_other_types_are_excluded(self):
        for index in range(24):
            self.project(f"统计项目-{index}", info={"nature": ["设备"], "amount": "0.02", "area": "12.5"})
        removed = self.project("已删除项目", info={"amount": "99999"})
        removed.deleted_at = timezone.now()
        removed.save(update_fields=["deleted_at"])
        ServiceProject.objects.create(code="MS-STATS", name="售中项目", service_type="midsales")
        response, query_count = self.listing(groupBy="nature", page=2, pageSize=20)
        self.assertEqual(response.status_code, 200, self.data(response))
        payload = self.data(response)
        self.assertEqual((payload["summary"]["count"], payload["total"], len(payload["items"])), (24, 24, 4))
        self.assertEqual(payload["summary"]["amount"], "0.48")
        self.assertEqual(payload["summary"]["area"], "300.00")
        self.assertEqual(payload["groups"][0]["count"], 24)
        self.assertLessEqual(query_count, 9)

    def test_default_all_view_is_ungrouped_and_ignores_a_stale_group_key(self):
        first = self.project("全部视图-甲", info={"nature": ["设备", "家具"]})
        second = self.project("全部视图-乙")
        response, _ = self.listing(groupKey="nature:设备")
        payload = self.data(response)
        self.assertEqual(payload["groupBy"], "all")
        self.assertEqual(payload["groups"], [])
        self.assertEqual(payload["total"], 2)
        self.assertEqual({item["id"] for item in payload["items"]}, {first.id, second.id})

    def test_detail_fields_use_project_sources_and_both_requirement_document_sources(self):
        project = self.project("字段映射", source="fields", snapshot={
            "stage": "方案渗透", "bidTime": "2026-11-20", "integrationEngineeringArea": "999",
        }, info={"info": "建设两间教学空间", "reason": "申请补充说明", "totalArea": "120.25",
                 "designArea": "80", "projectLevel": "重要，金额大", "expectedBidAt": "2026-11-25"})
        early = project.nodes.get(node_key="early-approval")
        early.business_data = {"projectLeads": {"solution": {"userId": "solution", "name": "方案甲"}}}
        early.save(update_fields=["business_data"])
        for category in (PrivateAttachment.CATEGORY_GENERAL, PrivateAttachment.CATEGORY_FEE_ESTIMATED):
            PrivateAttachment.objects.create(target_type="project_node", target_id=early.id,
                category=category, file="test-not-stored.pdf", original_name="测试文档.pdf",
                mime_type="application/pdf", size=12, uploaded_by="test")
        for target_id, category in ((project.pk, "general"), (project.pk, "general"),
                                    (project.pk, "fee_estimated"), (999999, "general")):
            PrivateAttachment.objects.create(target_type="presales_project", target_id=target_id,
                category=category, file="test-not-stored.pdf", original_name="项目需求.pdf",
                mime_type="application/pdf", size=12, uploaded_by="test")
        response, _ = self.listing(groupBy="nature", allowed=["fields"])
        item = self.data(response)["items"][0]
        self.assertEqual(item["description"], "建设两间教学空间")
        self.assertEqual(item["note"], "申请补充说明")
        self.assertEqual(item["expectedBidAt"], "2026-11-25", "the locally entered date takes precedence over CRM bidTime")
        self.assertEqual((item["totalArea"], item["designArea"], item["area"]), ("120.25", "80.00", "999.00"))
        self.assertEqual(item["projectLevel"], "重要，金额大")
        self.assertEqual((item["requirementNodeId"], item["requirementCount"]), (early.id, 3))
        self.assertEqual(item["solutionOwners"], [{"userId": "solution", "name": "方案甲"}])
        project.business_data = {"projectInfo": {}}
        project.save(update_fields=["business_data"])
        response, _ = self.listing(allowed=["fields"])
        item = self.data(response)["items"][0]
        self.assertIsNone(item["totalArea"])
        self.assertIsNone(item["designArea"])
        self.assertEqual(item["projectLevel"], "")
        self.assertEqual(item["expectedBidAt"], "", "missing local dates never fall back to CRM bidTime")

    def test_latest_stage_uses_all_current_nodes_independently_of_crm_stage(self):
        project = self.project("并行阶段项目", source="parallel", snapshot={"stage": "方案渗透"})
        project.nodes.update(status=ProjectNode.STATUS_PENDING)
        project.nodes.filter(node_key__in=["early-plan", "budget-match"]).update(status=ProjectNode.STATUS_ACTIVE)
        project.nodes.filter(node_key="project-filing").update(status=ProjectNode.STATUS_ACTIVE, enabled=False)
        project.current_node_key = "early-plan"
        project.save(update_fields=["current_node_key"])

        response, _ = self.listing(groupBy="stage", allowed=["parallel"])
        payload = self.data(response)
        item = payload["items"][0]
        self.assertEqual(item["nodeNames"], ["前期方案", "预算匹配"])
        self.assertEqual(item["latestStage"], "前期方案、预算匹配")
        self.assertEqual(item["crmStage"], "方案渗透")
        self.assertEqual(payload["groups"][0]["label"], "方案渗透")

        # Finished projects use the recorded current node, even if an old active
        # node remains. Local projects also have a node stage without a CRM stage.
        project.status = ServiceProject.STATUS_COMPLETED
        project.current_node_key = "project-filing"
        project.save(update_fields=["status", "current_node_key"])
        project.nodes.filter(node_key="project-filing").update(status=ProjectNode.STATUS_COMPLETED, enabled=True)
        local = self.project("独立项目")
        response, _ = self.listing(allowed=["parallel"])
        items = {row["id"]: row for row in self.data(response)["items"]}
        self.assertEqual(items[project.id]["latestStage"], "项目申报")
        self.assertEqual(items[project.id]["crmStage"], "方案渗透")
        self.assertEqual(items[local.id]["latestStage"], "前期立项")
        self.assertEqual(items[local.id]["crmStage"], "")

    def test_task_progress_counts_real_enabled_rounds_and_keeps_participant_ids_distinct(self):
        project = self.project("有任务的项目")
        node = project.nodes.get(node_key="early-plan")
        node.business_data = {"schemeRounds": [
            {"plannedStartDate": "2026-10-19", "plannedEndDate": "2026-10-22", "designDate": "2026-10-21"},
            {"plannedEndDate": "2026-10-25"},
        ], "managementAssignment": {"members": [
            {"userId": "first", "name": "同名执行人"}, {"userId": "second", "name": "同名执行人"},
        ]}}
        node.save(update_fields=["business_data"])
        sync_presales_task_schedules(node)
        disabled = project.nodes.get(node_key="project-filing")
        disabled.enabled = False
        disabled.business_data = {"schemeRounds": [{"designDate": "2026-10-20"}]}
        disabled.save(update_fields=["business_data", "enabled"])
        sync_presales_task_schedules(disabled)
        response, _ = self.listing()
        item = self.data(response)["items"][0]
        self.assertEqual((item["taskCount"], item["completedTaskCount"]), (2, 0))
        self.assertTrue(all(not task["isCompleted"] and task["actualEndDate"] is None for task in item["tasks"]))
        self.assertEqual(len(item["earlyTasks"]), 2)
        self.assertEqual(item["filingTasks"], [])
        self.assertEqual(item["tasks"][0]["plannedStartDate"], "2026-10-19")
        self.assertEqual({row["userId"] for row in item["participants"]}, {"first", "second"})
        node.status = ProjectNode.STATUS_COMPLETED
        node.completed_at = timezone.now()
        node.save(update_fields=["status", "completed_at"])
        response, _ = self.listing()
        item = self.data(response)["items"][0]
        self.assertEqual(item["completedTaskCount"], 2)
        self.assertTrue(all(task["isCompleted"] for task in item["tasks"]))
        self.assertEqual(item["tasks"][0]["actualEndDate"], timezone.localdate(node.completed_at).isoformat())

    def test_overview_area_totals_use_maintained_fields_once_with_the_same_date_and_visibility_scope(self):
        local = self.project("面积本地项目", info={"totalArea": "12.10", "designArea": "5.20", "area": "9999", "nature": ["集成", "图文"]})
        crm = self.project("面积 CRM 项目", source="area-visible", info={"totalArea": "22.20", "designArea": "6.05"}, snapshot={
            "stage": "方案渗透", "integrationEngineeringArea": "88888", "schemePenetrationAt": "2025-05-01T00:00:00+08:00",
        })
        zero = self.project("零面积项目", info={"totalArea": "0", "designArea": "0"})
        unknown = self.project("未维护面积项目", info={"area": "77777"})
        invalid = self.project("历史无效面积项目")
        ServiceProject.objects.filter(pk=invalid.pk).update(business_data={"projectInfo": {"totalArea": True, "designArea": "NaN"}})
        ServiceProject.objects.filter(pk__in=[local.pk, crm.pk, zero.pk, unknown.pk, invalid.pk]).update(actual_start_date=date(2026, 5, 1))
        old = self.project("往年面积项目", info={"totalArea": "900", "designArea": "800"})
        ServiceProject.objects.filter(pk=old.pk).update(actual_start_date=date(2025, 5, 1))
        self.project("不可见面积项目", source="area-hidden", info={"totalArea": "66666", "designArea": "55555"})
        deleted = self.project("已删除面积项目", info={"totalArea": "44444", "designArea": "33333"})
        ServiceProject.objects.filter(pk=deleted.pk).update(deleted_at=timezone.now())

        response, query_count = self.overview(year="2026", allowed=["area-visible"])
        self.assertEqual(response.status_code, 200, self.data(response))
        metrics = self.data(response)["metrics"]
        self.assertEqual((metrics["projectCount"], metrics["projectTotalArea"], metrics["designTotalArea"]), (5, "34.30", "11.25"))
        self.assertEqual((metrics["knownProjectAreaCount"], metrics["knownDesignAreaCount"]), (3, 3))
        self.assertLess(query_count, 12)

        response, _ = self.overview(year="2025", basis="scheme_penetration", allowed=["area-visible"])
        metrics = self.data(response)["metrics"]
        self.assertEqual((metrics["projectCount"], metrics["projectTotalArea"], metrics["designTotalArea"]), (1, "22.20", "6.05"))
        response, _ = self.overview(year="2026", period="all", allowed=["area-visible"])
        metrics = self.data(response)["metrics"]
        self.assertEqual((metrics["projectTotalArea"], metrics["designTotalArea"]), ("934.30", "811.25"))

    def test_overview_area_totals_preserve_zero_and_leave_unknown_or_empty_ranges_null(self):
        project = self.project("仅项目面积明确为零", info={"totalArea": "0", "designArea": None, "area": "100"})
        ServiceProject.objects.filter(pk=project.pk).update(actual_start_date=date(2026, 5, 1))
        response, _ = self.overview(year="2026")
        metrics = self.data(response)["metrics"]
        self.assertEqual((metrics["projectTotalArea"], metrics["designTotalArea"]), ("0.00", None))
        self.assertEqual((metrics["knownProjectAreaCount"], metrics["knownDesignAreaCount"]), (1, 0))
        response, _ = self.overview(year="2024")
        metrics = self.data(response)["metrics"]
        self.assertEqual((metrics["projectTotalArea"], metrics["designTotalArea"]), (None, None))
        self.assertEqual((metrics["knownProjectAreaCount"], metrics["knownDesignAreaCount"]), (0, 0))

    def test_multivalue_natures_and_multiple_design_owners_never_duplicate_the_global_summary(self):
        project = self.project("交叉分类项目", info={"nature": ["设备", "家具", "设备"], "amount": "100.01"})
        project.nodes.filter(node_key="early-approval").update(business_data={"projectLeads": {"design": {
            "members": [{"userId": "designer-a", "name": "同名设计"}, {"userId": "designer-b", "name": "同名设计"},
                        {"userId": "designer-a", "name": "同名设计"}],
        }}})
        response, _ = self.listing(groupBy="nature")
        data = self.data(response)
        self.assertEqual((data["summary"]["count"], data["groupMembershipCount"]), (1, 2))
        self.assertEqual({row["label"] for row in data["groups"]}, {"设备", "家具"})
        response, _ = self.listing(groupBy="design", groupKey="design:designer-b")
        data = self.data(response)
        self.assertEqual(len(data["groups"]), 2)
        self.assertEqual(data["summary"]["amount"], "100.01")
        self.assertEqual([row["id"] for row in data["items"]], [project.id])

    def test_crm_scope_and_stage_gate_also_protect_statistics(self):
        self.project("允许项目", source="allowed", snapshot={"stage": "方案渗透", "amount": "123.45",
            "integrationWorkTypes": ["设备"], "integrationEngineeringArea": "30"})
        self.project("不可见项目", source="hidden", snapshot={"stage": "方案渗透", "amount": "99999"})
        self.project("尚未进入售前", source="early", snapshot={"stage": "在跟线索", "amount": "88888"})
        response, _ = self.listing(groupBy="stage", allowed=["allowed", "early"])
        self.assertEqual(response.status_code, 200, self.data(response))
        payload = self.data(response)
        self.assertEqual(payload["summary"]["count"], 1)
        self.assertEqual(payload["summary"]["amount"], "123.45")
        self.assertEqual(payload["items"][0]["natures"], ["设备"])
        self.assertEqual(payload["groups"][0]["label"], "方案渗透")

    def test_missing_amounts_stay_missing_but_explicit_zero_is_included(self):
        self.project("金额为零", info={"amount": "0"})
        self.project("未填金额")
        response, _ = self.listing()
        summary = self.data(response)["summary"]
        self.assertEqual((summary["amount"], summary["knownAmountCount"], summary["area"]), ("0.00", 1, None))
        for value in ("NaN", "Infinity", "-2", "1e100", True, "待定"):
            self.assertIsNone(_number(value))

    def test_sales_grouping_uses_ids_and_filters_apply_to_summary_and_details_together(self):
        project = self.project("目标项目", owner="first", name="同名销售")
        self.project("另一个项目", owner="second", name="同名销售")
        response, _ = self.listing(groupBy="sales")
        self.assertEqual(len(self.data(response)["groups"]), 2)
        response, _ = self.listing(groupBy="sales", search="目标", status="in_progress", groupKey="sales:first")
        payload = self.data(response)
        self.assertEqual(payload["summary"]["count"], 1)
        self.assertEqual([row["id"] for row in payload["items"]], [project.id])

    def test_denied_crm_scope_still_preserves_local_statistics(self):
        self.project("本地项目")
        self.project("CRM 项目", source="private", snapshot={"stage": "方案渗透"})
        request = self.request("get", "/api/after-sales/presales/statistics")
        with patch.object(views, "sync_crm_presales", side_effect=services.DomainValidationError(
            "CRM 无权访问", code="CRM_PERMISSION_DENIED", status=403,
        )):
            response = presales_statistics(request)
        payload = self.data(response)
        self.assertEqual(payload["summary"]["count"], 1)
        self.assertEqual(payload["items"][0]["name"], "本地项目")
        self.assertIn("CRM 无权访问", payload["crmSyncError"])

    def test_invalid_dimensions_or_status_and_non_management_users_are_rejected(self):
        for query in ({"groupBy": "arbitrary"}, {"status": "wrong"}):
            response, _ = self.listing(**query)
            self.assertEqual(response.status_code, 400)
        response, _ = self.listing(admin=False)
        self.assertEqual(response.status_code, 403)

    def test_crm_sync_retains_only_the_required_statistic_source_fields(self):
        from .test_crm_source import opportunity
        row = opportunity("statistics-source", amount="6.66", integrationWorkTypes=["家具"],
                          integrationEngineeringArea="10", bidTime="2026-11-20", secretComment="不应同步")
        project = crm_source._sync_row(self.request("post", "/"), row)
        self.assertEqual(project.crm_snapshot["amount"], "6.66")
        self.assertEqual(project.crm_snapshot["integrationWorkTypes"], ["家具"])
        self.assertEqual(project.crm_snapshot["bidTime"], "2026-11-20")
        self.assertNotIn("secretComment", project.crm_snapshot)

    def test_statistics_use_crm_original_creation_order_not_local_import_time(self):
        old = self.project("旧 CRM 项目", source="old", snapshot={"stage": "方案渗透", "createdAt": "2026-09-01T00:00:00Z"})
        new = self.project("新 CRM 项目", source="new", snapshot={"stage": "方案渗透", "createdAt": "2026-10-01T00:00:00Z"})
        ServiceProject.objects.filter(pk=old.pk).update(created_at=timezone.now())
        response, _ = self.listing(allowed=["old", "new"])
        self.assertEqual([row["id"] for row in self.data(response)["items"]], [new.id, old.id])

    def test_all_management_roles_can_read_but_wechat_and_unassigned_proxies_cannot(self):
        self.project("本地授权项目")
        for role in ("sales", "service", "admin"):
            user_id = f"statistics-{role}"
            AppPermissionRule.objects.create(permission=role, scope_type="employee", target_id=user_id)
            request = self.request("get", "/api/after-sales/presales/statistics", admin=False, user_id=user_id)
            with patch.object(views, "sync_crm_presales"):
                response = presales_statistics(request)
            self.assertEqual(response.status_code, 200, self.data(response))
        request = self.request("get", "/api/after-sales/presales/statistics", admin=True)
        request.auth_token_claims = {"chn": "wechat-mini"}
        self.assertEqual(presales_statistics(request).status_code, 403)
        request = self.request("get", "/api/after-sales/presales/statistics", admin=False, proxy=True, user_id="unassigned")
        self.assertEqual(presales_statistics(request).status_code, 403)

    def test_statistics_route_is_registered_and_does_not_allow_writes(self):
        from django.urls import resolve
        route = resolve("/api/after-sales/presales/statistics")
        self.assertEqual(route.func, presales_statistics)
        response = route.func(self.request("post", "/api/after-sales/presales/statistics"))
        self.assertEqual(response.status_code, 405)
