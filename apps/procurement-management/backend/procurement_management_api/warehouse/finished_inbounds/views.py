from rest_framework.views import APIView
from rest_framework.response import Response
from ...access.queries import context
from .services import read, request_dispatch, creation_options


class FinishedInboundOptionsView(APIView):
    def get(self, request, pk):
        return Response({'ok': True, 'item': creation_options(context(request), pk)})


class FinishedInboundDispatchView(APIView):
    def get(self, request, pk, registration_id):
        return Response({'ok': True, 'item': read(context(request), pk, registration_id)})

    def post(self, request, pk, registration_id):
        result = request_dispatch(context(request), pk, registration_id, request.data)
        return Response({'ok': True, 'item': result}, status=200 if result['status'] == 'succeeded' else 202)
