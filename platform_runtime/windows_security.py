from __future__ import annotations

import ctypes
import os
import stat
from ctypes import wintypes
from functools import lru_cache
from pathlib import Path
from typing import Any


class WindowsAclError(OSError):
    pass


SE_FILE_OBJECT = 1
OWNER_SECURITY_INFORMATION = 0x00000001
DACL_SECURITY_INFORMATION = 0x00000004
PROTECTED_DACL_SECURITY_INFORMATION = 0x80000000
SE_DACL_PRESENT = 0x0004
SE_DACL_PROTECTED = 0x1000

SET_ACCESS = 2
NO_INHERITANCE = 0
SUB_CONTAINERS_AND_OBJECTS_INHERIT = 3
TRUSTEE_IS_SID = 0
TRUSTEE_IS_USER = 1
TRUSTEE_IS_GROUP = 2
FILE_ALL_ACCESS = 0x001F01FF
FILE_READ_DATA = 0x00000001
GENERIC_READ = 0x80000000
GENERIC_ALL = 0x10000000

ACCESS_ALLOWED_ACE_TYPES = frozenset({0, 5, 9, 11})
ACCESS_ALLOWED_COMPOUND_ACE_TYPE = 4
ACE_OBJECT_TYPE_PRESENT = 0x00000001
ACE_INHERITED_OBJECT_TYPE_PRESENT = 0x00000002

SYSTEM_SID = "S-1-5-18"
ADMINISTRATORS_SID = "S-1-5-32-544"
FORBIDDEN_BROAD_SIDS = frozenset({
    "S-1-1-0",       # Everyone
    "S-1-5-11",      # Authenticated Users
    "S-1-5-32-545",  # Builtin Users
})


class TRUSTEE_W(ctypes.Structure):
    pass


TRUSTEE_W._fields_ = [
    ("pMultipleTrustee", ctypes.POINTER(TRUSTEE_W)),
    ("MultipleTrusteeOperation", ctypes.c_int),
    ("TrusteeForm", ctypes.c_int),
    ("TrusteeType", ctypes.c_int),
    ("ptstrName", wintypes.LPWSTR),
]


class EXPLICIT_ACCESS_W(ctypes.Structure):
    _fields_ = [
        ("grfAccessPermissions", wintypes.DWORD),
        ("grfAccessMode", ctypes.c_int),
        ("grfInheritance", wintypes.DWORD),
        ("Trustee", TRUSTEE_W),
    ]


class ACL_SIZE_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("AceCount", wintypes.DWORD),
        ("AclBytesInUse", wintypes.DWORD),
        ("AclBytesFree", wintypes.DWORD),
    ]


class ACE_HEADER(ctypes.Structure):
    _fields_ = [
        ("AceType", wintypes.BYTE),
        ("AceFlags", wintypes.BYTE),
        ("AceSize", wintypes.WORD),
    ]


def _require_windows() -> None:
    if os.name != "nt":
        raise WindowsAclError("Windows ACL operations are only available on Windows")


@lru_cache(maxsize=1)
def _libraries() -> tuple[Any, Any]:
    _require_windows()
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    advapi32.GetNamedSecurityInfoW.argtypes = [
        wintypes.LPCWSTR,
        ctypes.c_int,
        wintypes.DWORD,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(ctypes.c_void_p),
    ]
    advapi32.GetNamedSecurityInfoW.restype = wintypes.DWORD
    advapi32.SetNamedSecurityInfoW.argtypes = [
        wintypes.LPWSTR,
        ctypes.c_int,
        wintypes.DWORD,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
    ]
    advapi32.SetNamedSecurityInfoW.restype = wintypes.DWORD
    advapi32.ConvertSidToStringSidW.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(wintypes.LPWSTR),
    ]
    advapi32.ConvertSidToStringSidW.restype = wintypes.BOOL
    advapi32.ConvertStringSidToSidW.argtypes = [
        wintypes.LPCWSTR,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    advapi32.ConvertStringSidToSidW.restype = wintypes.BOOL
    advapi32.SetEntriesInAclW.argtypes = [
        wintypes.ULONG,
        ctypes.POINTER(EXPLICIT_ACCESS_W),
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    advapi32.SetEntriesInAclW.restype = wintypes.DWORD
    advapi32.GetSecurityDescriptorControl.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(wintypes.WORD),
        ctypes.POINTER(wintypes.DWORD),
    ]
    advapi32.GetSecurityDescriptorControl.restype = wintypes.BOOL
    advapi32.GetAclInformation.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.c_int,
    ]
    advapi32.GetAclInformation.restype = wintypes.BOOL
    advapi32.GetAce.argtypes = [
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    advapi32.GetAce.restype = wintypes.BOOL
    advapi32.IsValidSid.argtypes = [ctypes.c_void_p]
    advapi32.IsValidSid.restype = wintypes.BOOL
    advapi32.GetLengthSid.argtypes = [ctypes.c_void_p]
    advapi32.GetLengthSid.restype = wintypes.DWORD
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    return advapi32, kernel32


def _win_error(operation: str, code: int | None = None) -> WindowsAclError:
    error_code = int(code if code is not None else ctypes.get_last_error())
    return WindowsAclError(f"{operation} failed ({error_code}): {ctypes.FormatError(error_code).strip()}")


def _sid_to_string(sid: ctypes.c_void_p) -> str:
    advapi32, kernel32 = _libraries()
    if not sid or not advapi32.IsValidSid(sid):
        raise WindowsAclError("Windows ACL contains an invalid SID")
    converted = wintypes.LPWSTR()
    if not advapi32.ConvertSidToStringSidW(sid, ctypes.byref(converted)):
        raise _win_error("ConvertSidToStringSidW")
    try:
        return str(converted.value)
    finally:
        kernel32.LocalFree(ctypes.cast(converted, ctypes.c_void_p))


def _string_to_sid(value: str) -> ctypes.c_void_p:
    advapi32, _kernel32 = _libraries()
    sid = ctypes.c_void_p()
    if not advapi32.ConvertStringSidToSidW(value, ctypes.byref(sid)):
        raise _win_error("ConvertStringSidToSidW")
    return sid


def _path_stat(path: Path) -> os.stat_result:
    try:
        path_stat = os.stat(path, follow_symlinks=False)
    except OSError as exc:
        raise WindowsAclError(f"Unable to inspect Windows security path {path}: {exc}") from exc
    attributes = int(getattr(path_stat, "st_file_attributes", 0))
    reparse_flag = int(getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))
    if stat.S_ISLNK(path_stat.st_mode) or attributes & reparse_flag:
        raise WindowsAclError(f"Windows security path must not be a symbolic link or reparse point: {path}")
    if not (stat.S_ISREG(path_stat.st_mode) or stat.S_ISDIR(path_stat.st_mode)):
        raise WindowsAclError(f"Windows security path must be a regular file or directory: {path}")
    return path_stat


def _owner_sid(path: Path) -> str:
    advapi32, kernel32 = _libraries()
    owner = ctypes.c_void_p()
    descriptor = ctypes.c_void_p()
    result = advapi32.GetNamedSecurityInfoW(
        str(path),
        SE_FILE_OBJECT,
        OWNER_SECURITY_INFORMATION,
        ctypes.byref(owner),
        None,
        None,
        None,
        ctypes.byref(descriptor),
    )
    if result != 0:
        raise _win_error(f"GetNamedSecurityInfoW({path})", result)
    try:
        return _sid_to_string(owner)
    finally:
        kernel32.LocalFree(descriptor)


def _private_acl_sids(owner_sid: str) -> tuple[str, ...]:
    if owner_sid in FORBIDDEN_BROAD_SIDS:
        raise WindowsAclError(
            f"Windows Secret owner must not be a broad access group ({owner_sid})"
        )
    return tuple(dict.fromkeys((owner_sid, SYSTEM_SID, ADMINISTRATORS_SID)))


def secure_private_path(path: Path) -> None:
    path = Path(path)
    path_stat = _path_stat(path)
    owner_sid = _owner_sid(path)
    sid_values = _private_acl_sids(owner_sid)
    sid_pointers: list[ctypes.c_void_p] = []
    acl = ctypes.c_void_p()
    advapi32, kernel32 = _libraries()
    try:
        sid_pointers = [_string_to_sid(value) for value in sid_values]
        entries = (EXPLICIT_ACCESS_W * len(sid_pointers))()
        inheritance = (
            SUB_CONTAINERS_AND_OBJECTS_INHERIT
            if stat.S_ISDIR(path_stat.st_mode)
            else NO_INHERITANCE
        )
        for index, sid in enumerate(sid_pointers):
            entries[index].grfAccessPermissions = FILE_ALL_ACCESS
            entries[index].grfAccessMode = SET_ACCESS
            entries[index].grfInheritance = inheritance
            entries[index].Trustee.pMultipleTrustee = None
            entries[index].Trustee.MultipleTrusteeOperation = 0
            entries[index].Trustee.TrusteeForm = TRUSTEE_IS_SID
            entries[index].Trustee.TrusteeType = (
                TRUSTEE_IS_GROUP if sid_values[index] == ADMINISTRATORS_SID else TRUSTEE_IS_USER
            )
            entries[index].Trustee.ptstrName = ctypes.cast(sid, wintypes.LPWSTR)

        result = advapi32.SetEntriesInAclW(
            len(entries),
            entries,
            None,
            ctypes.byref(acl),
        )
        if result != 0:
            raise _win_error(f"SetEntriesInAclW({path})", result)
        result = advapi32.SetNamedSecurityInfoW(
            str(path),
            SE_FILE_OBJECT,
            DACL_SECURITY_INFORMATION | PROTECTED_DACL_SECURITY_INFORMATION,
            None,
            None,
            acl,
            None,
        )
        if result != 0:
            raise _win_error(f"SetNamedSecurityInfoW({path})", result)
    finally:
        if acl:
            kernel32.LocalFree(acl)
        for sid in sid_pointers:
            kernel32.LocalFree(sid)

    check_private_acl(path)


def _ace_sid_pointer(ace_address: int, header: ACE_HEADER) -> ctypes.c_void_p:
    sid_offset = ctypes.sizeof(ACE_HEADER) + ctypes.sizeof(wintypes.DWORD)
    if header.AceType in {5, 11}:
        object_flags = wintypes.DWORD.from_address(ace_address + sid_offset).value
        sid_offset += ctypes.sizeof(wintypes.DWORD)
        if object_flags & ACE_OBJECT_TYPE_PRESENT:
            sid_offset += 16
        if object_flags & ACE_INHERITED_OBJECT_TYPE_PRESENT:
            sid_offset += 16
    if sid_offset >= header.AceSize:
        raise WindowsAclError("Windows ACL contains a truncated access-allowed ACE")
    sid = ctypes.c_void_p(ace_address + sid_offset)
    advapi32, _kernel32 = _libraries()
    if not advapi32.IsValidSid(sid):
        raise WindowsAclError("Windows ACL contains an invalid access-allowed SID")
    sid_length = int(advapi32.GetLengthSid(sid))
    if sid_length <= 0 or sid_offset + sid_length > header.AceSize:
        raise WindowsAclError("Windows ACL contains an out-of-bounds access-allowed SID")
    return sid


def check_private_acl(path: Path) -> None:
    path = Path(path)
    _path_stat(path)
    advapi32, kernel32 = _libraries()
    owner = ctypes.c_void_p()
    dacl = ctypes.c_void_p()
    descriptor = ctypes.c_void_p()
    result = advapi32.GetNamedSecurityInfoW(
        str(path),
        SE_FILE_OBJECT,
        OWNER_SECURITY_INFORMATION | DACL_SECURITY_INFORMATION,
        ctypes.byref(owner),
        None,
        ctypes.byref(dacl),
        None,
        ctypes.byref(descriptor),
    )
    if result != 0:
        raise _win_error(f"GetNamedSecurityInfoW({path})", result)
    try:
        owner_sid = _sid_to_string(owner)
        allowed_sids = set(_private_acl_sids(owner_sid))
        control = wintypes.WORD()
        revision = wintypes.DWORD()
        if not advapi32.GetSecurityDescriptorControl(
            descriptor,
            ctypes.byref(control),
            ctypes.byref(revision),
        ):
            raise _win_error(f"GetSecurityDescriptorControl({path})")
        if not control.value & SE_DACL_PRESENT or not dacl:
            raise WindowsAclError(f"Windows Secret ACL must have a non-null DACL: {path}")
        if not control.value & SE_DACL_PROTECTED:
            raise WindowsAclError(f"Windows Secret ACL must block parent permission inheritance: {path}")

        information = ACL_SIZE_INFORMATION()
        if not advapi32.GetAclInformation(
            dacl,
            ctypes.byref(information),
            ctypes.sizeof(information),
            2,
        ):
            raise _win_error(f"GetAclInformation({path})")

        granted_masks: dict[str, int] = {}
        for index in range(information.AceCount):
            ace = ctypes.c_void_p()
            if not advapi32.GetAce(dacl, index, ctypes.byref(ace)):
                raise _win_error(f"GetAce({path}, {index})")
            header = ACE_HEADER.from_address(int(ace.value))
            if header.AceType == ACCESS_ALLOWED_COMPOUND_ACE_TYPE:
                raise WindowsAclError(f"Windows Secret ACL contains an unsupported compound allow ACE: {path}")
            if header.AceType not in ACCESS_ALLOWED_ACE_TYPES:
                continue
            mask = int(
                wintypes.DWORD.from_address(
                    int(ace.value) + ctypes.sizeof(ACE_HEADER)
                ).value
            )
            sid = _sid_to_string(_ace_sid_pointer(int(ace.value), header))
            if mask and sid not in allowed_sids:
                raise WindowsAclError(
                    f"Windows Secret ACL grants access to unauthorized SID {sid}: {path}"
                )
            granted_masks[sid] = granted_masks.get(sid, 0) | mask

        readable_mask = FILE_READ_DATA | GENERIC_READ | GENERIC_ALL
        missing = sorted(
            sid for sid in allowed_sids if not granted_masks.get(sid, 0) & readable_mask
        )
        if missing:
            raise WindowsAclError(
                f"Windows Secret ACL is missing required owner/system/administrator access "
                f"({', '.join(missing)}): {path}"
            )
    finally:
        kernel32.LocalFree(descriptor)
