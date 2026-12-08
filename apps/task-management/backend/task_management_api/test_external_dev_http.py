"""Both applications' real HTTP APIs, with isolated Auth and databases.

Run explicitly with TASK_DEV_PROVIDER_SOURCE_ROOT pointing at the dev backend;
regular single-app tests skip this cross-app integration fixture.
"""
import json
import os
import select
import subprocess
import sys
import time
import uuid
from contextlib import ExitStack
from unittest import skipUnless
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from django.test import LiveServerTestCase, override_settings

from .models import ExternalTaskBinding, ExternalTaskOperation, TaskWorkspace, TaskTreeNode


@skipUnless(os.environ.get("TASK_DEV_PROVIDER_SOURCE_ROOT"), "requires explicit isolated dev backend mount")
@override_settings(ALLOWED_HOSTS=["localhost", "127.0.0.1", "testserver"])
class DevProviderHTTPTests(LiveServerTestCase):
    def test_source_creation_discovery_edit_complete_reference_archive_revoke_and_delete(self):
        from platform_auth.client import AuthIntrospectionError
        from .task_dashboard_inbox import handling_times
        root = os.environ["TASK_DEV_PROVIDER_SOURCE_ROOT"]
        self.assertEqual(os.environ["DB_HOST"], "127.0.0.1")
        self.assertTrue(os.environ["DB_NAME"].startswith("pilot_"))
        process = subprocess.Popen([sys.executable, "-m", "dev_management_api.tests.task_provider_http_server"],
            cwd=root, env={**os.environ, "DB_NAME": "pilot_dev_http", "TASK_PROVIDER_HTTP_TEST": "1"},
            stdout=subprocess.PIPE, text=True)
        def stop():
            process.terminate()
            try: process.wait(timeout=20)
            except subprocess.TimeoutExpired:
                process.kill(); process.wait(timeout=5)
        self.addCleanup(stop)
        deadline, ready = time.monotonic() + 60, None
        while time.monotonic() < deadline and process.poll() is None:
            if select.select([process.stdout], [], [], 1)[0]:
                line = process.stdout.readline()
                if line.startswith("READY "):
                    ready = json.loads(line[6:]); break
        self.assertIsNotNone(ready, "source server failed to start")

        def http(base, path, data=None, *, method=None, user="receiver", status=200):
            req = Request(base + path, data=json.dumps(data).encode() if data is not None else None,
                method=method or ("POST" if data is not None else "GET"), headers={
                    "Content-Type": "application/json", "Authorization": "Bearer pilot-" + user})
            try: response = urlopen(req, timeout=15)
            except HTTPError as error: response = error
            with response:
                raw = response.read()
                self.assertEqual(response.status, status, raw[:2000])
                return json.loads(raw)

        def auth(token, **kwargs):
            if token not in {"pilot-creator", "pilot-receiver", "pilot-other"}:
                raise AuthIntrospectionError("Invalid pilot token", 401)
            user = token.removeprefix("pilot-")
            return {"userId": user, "name": user, "actorUserId": user, "actorName": user,
                    "canUseSystemAdmin": False, "claims": {}}
        employees = [{"userId": user, "name": user, "rawName": user,
                      "status": "在职", "accountStatus": "启用", "departments": []}
                     for user in ("creator", "receiver", "other")]
        source = lambda path, *args, **kwargs: http(ready["url"], "/api/dev-management" + path, *args, **kwargs)
        local = lambda path, *args, **kwargs: http(self.live_server_url, "/api/task-management" + path, *args, **kwargs)
        with ExitStack() as stack:
            stack.enter_context(patch("platform_auth.middleware.introspect_auth_token", side_effect=auth))
            stack.enter_context(patch("task_management_api.task_views.get_auth_organization_snapshot", return_value=([], employees, 1)))
            stack.enter_context(patch("task_management_api.org_client.get_auth_organization_snapshot", return_value=([], employees, 1)))
            stack.enter_context(override_settings(TASK_EXTERNAL_PROVIDERS={"dev-management": {
                "name": "开发管理", "allowHttp": True, "baseUrl": ready["url"] + "/api/dev-management/task-provider"}}))
            TaskWorkspace.objects.create(key="default", name="HTTP联调", owner_user_id="creator")
            task = source("/tasks", {"projectId": ready["projectId"], "stageId": ready["stageId"],
                "name": "真实HTTP来源任务", "assigneeUserId": "receiver", "assignee": "receiver", "status": "进行中",
                "due": "2026-12-20"}, user="creator", status=201)
            source_id = f'project-task:{task["id"]}'
            synced = local("/external-task-sources/dev-management/sync", {})
            self.assertEqual(len(synced["items"]), 1)
            pk = synced["items"][0]["taskId"]
            local("/external-task-sources/dev-management/sync", {})
            local("/external-task-sources/dev-management/sync", {}, user="creator")
            self.assertEqual(ExternalTaskBinding.objects.count(), 1)
            rows = local("/external-task-sources/dev-management/tasks")["items"]
            self.assertEqual(rows[0]["content"], task["name"])
            self.assertIn(str(pk), json.dumps(local("/dashboard")))
            # A real local reference never creates a source task or changes its state.
            binding = ExternalTaskBinding.objects.select_related("task").get(task_id=pk)
            node = TaskTreeNode.objects.create(task=binding.task, tree_scope="person", tree_user_id="receiver",
                created_by="receiver", updated_by="receiver")
            position = (node.pk, node.sort_order, node.parent_node_id)
            self.assertEqual(local(f"/external-tasks/{pk}/locate", {})["locateId"], source_id)
            source(f'/tasks/{task["id"]}', {"name": "来源修改已同步"}, method="PATCH", user="creator")
            local("/external-task-sources/dev-management/renew", {"after": "0"})
            binding.refresh_from_db()
            invalid_op = str(uuid.uuid4())
            invalid = {"operationId": invalid_op, "expectedVersion": binding.source_version,
                       "command": {"action": "update", "fields": {"title": "长" * 256}}}
            rejected = local(f"/external-tasks/{pk}/commands", invalid)
            self.assertEqual((rejected["state"], rejected["code"]), ("rejected", "SOURCE_VALIDATION_FAILED"))
            self.assertEqual(local(f"/external-tasks/{pk}/commands", invalid), rejected)
            self.assertEqual(source(f'/tasks/{task["id"]}')["name"], "来源修改已同步")
            # Simulate interruption after the task server persisted intent but
            # before any source request. A fresh browser recovers via real HTTP.
            from .external_task_contract import digest
            lost_id, lost_command = uuid.uuid4(), {"action": "update", "fields": {"title": "断网后恢复标题"}}
            ExternalTaskOperation.objects.create(id=lost_id, binding=binding, user_id="receiver", actor_id="receiver",
                expected_version=binding.source_version, command=lost_command, fingerprint=digest({
                    "taskId": int(pk), "who": {"userId": "receiver", "actorId": "receiver"},
                    "command": lost_command, "version": binding.source_version}))
            self.assertEqual(local(f"/external-tasks/{pk}/operations")["items"][0]["operationId"], str(lost_id))
            recovered = local(f"/external-task-operations/{lost_id}/refresh", {})
            self.assertEqual(recovered["state"], "succeeded")
            self.assertEqual(source(f'/tasks/{task["id"]}')["name"], "断网后恢复标题")
            self.assertEqual(local(f"/external-task-operations/{lost_id}/refresh", {}), recovered)
            binding.refresh_from_db()
            op = str(uuid.uuid4())
            payload = {"operationId": op, "expectedVersion": binding.source_version, "command": {"action": "complete"}}
            completed = local(f"/external-tasks/{pk}/commands", payload)
            self.assertEqual(completed["state"], "succeeded", completed)
            self.assertEqual(local(f"/external-tasks/{pk}/commands", payload)["state"], "succeeded")
            native = source(f'/tasks/{task["id"]}', user="creator")
            self.assertIsNotNone(native["completedAt"])
            self.assertIn(native["status"], {"完成", "提前完成", "延期完成"})
            self.assertEqual(ExternalTaskOperation.objects.count(), 3)
            self.assertIn(int(pk), handling_times("receiver"))
            local("/external-task-sources/dev-management/sync", {})
            node.refresh_from_db()
            self.assertEqual((node.pk, node.sort_order, node.parent_node_id), position)
            binding.task.refresh_from_db()
            self.assertEqual(binding.task.workflow_stage, "completed")
            archive = local("/personal-archive")
            self.assertIn("断网后恢复标题", json.dumps(archive, ensure_ascii=False))
            # Source assignment is authoritative; a stale local lease cannot authorize a command.
            source(f'/tasks/{task["id"]}', {"assigneeUserId": "other", "assignee": "other"}, method="PATCH", user="creator")
            local("/external-task-sources/dev-management/renew", {"after": "0"})
            self.assertEqual(local("/external-task-sources/dev-management/tasks")["items"], [])
            local(f"/external-tasks/{pk}/locate", {}, status=404)
            self.assertTrue(TaskTreeNode.objects.filter(pk=node.pk).exists())
            local("/external-task-sources/dev-management/sync", {}, user="other")
            source(f'/tasks/{task["id"]}', method="DELETE", user="creator")
            local("/external-task-sources/dev-management/renew", {"after": "0"}, user="creator")
            binding.refresh_from_db()
            self.assertTrue(binding.deleted)
            self.assertTrue(TaskTreeNode.objects.filter(pk=node.pk).exists())
