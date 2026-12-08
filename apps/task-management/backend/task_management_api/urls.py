from django.urls import path
from . import external_task_views
from . import task_document_views
from .text_mindmaps import documents as text_documents, document_item as text_document_item
from .tree_operations import tree_operation
from .task_pool import task_pool
from .department_work import department_work
from .custom_departments import settings_view as custom_department_settings
from .department_usage import department_usage_settings, department_usage_preview
from .task_reminders import task_reminders
from .task_dashboard import task_dashboard
from .personal_archive import personal_archive, archive_record, archive_attachment
from .task_relations import task_relations, task_relation_candidates
from .view_deletion import view_deletion_preview
from .task_people import task_follow
from .task_process_reads import mark_process_read
from .todo_node_actions import todo_node_actions
from .node_selection_delete import delete_selection as delete_node_selection
from .node_removal_guard import removal_preview
from .node_selection_actions import update_selected_tasks, group_selected_nodes, convert_selected_nodes

from .views import (
    employee_directory,
    health,
    health_live,
    health_ready,
    permission_directory,
    permissions_collection,
    session,
)
from .task_views import (
    categories_collection,
    category_convert_to_task,
    category_copy,
    category_item,
    retired_category_endpoint,
    department_directory,
    department_item,
    departments_collection,
    history,
    tag_item,
    tag_permissions,
    tags_collection,
    task_attachment_content,
    task_attachment_item,
    task_attachments,
    task_item,
    task_move,
    task_node_item,
    task_node_move,
    task_node_presentation,
    task_nodes_collection,
    tree_nodes_batch_transfer,
    task_nodes_batch_remove,
    task_process_records,
    task_todo_category,
    tasks_collection,
    todo_categories_collection,
    todo_category_item,
    todo_timeline_nodes_move,
    undo_last_operation,
    workspace,
    user_views,
    user_view_item,
    department_tree_permissions,
    company_tree_permissions,
    department_tree_preferences,
    department_tree_layout,
)


urlpatterns = [
    path("task-maps/operations", task_document_views.operations, name="task-map-operations"),
    path("task-maps/<uuid:document_id>", task_document_views.document_item, name="task-map-document"),
    path("tasks/summaries", task_document_views.summaries, name="task-summaries"),
    path("text-mindmaps", text_documents, name="text-mindmaps"),
    path("text-mindmaps/<uuid:document_id>", text_document_item, name="text-mindmap-item"),
    path("tree-operations", tree_operation, name="task-tree-operation"),
    path("task-pool", task_pool, name="task-pool"),
    path("department-work", department_work, name="department-work"),
    path("task-reminders", task_reminders, name="task-reminders"),
    path("dashboard", task_dashboard, name="task-dashboard"),
    path("personal-archive", personal_archive, name="personal-archive"),
    path("personal-archive/", personal_archive, name="personal-archive-slash"),
    path("personal-archive/records/<uuid:record_id>", archive_record, name="personal-archive-record"),
    path("personal-archive/records/<uuid:record_id>/attachments/<uuid:asset_id>", archive_attachment, name="personal-archive-attachment"),
    path("health/", health, name="app-health"),
    path("health/live", health_live, name="app-health-live"),
    path("health/ready", health_ready, name="app-health-ready"),
    path("session/", session, name="session"),
    path("directory/employees", employee_directory, name="employee-directory"),
    path("permissions/directory", permission_directory, name="permission-directory"),
    path("permissions", permissions_collection, name="permissions"),
    path("workspace", workspace, name="task-workspace"),
    path("external-task-sources", external_task_views.sources, name="external-task-sources"),
    path("external-task-sources/<slug:app_id>/sync", external_task_views.sync, name="external-task-sync"),
    path("external-task-sources/<slug:app_id>/lookup", external_task_views.lookup, name="external-task-lookup"),
    path("external-task-sources/<slug:app_id>/renew", external_task_views.renew, name="external-task-renew"),
    path("external-task-sources/<slug:app_id>/tasks", external_task_views.cached_tasks, name="external-task-cached"),
    path("external-tasks/<int:task_id>/commands", external_task_views.command, name="external-task-command"),
    path("external-tasks/<int:task_id>/operations", external_task_views.pending_operations, name="external-task-pending-operations"),
    path("external-tasks/<int:task_id>/locate", external_task_views.locate, name="external-task-locate"),
    path("external-task-operations/<uuid:operation_id>/refresh", external_task_views.operation, name="external-task-operation"),
    path("workspace/", workspace, name="task-workspace-slash"),
    path("views", user_views, name="task-user-views"),
    path("views/<int:view_id>", user_view_item, name="task-user-view-item"),
    path("views/<int:view_id>/deletion-preview", view_deletion_preview, name="task-view-deletion-preview"),
    path("department-trees/preferences", department_tree_preferences, name="department-tree-preferences"),
    path("company-tree/permissions", company_tree_permissions, name="company-tree-permissions"),
    path("department-trees/<int:department_id>/layout", department_tree_layout, name="department-tree-layout"),
    path("department-trees/<int:department_id>/permissions", department_tree_permissions, name="department-tree-permissions"),
    path("undo", undo_last_operation, name="task-undo"),
    path("history/<str:target_type>/<str:target_id>", history, name="task-history"),
    path("tasks", tasks_collection, name="tasks"),
    path("tasks/batch-update", update_selected_tasks, name="task-batch-update"),
    path("tree-nodes/group", group_selected_nodes, name="task-tree-nodes-group"),
    path("tree-nodes/batch-presentation", convert_selected_nodes, name="task-tree-nodes-batch-presentation"),
    path("tasks/<int:task_id>", task_item, name="task-item"),
    path("tasks/<int:task_id>/relations", task_relations, name="task-relations"),
    path("tasks/<int:task_id>/relation-candidates", task_relation_candidates, name="task-relation-candidates"),
    path("tasks/<int:task_id>/follow", task_follow, name="task-follow"),
    path("tasks/<int:task_id>/process-read", mark_process_read, name="task-process-read"),
    path(
        "tasks/<int:task_id>/todo-category",
        task_todo_category,
        name="task-todo-category",
    ),
    path(
        "tasks/<int:task_id>/process-records",
        task_process_records,
        name="task-process-records",
    ),
    path("tasks/<int:task_id>/attachments", task_attachments, name="task-attachments"),
    path(
        "attachments/<int:attachment_id>/content",
        task_attachment_content,
        name="task-attachment-content",
    ),
    path(
        "attachments/<int:attachment_id>",
        task_attachment_item,
        name="task-attachment-item",
    ),
    path("tasks/<int:task_id>/move", task_move, name="task-move"),
    path("task-nodes", task_nodes_collection, name="task-nodes"),
    path(
        "tree-nodes/batch-transfer",
        tree_nodes_batch_transfer,
        name="task-tree-nodes-batch-transfer",
    ),
    path("task-nodes/<int:node_id>/move", task_node_move, name="task-node-move"),
    path("task-nodes/batch-remove", task_nodes_batch_remove, name="task-nodes-batch-remove"),
    path("task-nodes/removal-preview", removal_preview, name="task-nodes-removal-preview"),
    path("tree-nodes/batch-delete", delete_node_selection, name="task-tree-nodes-batch-delete"),
    path("task-nodes/<int:node_id>/presentation", task_node_presentation, name="task-node-presentation"),
    path("task-nodes/<int:node_id>", task_node_item, name="task-node-item"),
    path("categories", retired_category_endpoint, name="task-categories"),
    path(
        "categories/<int:category_id>/copy",
        retired_category_endpoint,
        name="task-category-copy",
    ),
    path(
        "categories/<int:category_id>/convert-to-task",
        retired_category_endpoint,
        name="task-category-convert-to-task",
    ),
    path("categories/<int:category_id>", retired_category_endpoint, name="task-category-item"),
    path(
        "todo-timeline/categories",
        todo_categories_collection,
        name="task-todo-categories",
    ),
    path("todo-timeline/nodes/move", todo_timeline_nodes_move, name="task-todo-nodes-move"),
    path("todo-timeline/nodes/actions", todo_node_actions, name="task-todo-node-actions"),
    path(
        "todo-timeline/categories/<int:category_id>",
        todo_category_item,
        name="task-todo-category-item",
    ),
    path("settings/departments", departments_collection, name="task-departments"),
    path("settings/custom-departments", custom_department_settings, name="task-custom-departments"),
    path("settings/department-scope", department_usage_settings, name="task-department-scope"),
    path("settings/department-scope/preview", department_usage_preview, name="task-department-scope-preview"),
    path("settings/departments/directory", department_directory, name="task-department-directory"),
    path("settings/departments/<int:department_id>", department_item, name="task-department-item"),
    path("settings/tags", tags_collection, name="task-tags"),
    path("settings/tags/<int:tag_id>", tag_item, name="task-tag-item"),
    path("settings/tags/<int:tag_id>/permissions", tag_permissions, name="task-tag-permissions"),
    path("settings/categories", retired_category_endpoint, name="task-settings-categories"),
    path(
        "settings/categories/<int:category_id>/copy",
        retired_category_endpoint,
        name="task-settings-category-copy",
    ),
    path(
        "settings/categories/<int:category_id>",
        retired_category_endpoint,
        name="task-settings-category-item",
    ),
]
