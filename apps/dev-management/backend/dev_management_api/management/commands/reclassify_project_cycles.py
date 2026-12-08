"""Explicit, reviewed one-time maintenance. Never called by startup or reads."""
import hashlib
import json
import os
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.http import HttpRequest
from django.utils import timezone

from ...projects.cycles import DEFAULT_PROJECT_CYCLES, default_project_cycle
from ...projects.models import DevelopmentProject
from ...shared.audit import record_audit_change


PLAN_PURPOSE = "dev-management-project-cycle-reclassification"


def project_state(project):
    extension = project.extension
    if not isinstance(extension, dict):
        raise CommandError(f"项目 {project.pk} 的扩展属性不是对象，请先核对；未执行归类。")
    return {
        "id": project.pk,
        "projectType": project.project_type,
        "updatedAt": project.updated_at.isoformat(),
        "extensionSha256": hashlib.sha256(json.dumps(extension, sort_keys=True, ensure_ascii=False).encode()).hexdigest(),
        "beforeCyclePresent": "cycle" in extension,
        "beforeCycle": extension.get("cycle"),
        "afterCycle": default_project_cycle(project.project_type),
    }


class Command(BaseCommand):
    help = "按项目类型一次性重设周期；默认只读预览，正式执行必须使用已核对的 --plan-file 和 --apply。"

    def add_arguments(self, parser):
        parser.add_argument("--plan-file", help="预览时新建私有 JSON 清单；执行时读取该清单，不扩展目标范围。")
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--actor-user-id", default="", help="执行人的平台稳定 ID；写入必填。")

    def handle(self, *args, **options):
        plan_path = options.get("plan_file")
        if options["apply"]:
            actor = options["actor_user_id"].strip()
            if not plan_path or not actor:
                raise CommandError("--apply 必须指定已核对的 --plan-file 和 --actor-user-id。")
            try:
                plan = json.loads(Path(plan_path).read_text(encoding="utf-8"))
            except (OSError, ValueError) as error:
                raise CommandError(f"无法读取归类清单：{error}") from error
            changed = self.apply_plan(plan, actor)
            self.stdout.write(f"已归类 {changed} 个项目；修改前后值已记录审计，原清单请与数据库备份一同保留。")
            return

        projects = DevelopmentProject.objects.filter(deleted_at__isnull=True).order_by("pk")
        plan = {
            "purpose": PLAN_PURPOSE,
            "version": 1,
            "generatedAt": timezone.now().isoformat(),
            "projects": [project_state(project) for project in projects.filter(project_type__in=DEFAULT_PROJECT_CYCLES)],
        }
        if plan_path:
            try:
                descriptor = os.open(plan_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
                    json.dump(plan, stream, ensure_ascii=False, indent=2)
                    stream.write("\n")
            except OSError as error:
                raise CommandError(f"无法新建清单（不会覆盖已有文件）：{error}") from error
        self.stdout.write(json.dumps(plan, ensure_ascii=False, indent=2))
        self.stdout.write(f"只读预览，未修改项目；未知类型 {projects.exclude(project_type__in=DEFAULT_PROJECT_CYCLES).count()} 个保持原样。")

    @transaction.atomic
    def apply_plan(self, plan, actor):
        if not isinstance(plan, dict) or plan.get("purpose") != PLAN_PURPOSE or plan.get("version") != 1:
            raise CommandError("归类清单格式或版本不正确。")
        rows = plan.get("projects")
        if not isinstance(rows, list):
            raise CommandError("归类清单缺少项目列表。")
        ids = []
        for row in rows:
            if not isinstance(row, dict) or type(row.get("id")) is not int or row["id"] <= 0:
                raise CommandError("归类清单包含无效项目。")
            if not isinstance(row.get("projectType"), str) or not default_project_cycle(row["projectType"]) or row.get("afterCycle") != default_project_cycle(row["projectType"]):
                raise CommandError("归类清单中的类型与目标周期不匹配。")
            ids.append(row["id"])
        if len(set(ids)) != len(ids):
            raise CommandError("归类清单包含重复项目。")
        projects = {project.pk: project for project in DevelopmentProject.objects.select_for_update()
                    .filter(pk__in=ids, deleted_at__isnull=True).order_by("pk")}
        # Validate every row before any write; deletion, type changes, manual edits
        # and replay of an applied plan all abort the complete transaction.
        for row in rows:
            project = projects.get(row["id"])
            if project is None or project_state(project) != row:
                raise CommandError(f"项目 {row['id']} 已变更或删除，或清单已执行；整批未写入，请重新核对。")
        request = HttpRequest()
        request.auth_user_id = actor
        request.auth_user_name = actor
        request.auth_actor_user_id = actor
        request.auth_actor_name = actor
        changed = 0
        for row in rows:
            project = projects[row["id"]]
            if project.extension.get("cycle") == row["afterCycle"]:
                continue
            before = dict(project.extension)
            project.extension = {**before, "cycle": row["afterCycle"]}
            # Refresh timestamps so compact/detail caches see the changed cycle.
            DevelopmentProject.objects.filter(pk=project.pk).update(extension=project.extension, updated_at=timezone.now())
            record_audit_change(
                request, object_type="project", object_id=project.pk,
                object_label_snapshot=project.name, action="update", summary="按项目类型统一设置周期",
                before={"extension": before}, after={"extension": project.extension},
            )
            changed += 1
        return changed
