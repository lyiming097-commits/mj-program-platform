from django.test import TestCase, override_settings
from django.utils import timezone

from .models import TaskHistoryLog, TaskItem, TaskProcessReadState, TaskProcessRecord
from . import test_task_people as people


@override_settings(ALLOWED_HOSTS=["testserver"], CSRF_TRUSTED_ORIGINS=[])
class TaskHistoryFeedTests(TestCase):
    setUp = people.TaskPeopleTests.setUp

    def process(self, action="progress", text="人工说明", **values):
        return TaskProcessRecord.objects.create(
            task=self.task, action=action, from_stage="processing", to_stage="processing",
            content_text=text, content_html=f"<p>{text}</p>" if text else "",
            actor_user_id="manager", actor_name="主管", task_version=self.task.version, **values,
        )

    def history(self, **values):
        defaults = dict(target_type="task", target_id=str(self.task.pk), action="updated", action_label="修改任务")
        defaults.update(values)
        return TaskHistoryLog.objects.create(**defaults)

    def feed(self, **params):
        response = self.client.get(f"/api/task-management/history/task/{self.task.pk}",
                                   {"includeProcess": "true", **params}, secure=True)
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def test_detailed_history_links_once_and_includes_orphan_process_records(self):
        linked = self.process(text="同样的内容")
        orphan = self.process(text="同样的内容")
        audit = self.history(action="progress", action_label="登记处理", details={"processRecordId": str(linked.pk)},
                             summary="登记处理\n【处理说明】同样的内容")
        edit = self.history(details={"changes": [{"field": "content", "label": "标题", "before": "原", "after": "新"}]})
        result = self.feed()
        self.assertEqual(result["total"], 3)
        self.assertEqual([row["id"] for row in result["items"]], [str(edit.pk), str(audit.pk), f"process-{orphan.pk}"])
        note = result["items"][1]
        self.assertEqual(note["processRecord"]["contentHtml"], "<p>同样的内容</p>")
        self.assertEqual(note["summary"], "登记处理")
        self.assertFalse(TaskProcessReadState.objects.exists())

    def test_pages_cover_both_sources_without_dropping_records(self):
        for index in range(7):
            self.process(text=f"进度{index}")
            self.history()
        pages = [self.feed(page=number, pageSize=3) for number in range(1, 6)]
        ids = [row["id"] for page in pages for row in page["items"]]
        self.assertEqual(len(ids), 14)
        self.assertEqual(len(set(ids)), 14)
        self.assertTrue(all(page["total"] == 14 for page in pages))
        self.assertFalse(pages[-1]["hasMore"])

    def test_creation_is_not_duplicated_and_empty_actions_stay_in_history(self):
        self.process(action="created", text="")
        self.history(action="created", action_label="创建任务")
        self.process(action="completed", text="")
        self.assertEqual(self.feed()["total"], 2)

    def test_location_and_task_permissions_still_apply(self):
        self.history(node_id="timeline:private", summary="别人的私人布局")
        self.history(node_id="999999", summary="其他视图")
        public = self.history(summary="修改标题")
        self.assertEqual([row["id"] for row in self.feed()["items"]], [str(public.pk)])
        response = self.client.get(f"/api/task-management/history/task/{self.task.pk}",
                                   {"includeProcess": "true", "nodeId": "999999"}, secure=True)
        self.assertEqual(response.status_code, 404)
        self.identity["userId"] = "other"
        self.assertEqual(self.client.get(self.endpoint + "/process-records", {"contentOnly": "true"}, secure=True).status_code, 404)
        self.assertEqual(self.client.get(f"/api/task-management/history/task/{self.task.pk}",
                                        {"includeProcess": "true"}, secure=True).status_code, 404)

    def test_foreign_process_id_cannot_expose_another_task(self):
        other = TaskItem.objects.create(content="私密任务")
        private = TaskProcessRecord.objects.create(task=other, action="progress", content_text="私密内容", task_version=1)
        self.history(details={"processRecordId": str(private.pk)})
        self.assertNotIn("processRecord", self.feed()["items"][0])

    def test_manual_content_filter_is_applied_before_pagination(self):
        for action in ("created", "transferred"):
            self.process(action=action, text="自动说明")
        self.process(text="\u200b\u00a0\n")
        self.process(action="completed", text="")
        completion = self.process(action="completed", text="提交时的说明")
        TaskProcessRecord.objects.filter(pk=completion.pk).update(to_stage="completed")
        image = self.process(text="[图片]")
        result = self.client.get(self.endpoint + "/process-records", {"contentOnly": "true", "pageSize": 1}, secure=True)
        self.assertEqual(result.status_code, 200, result.content)
        body = result.json()
        self.assertEqual((body["total"], body["totalPages"]), (2, 2))
        self.assertEqual(body["items"][0]["id"], str(image.pk))
        self.assertEqual(body["latestTerminalRecord"]["id"], str(completion.pk))
        self.assertEqual(body["processThroughId"], str(image.pk))
        self.assertTrue(body["contentOnly"])
        self.assertEqual(self.client.get(self.endpoint + "/process-records", secure=True).json()["total"], 6)

    def test_legacy_history_response_is_unchanged_unless_requested(self):
        self.process()
        audit = self.history()
        result = self.client.get(f"/api/task-management/history/task/{self.task.pk}", secure=True).json()
        self.assertEqual([row["id"] for row in result["items"]], [str(audit.pk)])
        self.assertFalse(result["includesProcess"])

    def test_numeric_links_and_malformed_legacy_links_are_safe(self):
        record = self.process()
        self.history(action="progress", details={"processRecordId": record.pk})
        for raw in ("9" * 100, "9999999999999999999", "²", None, {}):
            self.history(details={"processRecordId": raw})
        result = self.feed()
        self.assertEqual(result["total"], 6)
        self.assertEqual(sum("processRecord" in row for row in result["items"]), 1)

    def test_post_completion_notes_do_not_replace_actual_completion_time(self):
        completion = self.process(action="completed", text="")
        note = self.process(text="补充说明")
        TaskProcessRecord.objects.filter(pk__in=(completion.pk, note.pk)).update(to_stage="completed")
        response = self.client.get(self.endpoint + "/process-records", {"contentOnly": "true"}, secure=True)
        self.assertEqual(response.json()["latestTerminalRecord"]["id"], str(completion.pk))

    def test_history_snapshot_freezes_both_sources_across_concurrent_appends(self):
        originals = []
        for index in range(4):
            originals.append(f"process-{self.process(text=f'旧登记{index}').pk}")
            originals.append(str(self.history(summary=f"旧历史{index}").pk))
        first = self.feed(pageSize=2)
        for index in range(4):
            record = self.process(text=f"新登记{index}")
            self.history(details={"processRecordId": str(record.pk)})
        pages = [first] + [self.feed(page=number, pageSize=2, snapshot=first["snapshot"]) for number in range(2, 5)]
        actual = [item["id"] for page in pages for item in page["items"]]
        self.assertCountEqual(actual, originals)
        self.assertEqual(len(set(actual)), len(actual))
        self.assertTrue(all(page["total"] == 8 and page["snapshot"] == first["snapshot"] for page in pages))
        self.assertFalse(pages[-1]["hasMore"])
        self.assertEqual(self.feed()["total"], 12)

    def test_process_snapshot_is_stable_and_overflow_does_not_repeat_last_page(self):
        originals = [str(self.process(text=f"登记{index}").pk) for index in range(5)]
        endpoint = self.endpoint + "/process-records"
        params = {"contentOnly": "true", "pageSize": 2}
        first = self.client.get(endpoint, params, secure=True).json()
        for _ in range(4):
            self.process()
        pages = [first] + [self.client.get(endpoint, {**params, "snapshot": first["snapshot"], "page": page},
            secure=True).json() for page in range(2, 4)]
        self.assertCountEqual([row["id"] for page in pages for row in page["items"]], originals)
        overflow = self.client.get(endpoint, {**params, "snapshot": first["snapshot"], "page": 4}, secure=True).json()
        self.assertEqual(overflow["items"], [])
        self.assertEqual(overflow["page"], 4)

    def test_snapshot_same_timestamp_order_is_stable_across_both_tables(self):
        moment = timezone.now()
        originals = []
        for _ in range(4):
            originals.extend((str(self.history().pk), f"process-{self.process().pk}"))
        TaskHistoryLog.objects.all().update(created_at=moment)
        TaskProcessRecord.objects.all().update(created_at=moment)
        first = self.feed(pageSize=3)
        self.history()
        self.process()
        TaskHistoryLog.objects.all().update(created_at=moment)
        TaskProcessRecord.objects.all().update(created_at=moment)
        pages = [first] + [self.feed(page=page, pageSize=3, snapshot=first["snapshot"]) for page in (2, 3)]
        ids = [item["id"] for page in pages for item in page["items"]]
        self.assertCountEqual(ids, originals)
        self.assertEqual(len(set(ids)), len(ids))

    def test_snapshot_rejects_tampering_different_feed_and_revoked_permissions(self):
        self.history()
        snapshot = self.feed()["snapshot"]
        endpoint = f"/api/task-management/history/task/{self.task.pk}"
        for params in ({"snapshot": snapshot + "x", "includeProcess": "true"},
                {"snapshot": snapshot},
                {"snapshot": snapshot, "includeProcess": "true", "nodeId": str(self.node.pk)}):
            response = self.client.get(endpoint, params, secure=True)
            self.assertEqual(response.status_code, 400, response.content)
            self.assertEqual(response.json()["code"], "INVALID_HISTORY_SNAPSHOT")
        response = self.client.get(self.endpoint + "/process-records", {"snapshot": snapshot}, secure=True)
        self.assertEqual(response.status_code, 400)
        self.identity["userId"] = "other"
        response = self.client.get(endpoint, {"snapshot": snapshot, "includeProcess": "true"}, secure=True)
        self.assertEqual(response.status_code, 404)
