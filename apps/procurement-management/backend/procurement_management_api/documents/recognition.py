"""Local document decoding and OCR shared by purchase and sales documents."""
from functools import lru_cache
from io import BytesIO
from pathlib import Path

import cv2
import numpy as np
import pymupdf
from PIL import Image
from django.conf import settings
from rapidocr import RapidOCR
from ..shared.errors import DomainError, require

ALLOWED_TYPES = {
    ".pdf": ("application/pdf", b"%PDF-"),
    ".jpg": ("image/jpeg", b"\xff\xd8\xff"),
    ".jpeg": ("image/jpeg", b"\xff\xd8\xff"),
    ".png": ("image/png", b"\x89PNG\r\n\x1a\n"),
}
MAX_PDF_PAGES = 40
MAX_IMAGE_PIXELS = 40_000_000

@lru_cache(maxsize=1)
def _ocr_engine():
    # Keep local inference bounded when several upload workers run together.
    return RapidOCR(params={
        "EngineConfig.onnxruntime.intra_op_num_threads": 2,
        "EngineConfig.onnxruntime.inter_op_num_threads": 1,
    })


def validated_document(file):
    extension = Path(file.name or "").suffix.lower()
    require(extension in ALLOWED_TYPES, "仅支持 PDF、JPG、JPEG 或 PNG 文件")
    require(0 < file.size <= settings.PROCUREMENT_ATTACHMENT_MAX_BYTES, "文件为空或超过 50 MB")
    content = file.read()
    file.seek(0)
    require(0 < len(content) <= settings.PROCUREMENT_ATTACHMENT_MAX_BYTES, "文件为空或超过 50 MB")
    content_type, signature = ALLOWED_TYPES[extension]
    valid_signature = (
        signature in content[:1024]
        if extension == ".pdf"
        else content.startswith(signature)
    )
    require(valid_signature, "文件内容与扩展名不匹配或文件已损坏")
    if extension == ".pdf":
        try:
            document = pymupdf.open(stream=content, filetype="pdf")
        except Exception as exc:
            raise DomainError("PDF 文件无法读取") from exc
        encrypted = document.is_encrypted
        pages = document.page_count
        document.close()
        require(not encrypted, "不支持加密 PDF，请先解除密码保护")
        require(0 < pages <= MAX_PDF_PAGES, f"PDF 页数须在 1 至 {MAX_PDF_PAGES} 页之间")
    else:
        try:
            with Image.open(BytesIO(content)) as image:
                require(image.format in {"JPEG", "PNG"}, "图片格式不受支持")
                width, height = image.size
                require(width * height <= MAX_IMAGE_PIXELS, "图片分辨率过高，请压缩后重新上传")
                image.verify()
        except (OSError, Image.DecompressionBombError):
            require(False, "图片文件无法读取")
    return content, content_type


def _image_tokens(image, page_no):
    result = _ocr_engine()(image)
    boxes = getattr(result, "boxes", None)
    texts = getattr(result, "txts", None)
    scores = getattr(result, "scores", None)
    if boxes is None or texts is None:
        return []
    scores = scores if scores is not None else []
    tokens = []
    for index, (box, text) in enumerate(zip(boxes, texts)):
        if not text or (index < len(scores) and scores[index] < 0.2):
            continue
        points = np.asarray(box, dtype=float).reshape(-1, 2)
        tokens.append(
            {
                "text": str(text).strip(),
                "x": float(points[:, 0].mean()),
                "y": float(points[:, 1].mean()),
                "left": float(points[:, 0].min()),
                "right": float(points[:, 0].max()),
                "height": float(points[:, 1].max() - points[:, 1].min()),
                "page": page_no,
            }
        )
    return tokens


def _document_pages(content, content_type):
    if content_type == "application/pdf":
        document = pymupdf.open(stream=content, filetype="pdf")
        try:
            for page_no, page in enumerate(document):
                scale = min(2.0, 2600 / max(page.rect.width, page.rect.height))
                pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
                rgb = np.frombuffer(pixmap.samples, dtype=np.uint8).reshape(
                    pixmap.height, pixmap.width, pixmap.n
                )
                image = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
                yield page_no, image
        finally:
            document.close()
        return

    image = cv2.imdecode(np.frombuffer(content, dtype=np.uint8), cv2.IMREAD_COLOR)
    require(image is not None, "图片文件无法读取")
    yield 0, image


def _ocr_images(content, content_type):
    for page_no, image in _document_pages(content, content_type):
        yield from _image_tokens(image, page_no)
