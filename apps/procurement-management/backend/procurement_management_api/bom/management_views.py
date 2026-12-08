import csv
import math
from urllib.parse import quote

from django.http import HttpResponse
from rest_framework.response import Response
from rest_framework.views import APIView

from ..access.queries import context
from .management_queries import (
    list_products,
    parse_ledger_id,
    product_detail,
    require_bom_reader,
)


class ProductListView(APIView):
    def get(self, request):
        ctx = context(request)
        require_bom_reader(ctx)
        ledger_id = parse_ledger_id(request.query_params.get("ledgerId"))
        rows, source, summary = list_products(ctx, ledger_id, request.query_params)
        page = max(1, int(request.query_params.get("page") or 1))
        page_size = max(1, int(request.query_params.get("pageSize") or 30))
        total = int(source.payload.get("total") or len(rows))
        return Response({
            "ok": True,
            "items": rows,
            "total": total,
            "totalPages": max(1, math.ceil(total / page_size)),
            "page": page,
            "pageSize": page_size,
            "summary": summary,
            "source": "product-archive",
            "cacheStatus": source.cache_status,
            "stale": source.stale,
        })


class ProductDetailView(APIView):
    def get(self, request, pk):
        ctx = context(request)
        require_bom_reader(ctx)
        ledger_id = parse_ledger_id(request.query_params.get("ledgerId"))
        return Response({
            "ok": True,
            "item": product_detail(ctx, pk, ledger_id),
        })


class ProductExportView(APIView):
    def get(self, request, pk):
        ctx = context(request)
        require_bom_reader(ctx)
        ledger_id = parse_ledger_id(request.query_params.get("ledgerId"))
        detail = product_detail(ctx, pk, ledger_id)
        product = detail["product"]
        source = detail["source"]
        rows = detail["lines"]
        if not rows:
            response = HttpResponse("", content_type="text/csv; charset=utf-8")
        else:
            response = HttpResponse(content_type="text/csv; charset=utf-8")
        filename = f"BOM-{product['productCode'] or pk}-{source['revision'] or 'current'}.csv"
        response["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(filename)}"
        response.write("\ufeff")
        writer = csv.writer(response, lineterminator="\r\n")
        writer.writerow([
            "产品编码", "产品名称", "型号", "BOM修订号", "序号", "层级",
            "物料代码", "物料名称", "规格型号", "物料分类", "来源类型", "单位",
            "基本数量", "合计数量",
        ])
        for row in rows:
            writer.writerow([
                product["productCode"],
                product["productName"],
                product["model"],
                source["revision"],
                row["lineNo"],
                row["levelPath"],
                row["itemCode"],
                row["itemName"],
                row["model"],
                row["itemCategory"],
                row["sourceTypeLabel"],
                row["unit"],
                row["basicQuantity"],
                row["totalQuantity"],
            ])
        return response
