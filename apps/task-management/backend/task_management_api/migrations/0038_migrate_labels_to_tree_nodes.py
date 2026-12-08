"""Move text containers into the same occurrence tree, without dual writes.

Legacy rows remain inactive for audit/link lookup. Task IDs and existing node
IDs are unchanged. Rollback of this data migration uses the database backup.
"""

from collections import defaultdict

from django.db import migrations


def migrate_labels(apps, schema_editor):
    db = schema_editor.connection.alias
    Category = apps.get_model("task_management_api", "TaskCategory")
    Item = apps.get_model("task_management_api", "TaskItem")
    Node = apps.get_model("task_management_api", "TaskTreeNode")
    Workspace = apps.get_model("task_management_api", "TaskWorkspace")
    categories = list(Category.objects.using(db).filter(is_active=True).order_by("id"))
    nodes = list(Node.objects.using(db).filter(is_deleted=False, task__is_deleted=False))
    by_category = {}
    old_sort = {}
    for category in categories:
        content = Item.objects.using(db).create(
            is_task=False, content=category.name, workflow_stage="",
            start_date=None, estimated_completion_date=None,
            origin_scope=category.tree_scope,
            origin_department_id=category.tree_department_id,
            origin_user_id=category.created_by or category.tree_user_id,
            created_by_user_id=category.created_by, actor_user_id=category.created_by,
        )
        Item.objects.using(db).filter(pk=content.pk).update(
            created_at=category.created_at, updated_at=category.updated_at,
        )
        node = Node.objects.using(db).create(
            task=content, display_type="label", legacy_category_id=category.pk,
            tree_scope=category.tree_scope, tree_department_id=category.tree_department_id,
            tree_user_id=category.tree_user_id, tree_view_id=category.tree_view_id,
            sort_order=category.sort_order, created_by=category.created_by,
            updated_by=category.updated_by,
        )
        Node.objects.using(db).filter(pk=node.pk).update(
            created_at=category.created_at, updated_at=category.updated_at,
        )
        by_category[category.pk] = node
        old_sort[node.pk] = (category.sort_order, 0, category.pk)
    for category in categories:
        node = by_category[category.pk]
        if category.parent_id:
            if category.parent_id not in by_category:
                raise RuntimeError("Active label has an inactive/missing parent; migration aborted")
            node.parent_node_id = by_category[category.parent_id].pk
        else:
            node.parent_node_id = category.parent_node_id
    for node in nodes:
        old_sort[node.pk] = (node.sort_order, 1, node.pk)
        if node.parent_node_id is None and node.category_id is not None:
            if node.category_id not in by_category:
                raise RuntimeError("Active node has an inactive/missing label; migration aborted")
            node.parent_node_id = by_category[node.category_id].pk
        node.category_id = None
    all_nodes = [*nodes, *by_category.values()]
    by_id = {node.pk: node for node in all_nodes}
    groups = defaultdict(list)
    for node in all_nodes:
        namespace = (node.tree_scope, node.tree_department_id, node.tree_user_id, node.tree_view_id)
        seen = {node.pk}
        current = node
        while current.parent_node_id is not None:
            parent = by_id.get(current.parent_node_id)
            if parent is None:
                raise RuntimeError("Active tree has a missing parent; migration aborted")
            if parent.pk in seen or len(seen) >= 128:
                raise RuntimeError("Tree cycle/depth violation; migration aborted")
            if namespace != (parent.tree_scope, parent.tree_department_id, parent.tree_user_id, parent.tree_view_id):
                raise RuntimeError("Cross-tree parent; migration aborted")
            seen.add(parent.pk)
            current = parent
        groups[(*namespace, node.parent_node_id)].append(node)
    for siblings in groups.values():
        for order, node in enumerate(sorted(siblings, key=lambda row: old_sort[row.pk])):
            node.sort_order = order
    if all_nodes:
        Node.objects.using(db).bulk_update(all_nodes, ["parent_node", "category", "sort_order"], batch_size=500)
    Category.objects.using(db).filter(pk__in=by_category).update(is_active=False)
    # Deprecated content placement is no longer an authority or write target.
    Item.objects.using(db).filter(tree_nodes__isnull=False).update(
        parent_id=None, category_id=None, tree_scope="company", tree_department_id=None,
        tree_user_id="", sort_order=0,
    )
    for workspace in Workspace.objects.using(db).all():
        workspace.revision += 1
        workspace.save(using=db, update_fields=["revision"])


def reverse_empty_migration(apps, schema_editor):
    # Empty test databases can rewind the schema. A populated unified tree
    # cannot be represented by the old split model without losing presentation
    # or links, so an operational rollback must restore the verified backup.
    db = schema_editor.connection.alias
    Node = apps.get_model("task_management_api", "TaskTreeNode")
    Item = apps.get_model("task_management_api", "TaskItem")
    if (Node.objects.using(db).filter(display_type="label").exists()
            or Node.objects.using(db).filter(legacy_category_id__isnull=False).exists()
            or Item.objects.using(db).filter(is_task=False).exists()):
        raise RuntimeError("Unified labels exist; restore the pre-migration backup instead of dropping their data")


class Migration(migrations.Migration):
    dependencies = [("task_management_api", "0037_unified_node_content")]
    operations = [migrations.RunPython(migrate_labels, reverse_empty_migration)]
