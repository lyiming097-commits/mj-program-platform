"""Prepare facts shared by all nodes of one authorized execution-detail GET.

These model instances belong to this read only. Commands continue to load their
own fresh objects; nothing is cached across requests, users or ledgers.
"""
from django.db.models import prefetch_related_objects

from ..settings.models import ProcurementNodePlan
from .models import TaskArchive, TaskNodeOperation


def prepare_execution_read(task):
    prefetch_related_objects([task], "assignments", "products", "reviews")
    task._read_access_assignments = list(task.assignments.all())
    task._read_completed_archives = list(TaskArchive.objects.filter(task=task, status="completed"))
    task._read_node_plans = list(ProcurementNodePlan.objects.filter(
        object_type="procurementtask", object_id=task.pk).order_by("-created_at", "-id"))
    task._read_node_operations = list(TaskNodeOperation.objects.filter(task=task).order_by("created_at"))
