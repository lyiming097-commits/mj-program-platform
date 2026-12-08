from django.urls import path
from . import views as prototypes


urlpatterns = [
    path('requirements', prototypes.requirements, name='requirements'),
    path('requirements/<int:requirement_id>', prototypes.requirement_item, name='requirement-item'),
    path('requirements/<int:requirement_id>/restore', prototypes.requirement_restore, name='requirement-restore'),
    path('requirements/<int:requirement_id>/versions', prototypes.version_create, name='version-create'),
    path('requirements/<int:requirement_id>/versions/<int:version_id>', prototypes.version_item, name='version-item'),
    path('requirements/<int:requirement_id>/versions/<int:version_id>/update', prototypes.version_update, name='version-update'),
    path('requirements/<int:requirement_id>/versions/<int:version_id>/architecture-images',
         prototypes.version_architecture_images, name='version-architecture-images'),
    path('requirements/<int:requirement_id>/versions/<int:version_id>/restore', prototypes.version_item,
         {'restoring': True}, name='version-restore'),
    path('attachments/<int:attachment_id>/download', prototypes.attachment_download, name='attachment-download'),
]
