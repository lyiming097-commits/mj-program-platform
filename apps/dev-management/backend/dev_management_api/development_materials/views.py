from rest_framework.response import Response
from rest_framework.views import APIView

from ..shared.authentication import PlatformAuthentication
from .services import create_folder, delete_folder, list_materials, update_folder


class PrivateMaterialsAPIView(APIView):
    authentication_classes = [PlatformAuthentication]

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = "private, no-store"
        return response


class DevelopmentMaterialsView(PrivateMaterialsAPIView):
    def get(self, request):
        return Response(list_materials(request, request.query_params))


class MaterialUploadRecordsView(PrivateMaterialsAPIView):
    def get(self, request):
        from ..attachments.upload_records import visible_records, record_payload
        from ..shared.pagination import DomainPagination
        rows = visible_records(request, request.query_params)
        paginator = DomainPagination()
        page = paginator.paginate_queryset(rows, request, view=self)
        return paginator.get_paginated_response([record_payload(row) for row in page])


class MaterialCollectionsView(PrivateMaterialsAPIView):
    def get(self, request):
        from .collections import list_collections
        return Response(list_collections(request, request.query_params))

    def post(self, request):
        from .collections import create_collection
        return Response(create_collection(request, request.data), status=201)


class MaterialCollectionView(PrivateMaterialsAPIView):
    def patch(self, request, pk):
        from .collections import rename_collection
        return Response(rename_collection(request, pk, request.data))

    def delete(self, request, pk):
        from .collections import delete_collection
        return Response(delete_collection(request, pk, request.data))


class DevelopmentMaterialFolderCreateView(PrivateMaterialsAPIView):
    def post(self, request):
        return Response(create_folder(request, request.data), status=201)


class DevelopmentMaterialFolderView(PrivateMaterialsAPIView):
    def patch(self, request, pk):
        return Response(update_folder(request, pk, request.data))

    def delete(self, request, pk):
        return Response(delete_folder(request, pk, request.data))


class FileManagerAPIView(PrivateMaterialsAPIView):
    def handle_exception(self, exc):
        from .file_manager import NameConflict
        if isinstance(exc, NameConflict):
            return Response({'ok': False, 'error': exc.message, 'code': exc.code, 'conflicts': exc.conflicts}, status=409)
        return super().handle_exception(exc)


class MaterialEntriesView(FileManagerAPIView):
    def get(self, request):
        from .file_manager import read_entries
        return Response(read_entries(request, request.query_params))


class MaterialBatchView(FileManagerAPIView):
    def post(self, request):
        from .file_manager import batch
        return Response(batch(request, request.data))


class MaterialDirectoriesView(FileManagerAPIView):
    def post(self, request):
        from .file_manager import ensure_directories
        return Response(ensure_directories(request, request.data))


class MaterialFilesView(FileManagerAPIView):
    def initialize_request(self, request, *args, **kwargs):
        from ..attachments.rate_limit import install_attachment_upload_handler
        if request.method == 'POST':
            install_attachment_upload_handler(request)
        return super().initialize_request(request, *args, **kwargs)

    def post(self, request):
        from .file_manager import upload_file
        return Response(upload_file(request, request.data), status=201)


class MaterialFileView(FileManagerAPIView):
    def patch(self, request, pk):
        from .file_manager import rename_file
        return Response(rename_file(request, pk, request.data))


class MaterialFileDownloadView(FileManagerAPIView):
    def get(self, request, pk):
        from .file_manager import download_file
        return download_file(request, pk)


class MaterialDownloadView(FileManagerAPIView):
    def get(self, request):
        import json
        from ..shared.exceptions import DomainError
        from .file_manager import download_archive
        data = request.query_params.dict()
        try:
            data['items'] = json.loads(data.get('items', '[]'))
        except (ValueError, TypeError):
            raise DomainError('下载条目格式无效')
        return download_archive(request, data)

    def post(self, request):
        from .file_manager import download_archive
        return download_archive(request, request.data)
