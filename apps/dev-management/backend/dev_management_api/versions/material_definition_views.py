from rest_framework.response import Response
from .main_permissions import PrivateAPIView
from ..shared.authentication import PlatformAuthentication
from . import material_definitions as service


class DefinitionView(PrivateAPIView):
    authentication_classes = [PlatformAuthentication]

    def get(self, request):
        return Response(service.list_definitions(request))

    def post(self, request):
        return Response(service.create_definition(request, request.data), status=201)


class DefinitionDetailView(DefinitionView):
    http_method_names = ["patch", "delete", "options"]

    def patch(self, request, identity):
        return Response(service.update_definition(request, identity, request.data))

    def delete(self, request, identity):
        return Response(service.delete_definition(request, identity, request.data))


class DefinitionOrderView(DefinitionView):
    http_method_names = ["post", "options"]

    def post(self, request):
        return Response(service.reorder(request, request.data))
