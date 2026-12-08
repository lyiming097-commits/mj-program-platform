"""Single Django App model discovery; business modules import their own models."""
from .access.models import AppPermissionRule, AppConfigurationRevision
from .prototypes.models import PrototypeRequirement, PrototypeVersion, PrototypeAttachment, PrototypeActivity
from .audit.models import AuditLog

