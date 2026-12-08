"""Loopback-only browser fixture: real mall APIs, isolated DB/media, no production access."""
import json
import logging
import os
from pathlib import Path
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlsplit
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[4]
OUT = Path(os.environ["MALL_TEST_OUTPUT"])
OUT.mkdir(parents=True, exist_ok=True)
if (OUT / "fixtures.sqlite3").exists():
    raise RuntimeError("Use an empty test output directory")
sys.path[:0] = [str(ROOT / "apps/maijie-mall/backend"), str(ROOT / "packages/platform-backend")]
os.environ.update(DJANGO_SETTINGS_MODULE="mj_backend.settings", DB_ENGINE="sqlite", SQLITE_NAME=str(OUT / "fixtures.sqlite3"),
                  MEDIA_ROOT=str(OUT / "media"), REDIS_URL="", DJANGO_DEBUG="0")
import django
django.setup()
logging.getLogger("maijie_mall_api").addHandler(logging.FileHandler(OUT / "backend-errors.log"))
from django.conf import settings
from django.core.management import call_command
from django.db import close_old_connections
from django.test import RequestFactory
from django.urls import resolve
from maijie_mall_api.models import AppUser, Opportunity, Permission, Role, Solution, SolutionItem, SolutionTemplate
from maijie_mall_api.test_solution_word_attachments import word_document
from maijie_mall_api.views_templates import _template_payload_from_solution

call_command("migrate", verbosity=0, interactive=False)
owner = AppUser.objects.create(auth_user_id="word-test-owner", name="附件隔离验收", can_use_system_admin=True)
reader = AppUser.objects.create(auth_user_id="word-test-reader", name="附件只读验收")
read_role = Role.objects.create(code="word_test_reader", name="附件查看")
read_role.permissions.add(Permission.objects.get(code="opportunity.menu"))
reader.roles.add(read_role)
users = {"owner": owner, "reader": reader}
cases = []
opportunity_ids = []
single_classroom = os.environ.get("MALL_WORD_SINGLE_CLASSROOM") == "1"
for project in (True, False):
    for scope in (None, "company", "personal"):
        key = f"{scope or 'solution'}-{'project' if project else 'product'}"
        opportunity = Opportunity.objects.create(name="附件隔离验收项目", owner=owner, created_by=owner, order_type="项目销售" if project else "产品销售")
        opportunity_ids.append(opportunity.pk)
        room = "教室一" if project else "未分组"
        solution = Solution.objects.create(opportunity=opportunity, name="智慧教室方案 · 附件验收", created_by=owner, version_no=1,
            review_status="approved", is_current=True, classroom_configs=({"教室一": {"count": 1}} if single_classroom else {"教室一": {"count": 1}, "教室二": {"count": 1}}) if project else {})
        for index in range(2):
            SolutionItem.objects.create(solution=solution, classroom_type=room, quantity=2, unit_price=100, a1_unit_price=60,
                cost_price=60, dealer_unit_price=100, actual_factory_unit_price=100, bid_unit_price=100,
                snapshot_json={"name": f"教学设备 {index + 1}", "unit": "台", "brand": "迈杰", "model": "MJ-WORD-01"})
        obj = solution
        kind = "solutions"
        if scope:
            payload = _template_payload_from_solution(solution)
            if project:
                payload["extraClassrooms"] = [{"name": name} for name in solution.classroom_configs]
            obj = SolutionTemplate.objects.create(name=solution.name, business_type="project" if project else "product", scope=scope,
                owner=owner if scope == "personal" else None, created_by=owner, updated_by=owner, payload=payload)
            kind = "solution-templates"
        cases.append({"key": key, "project": project, "singleClassroom": project and single_classroom, "scope": scope, "id": obj.pk, "opportunity": opportunity.pk,
                      "endpoint": f"/{kind}/{obj.pk}", "path": f"/solution-templates/{obj.pk}/edit?tab={scope}" if scope else f"/opportunity/{opportunity.pk}/solution/{obj.pk}"})

patch("maijie_mall_api.views_sales._crm_visible_opportunity_ids", return_value=opportunity_ids).start()
patch("maijie_mall_api.views_sales.sync_crm_opportunities", return_value=opportunity_ids).start()
patch("maijie_mall_api.views_catalog.sync_product_catalog", return_value=False).start()
# Production uses the binary installed in the mall image. Host browser tests may
# supply a disposable container wrapper, using the same isolated conversion code.
if os.environ.get("MALL_WORD_OFFICE_BINARY"):
    settings.SOLUTION_WORD_OFFICE_BINARY = os.environ["MALL_WORD_OFFICE_BINARY"]
fixtures = OUT / "files"
fixtures.mkdir()
(fixtures / "方案说明.docx").write_bytes(word_document())
(fixtures / "旧版方案.doc").write_bytes((ROOT / "apps/maijie-mall/backend/maijie_mall_api/testdata/solution-word.doc").read_bytes())
factory = RequestFactory()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.dispatch()

    def do_POST(self):
        self.dispatch()

    def do_PUT(self):
        self.dispatch()

    def do_DELETE(self):
        self.dispatch()

    def dispatch(self):
        close_old_connections()
        user = users.get(self.headers.get("X-Review-User", "owner"), reader)
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        response = None
        try:
            match = resolve(urlsplit(self.path).path)
            request = factory.generic(self.command, self.path, data=body, content_type=self.headers.get("Content-Type", "application/json"))
            request.auth_user_id, request.auth_user_name = user.auth_user_id, user.name
            request.auth_actor_user_id, request.auth_actor_name, request.auth_is_proxy = "", "", False
            request.auth_can_use_system_admin = user.pk == owner.pk
            response = match.func(request, *match.args, **match.kwargs)
            content = b"".join(response.streaming_content) if getattr(response, "streaming", False) else response.content
            self.send_response(response.status_code)
            for key, value in response.items():
                if key.lower() not in {"content-length", "connection"}:
                    self.send_header(key, value)
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)
            with (OUT / "api-access.jsonl").open("a") as log:
                record = {"method": self.command, "path": self.path, "user": user.auth_user_id, "status": response.status_code}
                if self.command == "POST" and self.path.endswith("/word-attachments"):
                    record["upload_sizes"] = {key: value.size for key, value in request.FILES.items()}
                if response.status_code >= 400:
                    record["error"] = content.decode("utf-8", errors="replace")
                log.write(json.dumps(record) + "\n")
        except Exception as error:
            import traceback
            traceback.print_exc()
            content = json.dumps({"fixtureError": str(error)}).encode()
            self.send_response(500)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)
        finally:
            if response is not None:
                response.close()
            close_old_connections()


# Serialize fixture requests: SQLite has a single writer; production uses PostgreSQL.
server = HTTPServer(("127.0.0.1", 0), Handler)
info = {"origin": f"http://127.0.0.1:{server.server_port}", "cases": cases, "files": str(fixtures)}
(OUT / "server-info.json").write_text(json.dumps(info, ensure_ascii=False))
print(json.dumps(info), flush=True)
server.serve_forever()
