from hashlib import sha256
import json
import sys

from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction

from hr_administration_api.models import (
    Department,
    DepartmentManager,
    DepartmentMembership,
    Employee,
    InitialDirectoryImport,
)


def unique_index(records, key):
    index = {record[key]: record for record in records}
    if len(index) != len(records):
        raise ValueError("目录主键重复")
    return index


def validate_departments(departments):
    for department in departments.values():
        ancestors = {department["code"]}
        parent_id = department["parent_id"]
        while parent_id is not None:
            if parent_id in ancestors or parent_id not in departments:
                raise ValueError("部门父级缺失或成环")
            ancestors.add(parent_id)
            parent_id = departments[parent_id]["parent_id"]


def validate_relationships(rows, departments, employees):
    seen = set()
    for row in rows:
        key = row["department_id"], row["employee_id"]
        if key in seen or key[0] not in departments or key[1] not in employees:
            raise ValueError("部门人员关系重复或引用缺失")
        seen.add(key)


class Command(BaseCommand):
    help = "将标准输入中的一次性组织目录快照导入空的人事数据库。"

    def handle(self, *args, **options):
        raw = sys.stdin.buffer.read()
        try:
            snapshot = json.loads(raw)
            if snapshot["schema_version"] != 1 or not snapshot["departments"] or not snapshot["employees"]:
                raise ValueError("目录为空或快照格式不受支持")
            departments = unique_index(snapshot["departments"], "code")
            employees = unique_index(snapshot["employees"], "staff_id")
            validate_departments(departments)
            validate_relationships(snapshot["memberships"], departments, employees)
            validate_relationships(snapshot["managers"], departments, employees)
            if any(row["status"] not in {Employee.ACTIVE, Employee.FORMER} for row in employees.values()):
                raise ValueError("人员状态超出支持范围")
            source_revision = int(snapshot["source_revision"])
            digest = sha256(raw).hexdigest()
        except (KeyError, TypeError, ValueError, OverflowError) as error:
            raise CommandError("组织快照校验失败，未导入。") from error
        try:
            with transaction.atomic():
                existing = InitialDirectoryImport.objects.filter(pk=1).first()
                if existing and existing.snapshot_sha256 == digest:
                    self.stdout.write("该快照已导入。")
                    return
                if existing or Department.objects.exists() or Employee.objects.exists():
                    raise CommandError("人事组织目录已有数据，初始化不能覆盖。")
                InitialDirectoryImport.objects.create(source_revision=source_revision, snapshot_sha256=digest)
                Department.objects.bulk_create([Department(**row) for row in departments.values()])
                Employee.objects.bulk_create([Employee(**row) for row in employees.values()])
                DepartmentMembership.objects.bulk_create([DepartmentMembership(**row) for row in snapshot["memberships"]])
                DepartmentManager.objects.bulk_create([DepartmentManager(**row) for row in snapshot["managers"]])
        except IntegrityError as error:
            raise CommandError("组织快照未导入，数据库约束校验失败。") from error

        self.stdout.write(
            f"已导入组织版本 {source_revision}，{len(departments)} 个部门、{len(employees)} 人、"
            f"{len(snapshot['memberships'])} 条部门成员关系、{len(snapshot['managers'])} 条主管关系。"
        )
