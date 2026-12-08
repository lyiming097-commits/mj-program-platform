"""Render visible OFD pages locally; invoice XML is never an OCR data source."""
from contextlib import contextmanager
from io import BytesIO
import os
from pathlib import Path, PurePosixPath
import stat
import subprocess
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile


MAX_ENTRIES = 1000
MAX_UNCOMPRESSED_BYTES = 80 * 1024 * 1024
MAX_XML_BYTES = 12 * 1024 * 1024
RENDER_TIMEOUT = 35
RENDERER_JAR = Path(__file__).resolve().parent.parent / "ofd-renderer.jar"


class OfdRenderError(ValueError):
    pass


def _extract(data: bytes, target: Path):
    with ZipFile(BytesIO(data)) as archive:
        entries = archive.infolist()
        if len(entries) > MAX_ENTRIES or sum(e.file_size for e in entries) > MAX_UNCOMPRESSED_BYTES:
            raise OfdRenderError("OFD 文件内容过大")
        if any(e.flag_bits & 1 for e in entries):
            raise OfdRenderError("OFD 文件已加密，无法识别")
        xml_bytes = 0
        seen = set()
        for entry in entries:
            path = PurePosixPath(entry.filename)
            if (path.is_absolute() or ".." in path.parts or "\\" in entry.filename
                    or ":" in entry.filename or stat.S_ISLNK(entry.external_attr >> 16)
                    or path in seen):
                raise OfdRenderError("OFD 文件路径无效")
            seen.add(path)
            destination = target.joinpath(*path.parts)
            if entry.is_dir():
                destination.mkdir(parents=True, exist_ok=True)
                continue
            content = archive.read(entry)
            if path.suffix.lower() == ".xml":
                xml_bytes += len(content)
                if xml_bytes > MAX_XML_BYTES:
                    raise OfdRenderError("OFD 文本内容过大")
                # Strip NUL for UTF-16/32 declarations as well as UTF-8.
                declarations = content.replace(b"\x00", b"").upper()
                if b"<!DOCTYPE" in declarations or b"<!ENTITY" in declarations:
                    raise OfdRenderError("OFD 发票 XML 不支持实体声明")
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(content)
        if not (target / "OFD.xml").is_file():
            raise OfdRenderError("OFD 文件缺少有效页面结构")


@contextmanager
def render_ofd_pages(data: bytes, *, max_pages: int, max_dimension: int):
    with TemporaryDirectory(prefix="expense-ofd-") as temporary:
        try:
            root = Path(temporary)
            source, output = root / "source", root / "pages"
            source.mkdir()
            output.mkdir()
            _extract(data, source)
            if not RENDERER_JAR.is_file():
                raise OfdRenderError("OFD 转图组件未安装，请联系管理员更新识别后端")
            result = subprocess.run(
                ["java", "-Xmx384m", "-XX:ActiveProcessorCount=2", "-Djava.awt.headless=true",
                 f"-Djava.io.tmpdir={root}", "-jar", str(RENDERER_JAR),
                 str(source), str(output), str(max_pages), str(max_dimension)],
                cwd=root, timeout=RENDER_TIMEOUT, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                env={"PATH": os.defpath, "LANG": "C.UTF-8"},
            )
            if result.returncode == 3:
                raise OfdRenderError(f"OFD 票据最多支持 {max_pages} 页，请拆分后重试")
            pages = sorted(output.glob("page-*.png"))
            if result.returncode or not pages or len(pages) > max_pages:
                raise OfdRenderError("OFD 页面转图失败，请检查原始票据")
        except OfdRenderError:
            raise
        except subprocess.TimeoutExpired as exc:
            raise OfdRenderError("OFD 页面转图超时，请拆分或压缩后重试") from exc
        except (BadZipFile, OSError, RuntimeError, ValueError) as exc:
            raise OfdRenderError("无法读取 OFD 票据") from exc
        yield pages


def render_ofd_print_pdf(data: bytes) -> BytesIO:
    import pymupdf

    output = BytesIO()
    with render_ofd_pages(data, max_pages=50, max_dimension=1800) as images:
        with pymupdf.open() as document:
            for image in images:
                with pymupdf.open(image) as source:
                    with pymupdf.open("pdf", source.convert_to_pdf()) as page:
                        document.insert_pdf(page)
            document.save(output, deflate=True)
    output.seek(0)
    return output
