"""Interface tests over the real ORM, isolated DB and mocked CRM transport only."""
import csv
import io
from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django.core.cache import cache
from django.db import connection
from django.test import RequestFactory, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import resolve
from django.utils import timezone

from . import crm_source, services, views
from .models import PresalesTask, ProjectNode, ServiceProject
from .presales_project_query import CRM_STAGES, presales_project_query
from .tests import CleanDomainMixin, RequestMixin


class PresalesProjectQueryTests(RequestMixin, CleanDomainMixin, TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.clear_domain()
        cache.clear()
        self.addCleanup(cache.clear)

    def project(self, code, *, source="", stage="", nature=None, amount=None, owner="sales-a", name="销售甲", started="2026-11-05"):
        return services.create_project(self.request("post", "/"), {
            "code": code, "name": code, "customer": "学校", "service_type": "presales",
            "owner_user_id": owner, "owner_name": name, "source_crm_id": source,
            "actual_start_date": date.fromisoformat(started),
            "crm_snapshot": {"stage": stage, "integrationWorkTypes": nature or [], "amount": amount},
            "business_data": {"projectInfo": {"nature": nature or [], "amount": amount}},
        })

    def leads(self, project, design=None, solution=None):
        project.nodes.filter(node_key="early-approval").update(business_data={"projectLeads": {
            "design": {"members": design or []}, "solution": {"members": solution or []}}})

    def task(self, project, *, status="not_started", review="not_submitted", deleted=False):
        return PresalesTask.objects.create(project=project, code="TASK-"+str(PresalesTask.objects.count()),
            title="查询测试任务", assignee_user_id="worker", assignee_name="执行人", status=status,
            review_status=review, deleted_at=timezone.now() if deleted else None)

    def listing(self, *, allowed=(), admin=True, **query):
        request = self.request("get", "/api/after-sales-2/presales/project-query", query=query, admin=admin)
        crm_source._remember_scope(request, list(allowed), synced=True)
        with patch.object(views,"sync_crm_presales"), CaptureQueriesContext(connection) as captured:
            response = presales_project_query(request)
        return response, len(captured)

    def payload(self, **query):
        response, _ = self.listing(**query)
        self.assertEqual(response.status_code, 200, response.content)
        return self.data(response)

    def test_authoritative_start_filters_csv_and_legacy_contract(self):
        project=self.project('真实日期',source='dated',stage='方案渗透',started='2025-01-01')
        project.crm_snapshot['schemePenetrationAt']='2026-10-31T16:30:00Z'
        project.save(update_fields=['crm_snapshot'])
        missing=self.project('缺首次记录',source='undated',stage='方案渗透',started='2025-01-01')
        args={'allowed':['dated','undated'],'startedAtBasis':'crmSchemePenetration','startedFrom':'2026-11-01','startedTo':'2026-11-01'}
        data=self.payload(**args)
        self.assertEqual([row['id'] for row in data['items']],[project.pk])
        self.assertEqual(data['items'][0]['startedAt'],'2026-11-01')
        self.assertEqual(data['items'][0]['presalesStartSource'],'crmSchemePenetration')
        self.assertEqual(self.payload(allowed=['dated','undated'],startedFrom='2025-01-01',startedTo='2025-01-01')['total'],2)
        response,_=self.listing(**args,export='csv',exportProfile='presales-desktop-v2')
        rows=list(csv.DictReader(io.StringIO(response.content.decode('utf-8-sig'))))
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['启动时间'],'2026-11-01')
        data=self.payload(allowed=['dated','undated'],startedAtBasis='crmSchemePenetration')
        self.assertIsNone(next(row for row in data['items'] if row['id']==missing.pk)['startedAt'])

    def test_desktop_v2_csv_removes_sales_content_and_preserves_raw_month(self):
        project = self.project("desktop-csv", source="desktop", stage="方案渗透", nature=["布线", "设备"])
        project.crm_snapshot = {**project.crm_snapshot, "projectTime": "2026-12"}
        project.save(update_fields=["crm_snapshot"])
        response, _ = self.listing(allowed=["desktop"], export="csv", exportProfile="presales-desktop-v2")
        reader = csv.DictReader(io.StringIO(response.content.decode("utf-8-sig")))
        rows = list(reader)
        self.assertEqual(response["X-Presales-Export-Profile"], "presales-desktop-v2")
        self.assertNotIn("项目销售内容", reader.fieldnames)
        self.assertNotIn("项目预计交付时间", reader.fieldnames)
        self.assertEqual(reader.fieldnames[-1], "启动时间止")
        self.assertEqual(rows[0]["启动时间止"], "2026-12")
        response, _ = self.listing(allowed=["desktop"], export="csv")
        self.assertIn("项目销售内容", response.content.decode())
        self.assertIn("项目预计交付时间", response.content.decode())

    def test_flat_group_headers_return_all_groups_with_project_pagination_and_unchanged_totals(self):
        for index in range(12):
            self.project(f"flat-{index}", owner=f"sales-{index}", name=f"销售{index}", amount="100")
        legacy = self.payload(groupBy="sales", pageSize=1)
        self.assertEqual(len(legacy["groups"]), 10)
        flat = self.payload(groupBy="sales", pageSize=1, flatGroups="1", groupPage=2)
        self.assertEqual(len(flat["groups"]), 12)
        self.assertEqual(flat["groupTotalPages"], 1)
        self.assertEqual(flat["summary"], legacy["summary"])
        self.assertTrue(flat["supportsFlatGroups"])
        self.assertTrue(all(len(group["items"]) <= 1 for group in flat["groups"]))

    def test_route_and_real_option_values_include_all_nineteen_named_nodes(self):
        self.assertIs(resolve("/api/after-sales-2/presales/project-query").func, presales_project_query)
        opts = self.payload()["options"]
        self.assertEqual(len(opts["nodes"]), 19)
        self.assertEqual(opts["nodes"][0], {"value":"early-approval","label":"1. 前期立项"})
        self.assertEqual({row["value"] for row in opts["taskStatuses"]}, {"not_started","in_progress","pending_review","completed","rejected"})
        self.assertEqual(opts["natures"], ["设备", "家具", "工程", "图文", "集成", "其他"])
        self.assertEqual(opts["crmStages"], list(CRM_STAGES))

    def test_crm_project_month_is_consistent_in_all_groupings_and_complete_csv(self):
        project = self.project("年月项目", source="month-project", stage="方案渗透", nature=["布线", "设备"])
        project.crm_snapshot["projectTime"] = "2026-12"
        project.business_data["projectInfo"]["projectTime"] = "2030-01"
        project.save(update_fields=["crm_snapshot", "business_data"])
        local = self.project("本地无交付月份")
        hidden = self.project("无权月份", source="hidden-month", stage="方案渗透")
        hidden.crm_snapshot["projectTime"] = "2027-03"
        hidden.save(update_fields=["crm_snapshot"])
        for group_by in ("all", "nature", "stage", "sales", "design"):
            payload = self.payload(allowed=["month-project"], groupBy=group_by, pageSize=1)
            rows = payload["items"] if group_by == "all" else [row for group in payload["groups"] for row in group["items"]]
            month_rows = [row for row in rows if row["id"] == project.id]
            # A group's first page can contain the other project; CSV always uses the full scope.
            for row in month_rows:
                self.assertEqual(row["crmProjectTime"], "2026-12")
            response, _ = self.listing(allowed=["month-project"], groupBy=group_by, pageSize=1, export="csv")
            reader = csv.DictReader(io.StringIO(response.content.decode("utf-8-sig")))
            exported = list(reader)
            self.assertEqual(reader.fieldnames[-1], "项目预计交付时间")
            self.assertEqual(len(exported), 2)
            self.assertEqual(next(row for row in exported if row["项目名称"] == project.name)["项目预计交付时间"], "2026-12")
            self.assertEqual(next(row for row in exported if row["项目名称"] == local.name)["项目预计交付时间"], "")
        self.assertEqual(self.payload(allowed=["month-project"], nameSearch=project.name)["items"][0]["crmProjectTime"], "2026-12")

    def test_crm_sales_content_is_canonical_and_natures_remain_independent_memberships(self):
        wiring = self.project("布线设备", source="wire", stage="方案渗透", nature=["设备", "布线", "设备"], amount="10000")
        wiring.business_data["projectInfo"]["nature"] = ["家具"]
        wiring.save(update_fields=["business_data"])
        self.project("单项设备", source="device", stage="方案渗透", nature=["设备"], amount="20000")
        self.project("工程设备", source="engineering", stage="标前准备", nature=["工程", "设备"], amount="30000")
        self.project("无权组合", source="hidden", stage="方案渗透", nature=["图文", "集成"])
        query = dict(allowed=["wire", "device", "engineering"])
        all_rows = self.payload(**query)
        row = next(row for row in all_rows["items"] if row["id"] == wiring.id)
        self.assertEqual(row["natures"], ["布线", "设备"])
        self.assertEqual(row["crmSalesContent"], "布线+设备")
        self.assertIn("crmSalesContent", all_rows["supportedFilters"])
        self.assertEqual(set(all_rows["options"]["crmSalesContents"]), {"布线+设备", "设备", "工程+设备"})
        self.assertEqual(self.payload(**query, nature="设备")["total"], 3)
        self.assertEqual(self.payload(**query, nature="布线")["items"][0]["id"], wiring.id)
        result = self.payload(**query, nature="设备", crmSalesContent="布线+设备", crmStage="方案渗透", pageSize=1)
        self.assertEqual(result["summary"]["count"], 1)
        self.assertEqual(result["summary"]["amount"], "10000.00")
        self.assertEqual(result["items"][0]["id"], wiring.id)
        self.assertEqual(self.payload(**query, crmSalesContent="布线+设备", crmStage="标前准备")["total"], 0)
        grouped = self.payload(**query, crmSalesContent="布线+设备", groupBy="nature")
        self.assertEqual({g["label"] for g in grouped["groups"]}, {"布线", "设备"})
        self.assertEqual(grouped["groupMembershipCount"], 2)
        self.assertEqual(grouped["summary"]["count"], 1)
        self.assertEqual(grouped["summary"]["amount"], "10000.00")
        response, _ = self.listing(**query, nature="设备", crmSalesContent="布线+设备", export="csv")
        rows = list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"))))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["项目销售内容"], "布线+设备")
        self.assertEqual(rows[0]["项目类型"], "布线、设备")
        wiring.refresh_from_db()
        self.assertEqual(wiring.crm_snapshot["integrationWorkTypes"], ["设备", "布线", "设备"])
        self.assertEqual(wiring.business_data["projectInfo"]["nature"], ["家具"])

    def test_sales_content_item_matching_keeps_combinations_and_legacy_exact_queries(self):
        wire = self.project("单项布线设备", source="wire-item", stage="方案渗透", nature=["设备", "布线", "设备"], amount="10000")
        device = self.project("只有设备", source="device-item", stage="方案渗透", nature=["设备"], amount="20000")
        integrated = self.project("真实集成", source="integrated-item", stage="方案渗透", nature=["家具", "集成"], amount="30000")
        self.project("设备近似词", source="substring-item", stage="方案渗透", nature=["超级设备"], amount="90000")
        self.project("本地设备", nature=["设备"], amount="40000")
        self.project("不可见集成", source="hidden-item", stage="方案渗透", nature=["集成"], amount="999999")
        allowed = ["wire-item", "device-item", "integrated-item", "substring-item"]
        query = {"allowed": allowed, "crmSalesContent": "设备", "crmSalesContentMatch": "item"}
        result = self.payload(**query, pageSize=1)
        self.assertEqual(result["total"], 2)
        self.assertEqual(result["summary"]["amount"], "30000.00")
        self.assertIn("crmSalesContentMatch", result["supportedFilters"])
        self.assertEqual(result["options"]["crmSalesContentItems"], ["工程", "家具", "设备", "布线", "集成"])
        all_rows = self.payload(**query)["items"]
        self.assertEqual({row["id"] for row in all_rows}, {wire.id, device.id})
        self.assertEqual(next(row for row in all_rows if row["id"] == wire.id)["crmSalesContent"], "布线+设备")
        self.assertEqual(next(row for row in all_rows if row["id"] == wire.id)["crmSalesContentItems"], ["布线", "设备"])
        self.assertEqual(self.payload(**query, nature="布线")["total"], 1)
        self.assertEqual(self.payload(**query, crmStage="标前准备")["total"], 0)
        grouped = self.payload(**query, groupBy="nature", flatGroups="1")
        self.assertEqual(grouped["summary"]["count"], 2)
        self.assertEqual({row["label"]: row["count"] for row in grouped["groups"]}, {"布线": 1, "设备": 2})
        self.assertEqual(self.payload(allowed=allowed, crmSalesContent="设备")["total"], 1)
        self.assertEqual(self.payload(allowed=allowed, crmSalesContent="布线+设备")["items"][0]["id"], wire.id)
        self.assertEqual(self.payload(allowed=allowed, crmSalesContent="集成", crmSalesContentMatch="item")["items"][0]["id"], integrated.id)
        self.assertEqual(self.payload(**query, page=2, pageSize=1)["total"], 2)
        response, _ = self.listing(**query, pageSize=1, export="csv")
        rows = list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"))))
        self.assertEqual(len(rows), 2)
        self.assertEqual({row["项目销售内容"] for row in rows}, {"设备", "布线+设备"})
        wire.refresh_from_db()
        self.assertEqual(wire.crm_snapshot["integrationWorkTypes"], ["设备", "布线", "设备"])

    def test_sales_content_item_does_not_infer_integration_and_rejects_invalid_modes(self):
        self.project("多项不等于集成", source="combination", stage="方案渗透", nature=["工程", "家具", "设备", "布线"])
        self.assertEqual(self.payload(allowed=["combination"], crmSalesContent="集成", crmSalesContentMatch="item")["total"], 0)
        for query in ({"crmSalesContentMatch": "contains"},
                      {"crmSalesContentMatch": "item", "crmSalesContent": "布线+设备"},
                      {"crmSalesContentMatch": "item", "crmSalesContent": "未知"}):
            response, _ = self.listing(**query)
            self.assertEqual(response.status_code, 400)
        response, _ = self.listing(admin=False, crmSalesContent="设备", crmSalesContentMatch="item", export="csv")
        self.assertEqual(response.status_code, 403)

    def test_historical_natures_alias_and_empty_are_read_only_and_keep_old_links(self):
        old = self.project("历史设备", nature=["设备类项目", "设备", "工程", "布线"])
        empty = self.project("未填写性质")
        self.project("其他性质", nature=["其他"])
        for nature in ("设备", "设备类项目"):
            result = self.payload(nature=nature)
            self.assertEqual(result["total"], 1)
            self.assertEqual(result["items"][0]["natures"], ["设备", "工程", "布线"])
        legacy = self.payload(groupBy="nature", groupKey="nature:设备类项目")
        self.assertEqual(legacy["items"][0]["id"], old.id)
        missing = next(row for row in self.payload()["items"] if row["id"] == empty.id)
        self.assertEqual(missing["natures"], [])
        self.assertEqual(missing["crmSalesContent"], "")
        self.assertEqual(self.payload(nature="其他")["total"], 1)
        old.refresh_from_db()
        self.assertEqual(old.business_data["projectInfo"]["nature"], ["设备类项目", "设备", "工程", "布线"])
        response, _ = self.listing(crmSalesContent="x" * 201)
        self.assertEqual(response.status_code, 400)

    def test_engineering_alias_deduplicates_filters_groups_statistics_and_csv_without_rewriting_source(self):
        legacy=self.project('历史装修',source='legacy',stage='方案渗透',nature=['装修'],amount='100')
        mixed=self.project('双标签',source='mixed',stage='方案渗透',nature=['工程','装修','设备'],amount='200')
        current=self.project('当前工程',nature=['工程'],amount='300')
        self.project('其他项目',nature=['家具'],amount='400')
        visible=['legacy','mixed']
        for nature in ('工程','装修'):
            result=self.payload(allowed=visible,nature=nature,pageSize=1)
            self.assertEqual(result['total'],3)
            self.assertEqual(result['summary']['count'],3)
            self.assertEqual(Decimal(result['summary']['amount']),Decimal('600'))
        rows=self.payload(allowed=visible,nature='工程')['items']
        self.assertTrue(all('装修' not in row['natures'] for row in rows))
        self.assertEqual(next(row for row in rows if row['id']==mixed.id)['natures'].count('工程'),1)
        self.assertEqual(next(row for row in rows if row['id']==legacy.id)['crmSalesContent'],'装修')
        grouped=self.payload(allowed=visible,groupBy='nature',groupKey='nature:装修')
        self.assertEqual({row['id'] for row in grouped['items']},{legacy.id,mixed.id,current.id})
        response,_=self.listing(allowed=visible,nature='装修',export='csv')
        exported=list(csv.DictReader(io.StringIO(response.content.decode('utf-8-sig'))))
        self.assertEqual(len(exported),3)
        self.assertTrue(all('装修' not in row['项目类型'] for row in exported))
        self.assertEqual(next(row for row in exported if row['项目名称']==legacy.name)['项目销售内容'],'装修')
        legacy.refresh_from_db();mixed.refresh_from_db()
        self.assertEqual(legacy.crm_snapshot['integrationWorkTypes'],['装修'])
        self.assertEqual(mixed.crm_snapshot['integrationWorkTypes'],['工程','装修','设备'])
        self.assertEqual(mixed.business_data['projectInfo']['nature'],['工程','装修','设备'])

    def test_authorized_scope_applies_to_items_options_totals_groups_and_export(self):
        visible = self.project("可见项目", source="allowed", stage="方案渗透", nature=["集成"], amount="10000")
        self.project("保密项目", source="hidden", stage="方案渗透", nature=["保密性质"], amount="9999999")
        self.project("未准入商机", source="lead", stage="在跟线索")
        removed = self.project("已删除")
        removed.deleted_at=timezone.now();removed.save(update_fields=["deleted_at"])
        ServiceProject.objects.create(code="QUERY-MS",name="售中项目",service_type="midsales")
        payload=self.payload(allowed=["allowed","lead"],groupBy="nature")
        self.assertEqual(payload["summary"]["count"],1)
        self.assertEqual(payload["summary"]["amount"],"10000.00")
        self.assertNotIn("保密性质",payload["options"]["natures"])
        self.assertEqual(payload["groups"][0]["items"][0]["id"],visible.id)
        response,_=self.listing(allowed=["allowed","lead"],export="csv")
        self.assertIn("可见项目",response.content.decode())
        self.assertNotIn("保密项目",response.content.decode())

    def test_non_admin_cannot_query_or_export(self):
        for query in ({},{"export":"csv"}):
            response,_=self.listing(admin=False,**query)
            self.assertEqual(response.status_code,403)

    def test_every_crm_stage_matches_exact_source_and_contract_stages_stay_out(self):
        allowed=[]
        for index,stage in enumerate([*CRM_STAGES,"待审合同","已签合同"]):
            source=f"stage-{index}";allowed.append(source)
            self.project(stage,source=source,stage=stage)
        local=self.project("独立项目")
        for stage in CRM_STAGES:
            payload=self.payload(allowed=allowed,crmStage=stage)
            self.assertEqual([p["name"] for p in payload["items"]],[stage])
        self.assertEqual(self.payload(allowed=allowed)["total"],len(CRM_STAGES)+1)
        self.assertEqual(self.payload(allowed=allowed,crmStage="__empty__")["items"][0]["id"],local.id)

    def test_name_search_excludes_customer_and_sales_and_ranks_before_pagination(self):
        p=self.project("无关名称",name="智慧")
        p.customer="智慧学校";p.save(update_fields=["customer"])
        for value in ["某某智慧", "智慧项目", "智慧"]:self.project(value)
        payload=self.payload(nameSearch="智慧",pageSize=1)
        self.assertEqual(payload["total"],3)
        self.assertEqual(payload["items"][0]["name"],"智慧")
        self.assertEqual(self.payload(nameSearch="智慧",page=2,pageSize=1)["items"][0]["name"],"智慧项目")

    def test_person_search_covers_sales_and_all_design_and_solution_members(self):
        sales=self.project("销售项目",name="李销售")
        design=self.project("设计项目")
        self.leads(design,design=[{"userId":"d1","name":"第一人"},{"userId":"d2","name":"李设计"}])
        solution=self.project("方案项目")
        self.leads(solution,solution=[{"userId":"s2","name":"李方案"}])
        self.assertEqual(self.payload(personSearch="李")["total"],3)
        self.assertEqual(self.payload(personSearch="D2")["items"][0]["id"],design.id)
        self.assertEqual(self.payload(personSearch="sales-a")["total"],3)

    def test_dates_are_inclusive_and_invalid_ranges_are_rejected(self):
        self.project("起日",started="2026-11-01")
        self.project("止日",started="2026-11-05")
        self.project("之后",started="2026-11-06")
        self.assertEqual(self.payload(startedFrom="2026-11-01",startedTo="2026-11-05")["total"],2)
        self.assertEqual(self.payload(startedFrom="2026-11-05",startedTo="2026-11-05")["items"][0]["name"],"止日")
        for query in [{"startedFrom":"2026-02-30"},{"startedTo":"2026/11/05"},{"startedFrom":"2026-11-06","startedTo":"2026-11-05"}]:
            response,_=self.listing(**query);self.assertEqual(response.status_code,400)

    def test_active_parallel_nodes_match_either_but_disabled_or_pending_nodes_do_not(self):
        p=self.project("并行")
        p.nodes.update(status="pending")
        p.nodes.filter(node_key__in=["early-plan","budget-match"]).update(status="active")
        p.nodes.filter(node_key="project-filing").update(status="active",enabled=False)
        for node in ("early-plan","budget-match"):
            item=self.payload(nodeKey=node)["items"][0]
            self.assertEqual(item["latestStage"],"前期方案、预算匹配")
        self.assertEqual(self.payload(nodeKey="project-filing")["total"],0)
        self.assertEqual(self.payload(nodeKey="late-plan")["total"],0)
        p.status="completed";p.current_node_key="early-plan";p.save(update_fields=["status","current_node_key"])
        self.assertEqual(self.payload(nodeKey="early-plan")["total"],1)

    def test_task_states_use_independent_tasks_and_returned_work_is_not_ordinary_in_progress(self):
        for status in ["not_started","in_progress","pending_review","completed","rejected"]:
            p=self.project(status)
            self.task(p,status="in_progress" if status=="rejected" else status,review="rejected" if status=="rejected" else "not_submitted")
        extra=self.project("无有效任务")
        self.task(extra,deleted=True);self.task(extra,status="cancelled")
        for status in ["not_started","in_progress","pending_review","completed","rejected"]:
            payload=self.payload(taskStatus=status)
            self.assertEqual([p["name"] for p in payload["items"]],[status])
        item=next(p for p in self.payload()["items"] if p["id"]==extra.id)
        self.assertEqual((item["completedTaskCount"],item["taskCount"]),(0,0))

    def test_filters_intersect_before_grouping_and_pagination_and_export(self):
        p=self.project("目标",source="match",stage="挂网投标",nature=["集成"],name="指定销售",amount="1230000")
        self.task(p,status="completed")
        self.project("不匹配性质",source="other",stage="挂网投标",nature=["家具"],name="指定销售")
        query=dict(allowed=["match","other"],nameSearch="目标",personSearch="指定",nature="集成",nodeKey="early-approval",crmStage="挂网投标",startedFrom="2026-11-05",startedTo="2026-11-05",taskStatus="completed",groupBy="nature",pageSize=1)
        payload=self.payload(**query)
        self.assertEqual(payload["summary"]["count"],1)
        self.assertEqual(payload["groups"][0]["count"],1)
        self.assertEqual(payload["groups"][0]["items"][0]["completedTaskCount"],1)
        response,_=self.listing(**query,export="csv")
        rows=list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"))))
        self.assertEqual(len(rows),2)
        self.assertEqual(rows[1][9],"123.00")
        self.assertEqual(rows[1][10:12],["1","1"])

    def test_all_five_modes_multimembership_dedup_and_zero_vs_unknown_amount(self):
        p=self.project("多成员",nature=["集成","家具"],amount="0")
        self.leads(p,design=[{"userId":"a","name":"甲"},{"userId":"b","name":"乙"}])
        self.project("空值")
        for mode in ["all","nature","stage","sales","design"]:
            payload=self.payload(groupBy=mode)
            self.assertEqual(payload["summary"]["count"],2)
            self.assertEqual(payload["summary"]["amount"],"0.00")
        payload=self.payload(groupBy="design")
        self.assertEqual(payload["groupMembershipCount"],3)
        self.assertEqual(len(payload["groups"]),3)
        unknown=next(g for g in payload["groups"] if g["key"]=="design:__empty__")
        self.assertIsNone(unknown["amount"])

    def test_group_item_pagination_and_unknown_group_do_not_return_other_groups(self):
        for index in range(23):self.project(f"集成-{index}",nature=["集成"],amount="10000")
        self.project("家具",nature=["家具"])
        payload=self.payload(groupBy="nature",pageSize=20)
        group=payload["groups"][0]
        self.assertEqual((group["total"],group["count"],len(group["items"])),(23,23,20))
        self.assertEqual(group["amount"],"230000.00")
        payload=self.payload(groupBy="nature",groupKey="nature:集成",page=2)
        self.assertEqual((payload["total"],len(payload["items"])),(23,3))
        self.assertEqual(self.payload(groupBy="nature",groupKey="nature:unknown")["items"],[])
        self.assertEqual(self.payload(groupBy="all",groupKey="nature:家具")["total"],24)

    def test_group_list_is_itself_paginated_without_losing_global_totals(self):
        for index in range(12):self.project(f"分组-{index}",owner=str(index),name=str(index))
        first=self.payload(groupBy="sales")
        second=self.payload(groupBy="sales",groupPage=2)
        self.assertEqual((first["groupTotal"],len(first["groups"]),len(second["groups"])),(12,10,2))
        self.assertEqual(second["summary"]["count"],12)
        self.assertFalse({g["key"] for g in first["groups"]}&{g["key"] for g in second["groups"]})

    def test_invalid_parameters_rejected_instead_of_silently_widening_scope(self):
        for query in [{"groupBy":"bad"},{"nodeKey":"20"},{"crmStage":"合同签订"},{"taskStatus":"cancelled"},
                      {"page":0},{"page":"abc"},{"pageSize":101},{"groupPage":-1},{"nameSearch":"x"*201}]:
            with self.subTest(query=query):
                response,_=self.listing(**query);self.assertEqual(response.status_code,400)

    def test_csv_handles_commas_quotes_newlines_and_formula_injection(self):
        p=self.project('=危险,"名称"\n下一行',amount="0")
        p.customer="@客户";p.save(update_fields=["customer"])
        response,_=self.listing(export="csv")
        rows=list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"))))
        self.assertTrue(rows[1][0].startswith("'="))
        self.assertEqual(rows[1][1],"'@客户")
        self.assertEqual(rows[1][9],"0.00")

    def test_crm_failure_returns_only_local_data_and_explicit_source_error(self):
        self.project("本地")
        self.project("来源不可读",source="hidden",stage="方案渗透")
        request=self.request("get","/")
        with patch.object(views,"sync_crm_presales",side_effect=services.DomainValidationError("CRM 无权限")):
            response=presales_project_query(request)
        payload=self.data(response)
        self.assertEqual(payload["total"],1)
        self.assertEqual(payload["crmSyncError"],"CRM 无权限")

    def test_query_count_does_not_grow_with_projects_or_group_members(self):
        self.project("单个",nature=["集成"])
        _,small=self.listing(groupBy="nature")
        for index in range(30):self.project(f"批量-{index}",nature=["集成","家具"])
        _,large=self.listing(groupBy="nature")
        self.assertLessEqual(large,small+1)

    def test_role_permissions_wechat_and_proxy_effective_identity(self):
        from .models import AppPermissionRule
        self.project("仅授权管理端")
        for role in ("sales","service","admin"):
            user="query-"+role
            AppPermissionRule.objects.create(permission=role,scope_type="employee",target_id=user)
            request=self.request("get","/",admin=False,user_id=user)
            with patch.object(views,"sync_crm_presales"):
                self.assertEqual(presales_project_query(request).status_code,200)
        request=self.request("get","/",admin=True)
        request.auth_token_claims={"chn":"wechat-mini"}
        self.assertEqual(presales_project_query(request).status_code,403)
        request=self.request("get","/",admin=False,proxy=True,user_id="unassigned")
        self.assertEqual(presales_project_query(request).status_code,403)

    def test_query_is_read_only_and_rejects_post(self):
        request=self.request("post","/api/after-sales-2/presales/project-query",payload={"name":"意外写入"})
        response=presales_project_query(request)
        self.assertEqual(response.status_code,405)
        self.assertEqual(ServiceProject.objects.count(),0)

    def test_new_crm_stages_are_imported_without_renaming_contract_stages(self):
        from .test_crm_source import opportunity
        for stage in ("待开标评审","中标公示","项目采购"):
            row=opportunity("query-"+stage,stage=stage)
            project=crm_source._sync_row(self.request("post","/"),row)
            self.assertEqual(project.crm_snapshot["stage"],stage)
        self.assertEqual(self.payload(allowed=["query-"+stage for stage in ("待开标评审","中标公示","项目采购")])["total"],3)

    def test_sales_with_same_name_are_separate_groups_by_id(self):
        self.project("同名甲",owner="first",name="同名销售")
        self.project("同名乙",owner="second",name="同名销售")
        payload=self.payload(groupBy="sales")
        self.assertEqual({g["key"] for g in payload["groups"]},{"sales:first","sales:second"})

    def test_revoked_crm_scope_never_reuses_previous_query_results(self):
        self.project("原本可见",source="revoked",stage="方案渗透",nature=["机密性质"])
        self.assertEqual(self.payload(allowed=["revoked"])["total"],1)
        payload=self.payload(allowed=[])
        self.assertEqual(payload["total"],0)
        self.assertNotIn("机密性质",payload["options"]["natures"])

    def test_anonymous_http_request_is_rejected_by_auth_middleware(self):
        response=self.client.get("/api/after-sales-2/presales/project-query")
        self.assertEqual(response.status_code,401)

    def test_http_auth_routing_query_export_and_proxy_checks(self):
        self.project("HTTP项目",nature=["集成"],amount="10000")
        admin={"userId":"system-admin","name":"管理员","canUseSystemAdmin":True,
               "claims":{"chn":"dingtalk","aud":"platform"}}
        with patch("platform_auth.middleware.introspect_auth_token",return_value=admin), patch.object(views,"sync_crm_presales"):
            response=self.client.get("/api/after-sales-2/presales/project-query",{"nature":"集成"},HTTP_AUTHORIZATION="Bearer isolated-test")
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.json()["items"][0]["name"],"HTTP项目")
            response=self.client.get("/api/after-sales-2/presales/project-query",{"export":"csv"},HTTP_AUTHORIZATION="Bearer isolated-test")
            self.assertEqual(response.status_code,200)
            self.assertTrue(response["Content-Type"].startswith("text/csv"))
            response=self.client.get("/api/after-sales-2/presales/project-query",{"startedFrom":"invalid"},HTTP_AUTHORIZATION="Bearer isolated-test")
            self.assertEqual(response.status_code,400)
        proxy={**admin,"userId":"unassigned-proxy","actorUserId":"system-admin","isProxying":True,"canUseSystemAdmin":False}
        with patch("platform_auth.middleware.introspect_auth_token",return_value=proxy):
            response=self.client.get("/api/after-sales-2/presales/project-query",HTTP_AUTHORIZATION="Bearer isolated-proxy")
            self.assertEqual(response.status_code,403)

    def test_group_pages_survive_a_background_refresh_and_reject_invalid_values(self):
        import json
        for index in range(23):self.project(f"持久分页-{index}",nature=["集成"])
        payload=self.payload(groupBy="nature",groupPages=json.dumps({"nature:集成":2}))
        self.assertEqual((payload["groups"][0]["page"],len(payload["groups"][0]["items"])),(2,3))
        for raw in ("bad","[]",'{"nature:集成":0}','{"nature:集成":true}'):
            response,_=self.listing(groupBy="nature",groupPages=raw)
            self.assertEqual(response.status_code,400)

    def test_level_and_urgency_filter_full_scope_for_groups_pagination_and_csv(self):
        for index in range(4):
            project = self.project(f'等级筛选{index}', nature=['集成'])
            project.business_data['projectInfo'].update({
                'projectLevel': '重要，金额大' if index < 3 else '常规，金额小',
                'urgency': '非常紧急' if index != 2 else '一般',
                'totalArea': '0.00' if index == 0 else '144.80', 'designArea': None,
            })
            project.save(update_fields=['business_data'])
        filters = dict(projectLevel='重要，金额大', urgency='非常紧急', groupBy='nature', pageSize=1)
        payload = self.payload(**filters)
        self.assertEqual(payload['total'], 2)
        self.assertEqual(payload['summary']['totalArea'], '144.80')
        self.assertEqual(payload['summary']['knownTotalAreaCount'], 2)
        self.assertIsNone(payload['summary']['designArea'])
        self.assertEqual(payload['groups'][0]['count'], 2)
        self.assertIn('urgency', payload['supportedFilters'])
        first = self.payload(**{**filters, 'groupBy': 'all'})
        second = self.payload(**{**filters, 'groupBy': 'all'}, page=2)
        self.assertNotEqual(first['items'][0]['id'], second['items'][0]['id'])
        response, _ = self.listing(**filters, export='csv')
        rows = list(csv.reader(io.StringIO(response.content.decode('utf-8-sig'))))
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[1][12:14], ['重要，金额大', '非常紧急'])
        self.assertEqual({row[14] for row in rows[1:]}, {'0.00', '144.80'})
        for query in ({'projectLevel':'任意等级'}, {'urgency':'未知紧急程度'}):
            self.assertEqual(self.listing(**query)[0].status_code, 400)
