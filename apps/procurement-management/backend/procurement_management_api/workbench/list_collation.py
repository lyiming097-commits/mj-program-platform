"""ICU Chinese numeric collation, matching the table's Intl.Collator contract.

ICU is a runtime dependency of this App's backend image. Collators are local to
threads; no process locale or database collation is changed.
"""
import ctypes
from ctypes.util import find_library
import re
from threading import local

from django.core.exceptions import ImproperlyConfigured

_instances = local()


class Collation:
    def __init__(self):
        path = find_library('icui18n')
        if not path:
            raise ImproperlyConfigured('采购列表中文排序需要 ICU，请安装采购后端镜像声明的 libicu 运行库。')
        library = ctypes.CDLL(path)
        version = re.search(r'\.so\.(\d+)', path)
        suffix = '_' + version[1] if version else ''
        self.open = getattr(library, 'ucol_open' + suffix)
        self.open.argtypes = [ctypes.c_char_p, ctypes.POINTER(ctypes.c_int32)]
        self.open.restype = ctypes.c_void_p
        self.close = getattr(library, 'ucol_close' + suffix)
        self.close.argtypes = [ctypes.c_void_p]
        self.close.restype = None
        self.key = getattr(library, 'ucol_getSortKey' + suffix)
        self.key.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint16), ctypes.c_int32, ctypes.POINTER(ctypes.c_uint8), ctypes.c_int32]
        self.key.restype = ctypes.c_int32
        error = ctypes.c_int32(0)
        self.handle = self.open(b'zh_CN@colNumeric=yes', ctypes.byref(error))
        if not self.handle or error.value > 0:
            raise ImproperlyConfigured('无法初始化采购列表中文排序。')

    def sort_key(self, value):
        encoded = str(value).encode('utf-16-le', errors='replace')
        length = len(encoded) // 2
        source = (ctypes.c_uint16 * max(1, length)).from_buffer_copy(encoded or b'\0\0')
        buffer = (ctypes.c_uint8 * max(64, len(encoded) * 4 + 32))()
        size = self.key(self.handle, source, length, buffer, len(buffer))
        if size > len(buffer):
            buffer = (ctypes.c_uint8 * size)()
            self.key(self.handle, source, length, buffer, size)
        return bytes(buffer[:size])

    def __del__(self):
        if getattr(self, 'handle', None):
            self.close(self.handle)


def natural_key(value):
    if not hasattr(_instances, 'collator'):
        _instances.collator = Collation()
    return _instances.collator.sort_key(value)
