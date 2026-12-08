from rest_framework.decorators import action
from ..platform_api.actor import actor_from_request
from ..application.document_printing import record_document_print


class DocumentPrintActions:
    @action(detail=True, methods=['post'], url_path='record-print')
    def record_print(self, request, pk=None):
        doc = record_document_print(self.queryset.model._meta.model_name, pk,
            self.command_data(), actor=actor_from_request(request))
        return self.command_response(doc)
