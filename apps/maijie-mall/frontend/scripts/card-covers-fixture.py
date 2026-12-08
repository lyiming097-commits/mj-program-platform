"""Isolated browser fixture: real mall views/ORM, synthetic archive and identity.

Run only in a disposable test process/database; never used by the application.
"""
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "mj_backend.settings")
os.environ["DB_ENGINE"] = "sqlite"
os.environ["SQLITE_NAME"] = ":memory:"
os.environ.pop("REDIS_URL", None)
sys.path.insert(0, os.getcwd())
import django
django.setup()
from django.core.management import call_command
from django.test import RequestFactory
from maijie_mall_api.models import AuditLog, Category, Product, ProductMedia
from maijie_mall_api.serializers import commodity_card_out, product_out
from maijie_mall_api.views_card_covers import product_card_cover

call_command("migrate", interactive=False, verbosity=0)
call_command("flush", interactive=False, verbosity=0)
domain = Category.objects.create(id=1, name="自制设备")
series = Category.objects.create(id=2, name="教室板书系列产品", parent=domain)
category = Category.objects.create(id=3, name="单板形式板书产品", parent=series)
other_category = Category.objects.create(id=4, name="讲台系列产品", parent=domain)
galleries = {
    101: ["cover", "detail-1", "other-1"], 102: ["detail-1"],
    103: ["cover", "detail-1"], 104: ["cover", "detail-1"],
    105: ["cover", "detail-1"], 106: ["cover"],
    107: ["detail-1", "other-1"], 108: [], 109: ["other-1"],
    201: ["detail-1"], 202: [], 301: ["cover", "detail-1", "other-1", "other-2", "other-3"],
}


def image_url(product_id, slot):
    return f"/api/maijie-mall/product-archive-products/{product_id}/image?slot={slot}"


for product_id, slots in galleries.items():
    group = 10 if product_id < 200 else product_id
    name = f"壁挂式书写板 款式{product_id - 100:02d}" if group == 10 else {
        201: "单图书写板", 202: "无图书写板", 301: "讲台图片规则回归",
    }[product_id]
    p = Product.objects.create(
        id=product_id, product_archive_id=product_id,
        category=other_category if product_id == 301 else category,
        name=name, full_name=name, model=f"MJ-{product_id}", status="active", guide_price=100,
        commodity_info={"id": group, "name": "壁挂式书写板" if group == 10 else name,
                        "isRepresentative": product_id == 103 or group != 10,
                        "bindingSortOrder": product_id},
    )
    ProductMedia.objects.bulk_create([
        ProductMedia(product=p, type="image", url=image_url(product_id, slot), sort_order=index)
        for index, slot in enumerate(slots)
    ])


def archive_detail(product_id, **_kwargs):
    slots = galleries[product_id]
    product = Product.objects.get(pk=product_id)
    return {
        "id": product_id, "name": product.name, "shortName": product.name,
        "model": product.model, "commodity": product.commodity_info,
        "imageThumb": image_url(product_id, "cover") if "cover" in slots else "",
        "detailImageThumbs": [image_url(product_id, slot) for slot in slots if slot.startswith("detail-")],
        "otherImageThumbs": [image_url(product_id, slot) for slot in slots if slot.startswith("other-")],
        "parameterRows": [], "optionalGroups": [], "commodityFields": [], "priceInfo": {},
    }


patch("maijie_mall_api.views_card_covers.request_product_detail", side_effect=archive_detail).start()
factory = RequestFactory()


def products():
    return Product.objects.select_related("category", "category__parent", "category__parent__parent").prefetch_related("media").order_by("id")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def send(self, data, status=200, content_type="application/json"):
        content = data.encode() if isinstance(data, str) else json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def do_PUT(self):
        product_id = int(urlsplit(self.path).path.split("/")[-2])
        payload = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        request = factory.put(self.path, payload, content_type="application/json")
        request.auth_user_id = "cover-reader" if self.headers.get("X-Test-Reader") else "cover-admin"
        request.auth_can_use_system_admin = not bool(self.headers.get("X-Test-Reader"))
        response = product_card_cover(request, product_id)
        self.send(response.content.decode(), response.status_code)

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length", "0")))
        if self.path == "/__reset":
            Product.objects.update(card_cover_slot=None)
            AuditLog.objects.all().delete()
        self.send({"success": True, "data": {"items": [], "total": 0}})

    def do_GET(self):
        parsed = urlsplit(self.path)
        path = parsed.path.removeprefix("/api/maijie-mall")
        parts = path.strip("/").split("/")
        data = {"items": [], "total": 0}
        if parsed.path == "/__state":
            return self.send({"covers": dict(Product.objects.values_list("id", "card_cover_slot")), "audits": AuditLog.objects.count()})
        if path.startswith("/product-archive-products/"):
            product_id = int(parts[1])
            if parts[-1] == "image":
                slot = parse_qs(parsed.query).get("slot", ["cover"])[0]
                color = ["#20594d", "#244c65", "#644c34"][0 if slot == "cover" else 1 if slot.startswith("detail") else 2]
                return self.send(f'<svg xmlns="http://www.w3.org/2000/svg" width="800" height="600"><rect width="800" height="600" fill="#f1f5f9"/><rect x="65" y="130" width="670" height="340" rx="8" fill="{color}"/><rect x="75" y="140" width="650" height="320" fill="none" stroke="#94a3b8" stroke-width="8"/><text x="400" y="310" text-anchor="middle" font-size="30" fill="white">MJ-{product_id} · {slot}</text></svg>', content_type="image/svg+xml")
            data = archive_detail(product_id)
        elif path == "/products":
            rows = list(products())
            items = [commodity_card_out([p for p in rows if p.id < 200])]
            items.extend(commodity_card_out([p]) for p in rows if p.id >= 200)
            for item in items:
                item["lifecycle"] = "在售"
            data = {"items": items, "total": len(items)}
        elif path.startswith("/products/"):
            data = product_out(products().get(pk=int(parts[1])), detail=True)
        elif path == "/categories":
            data = [{"id": 1, "name": "自制设备", "product_count": 4, "children": [
                {"id": 2, "name": "教室板书系列产品", "product_count": 3, "children": [
                    {"id": 3, "name": "单板形式板书产品", "product_count": 3, "children": []}]},
                {"id": 4, "name": "讲台系列产品", "product_count": 1, "children": []}]}]
        elif path == "/mall-price-preference":
            data = {"price_type": "market_reference", "price_label": "媒体价格", "configured": True}
        elif path == "/auth/me":
            data = {"user_id": "cover-admin", "name": "隔离验收", "permissions": ["*"], "roles": ["admin"]}
        self.send({"success": True, "data": data, "message": ""})


server = HTTPServer(("0.0.0.0", int(os.environ.get("COVER_FIXTURE_PORT", "8000"))), Handler)
print("CARD_COVER_FIXTURE_READY", flush=True)
server.serve_forever()
