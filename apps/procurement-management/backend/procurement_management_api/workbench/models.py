from django.db import models
from ..shared.models import Record


class ProgressView(Record):
    user_id = models.CharField(max_length=64)
    name = models.CharField(max_length=100)
    configuration = models.JSONField(default=dict)

    class Meta(Record.Meta):
        db_table = "progress_views"
        constraints = [
            models.UniqueConstraint(
                fields=["user_id", "name"], name="progress_view_owner_unique"
            )
        ]


class UserWorkspacePreference(Record):
    user_id = models.CharField(max_length=64)
    workspace = models.CharField(max_length=64)
    configuration = models.JSONField(default=dict)

    class Meta(Record.Meta):
        db_table = "user_workspace_preferences"
        constraints = [
            models.UniqueConstraint(
                fields=["user_id", "workspace"], name="workspace_owner_unique"
            )
        ]
