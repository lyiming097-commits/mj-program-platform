from django.urls import include, path, re_path
from .development_materials.views import MaterialUploadRecordsView
from .versions.material_definition_views import DefinitionView, DefinitionDetailView, DefinitionOrderView
from .tasks.provider import TaskProviderView


urlpatterns = [
    re_path(r"^task-provider/(?P<operation>sync|lookup|commands|operations|locate)/?$", TaskProviderView.as_view()),
    re_path(r"^material-upload-records/?$", MaterialUploadRecordsView.as_view()),
    re_path(r"^material-definitions/?$", DefinitionView.as_view()),
    re_path(r"^material-definitions/reorder/?$", DefinitionOrderView.as_view()),
    re_path(r"^material-definitions/(?P<identity>[\w-]+)/?$", DefinitionDetailView.as_view()),
    path("", include("dev_management_api.catalogs.comment_urls")),
    path("", include("dev_management_api.catalogs.custom_urls")),
    path("", include("dev_management_api.platform_api.urls")),
    path("", include("dev_management_api.access.urls")),
    re_path(r"^requirements/?", include("dev_management_api.requirements.urls")),
    re_path(r"^software-defects/?", include("dev_management_api.software_defects.urls")),
    re_path(r"^projects/?", include("dev_management_api.projects.urls")),
    re_path(r"^tasks/?", include("dev_management_api.tasks.urls")),
    re_path(r"^templates/?", include("dev_management_api.templates.urls")),
    re_path(r"^product-catalog/?", include("dev_management_api.catalogs.urls")),
    re_path(r"^versions/?", include("dev_management_api.versions.urls")),
    re_path(r"^development-materials(?:/|$)", include("dev_management_api.development_materials.urls")),
    re_path(r"^material-collections(?:/|$)", include("dev_management_api.development_materials.collection_urls")),
    re_path(r"^attachments/?", include("dev_management_api.attachments.urls")),
    re_path(r"^audit/?", include("dev_management_api.audit.urls")),
]
