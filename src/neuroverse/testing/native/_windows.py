"""Windows-native process isolation using stdlib ``ctypes`` (Job Objects + AppContainer).

No Docker, WSL, Hyper-V, third-party packages, or administrator privileges required.
Only imported lazily on ``sys.platform == "win32"`` when explicitly requested.

Architecture:
1. Creates a zero-capability AppContainer profile (no ``internetClient``, no
   ``privateNetworkClientServer``, no ``removableStorage``, no host user-profile grants).
2. Grants minimal explicit DACLs (``ALL APPLICATION PACKAGES`` NOT used; only the
   specific ephemeral AppContainer SID):
   - ``FILE_GENERIC_READ | FILE_GENERIC_EXECUTE`` on Python runtime/stdlib and staged snapshot.
   - ``FILE_GENERIC_READ | FILE_GENERIC_WRITE | FILE_EXECUTE | DELETE`` on bounded output dir.
3. Spawns the child process **suspended** (``CREATE_SUSPENDED``) with:
   - ``PROC_THREAD_ATTRIBUTE_SECURITY_CAPABILITIES`` (zero capabilities).
   - Minimal sanitized ``lpEnvironment`` (no host credentials/tokens/secrets).
4. Assigns the suspended process to a Win32 Job Object enforcing:
   - ``JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE``
   - ``JOB_OBJECT_LIMIT_ACTIVE_PROCESS`` (bounded child count)
   - ``JOB_OBJECT_LIMIT_PROCESS_MEMORY`` (bounded RAM)
   - ``JOB_OBJECT_LIMIT_JOB_TIME`` / explicit timeout termination
5. Resumes the process only after Job assignment succeeds. On any failure, terminates
   the suspended process immediately and deletes the ephemeral AppContainer profile.
"""

from __future__ import annotations

import ctypes
import os
import sys
import uuid
from contextlib import suppress
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path

if sys.platform != "win32":
    raise ImportError("Windows native isolation module is only available on Windows.")

# --- Win32 constants ---
CREATE_SUSPENDED = 0x00000004
CREATE_UNICODE_ENVIRONMENT = 0x00000400
CREATE_NO_WINDOW = 0x08000000
EXTENDED_STARTUPINFO_PRESENT = 0x00080000

PROC_THREAD_ATTRIBUTE_SECURITY_CAPABILITIES = 0x00020009

JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS = 9
JOB_OBJECT_LIMIT_ACTIVE_PROCESS = 0x00000008
JOB_OBJECT_LIMIT_PROCESS_MEMORY = 0x00000100
JOB_OBJECT_LIMIT_JOB_MEMORY = 0x00000200
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000

WAIT_OBJECT_0 = 0x00000000
WAIT_TIMEOUT = 0x00000102
INFINITE = 0xFFFFFFFF

SE_FILE_OBJECT = 1
DACL_SECURITY_INFORMATION = 0x00000004

GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
GENERIC_EXECUTE = 0x20000000
DELETE = 0x00010000
FILE_ALL_ACCESS = 0x001F01FF
FILE_GENERIC_READ = 0x00120089
FILE_GENERIC_EXECUTE = 0x001200A0
FILE_GENERIC_WRITE = 0x00120116

GRANT_ACCESS = 1
REVOKE_ACCESS = 4
SUB_CONTAINERS_AND_OBJECTS_INHERIT = 0x3
TRUSTEE_IS_SID = 0
TRUSTEE_IS_UNKNOWN = 0

S_OK = 0
ERROR_ALREADY_EXISTS = 183
HRESULT_ALREADY_EXISTS = -2147024713  # 0x800700B7 signed 32-bit

STARTF_USESTDHANDLES = 0x00000100


# --- Win32 structs ---
class _SECURITY_CAPABILITIES(ctypes.Structure):
    _fields_ = [
        ("AppContainerSid", ctypes.c_void_p),
        ("Capabilities", ctypes.c_void_p),
        ("CapabilityCount", wintypes.DWORD),
        ("Reserved", wintypes.DWORD),
    ]


class _STARTUPINFOW(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("lpReserved", wintypes.LPWSTR),
        ("lpDesktop", wintypes.LPWSTR),
        ("lpTitle", wintypes.LPWSTR),
        ("dwX", wintypes.DWORD),
        ("dwY", wintypes.DWORD),
        ("dwXSize", wintypes.DWORD),
        ("dwYSize", wintypes.DWORD),
        ("dwXCountChars", wintypes.DWORD),
        ("dwYCountChars", wintypes.DWORD),
        ("dwFillAttribute", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("wShowWindow", wintypes.WORD),
        ("cbReserved2", wintypes.WORD),
        ("lpReserved2", ctypes.POINTER(wintypes.BYTE)),
        ("hStdInput", wintypes.HANDLE),
        ("hStdOutput", wintypes.HANDLE),
        ("hStdError", wintypes.HANDLE),
    ]


class _STARTUPINFOEXW(ctypes.Structure):
    _fields_ = [
        ("StartupInfo", _STARTUPINFOW),
        ("lpAttributeList", ctypes.c_void_p),
    ]


class _PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("hProcess", wintypes.HANDLE),
        ("hThread", wintypes.HANDLE),
        ("dwProcessId", wintypes.DWORD),
        ("dwThreadId", wintypes.DWORD),
    ]


class _IO_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("ReadOperationCount", ctypes.c_uint64),
        ("WriteOperationCount", ctypes.c_uint64),
        ("OtherOperationCount", ctypes.c_uint64),
        ("ReadTransferCount", ctypes.c_uint64),
        ("WriteTransferCount", ctypes.c_uint64),
        ("OtherTransferCount", ctypes.c_uint64),
    ]


class _JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_int64),
        ("PerJobUserTimeLimit", ctypes.c_int64),
        ("LimitFlags", wintypes.DWORD),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", wintypes.DWORD),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", wintypes.DWORD),
        ("SchedulingClass", wintypes.DWORD),
    ]


class _JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", _JOBOBJECT_BASIC_LIMIT_INFORMATION),
        ("IoInfo", _IO_COUNTERS),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


class _TRUSTEE_W(ctypes.Structure):
    _fields_ = [
        ("pMultipleTrustee", ctypes.c_void_p),
        ("MultipleTrusteeOperation", wintypes.DWORD),
        ("TrusteeForm", wintypes.DWORD),
        ("TrusteeType", wintypes.DWORD),
        ("ptstrName", ctypes.c_void_p),
    ]


class _EXPLICIT_ACCESS_W(ctypes.Structure):
    _fields_ = [
        ("grfAccessPermissions", wintypes.DWORD),
        ("grfAccessMode", wintypes.DWORD),
        ("grfInheritance", wintypes.DWORD),
        ("Trustee", _TRUSTEE_W),
    ]


class _SECURITY_ATTRIBUTES(ctypes.Structure):
    _fields_ = [
        ("nLength", wintypes.DWORD),
        ("lpSecurityDescriptor", ctypes.c_void_p),
        ("bInheritHandle", wintypes.BOOL),
    ]


_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_adv = ctypes.WinDLL("advapi32", use_last_error=True)
_userenv = ctypes.WinDLL("userenv", use_last_error=True)

_k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
_k32.CreateJobObjectW.restype = wintypes.HANDLE
_k32.SetInformationJobObject.argtypes = [
    wintypes.HANDLE,
    ctypes.c_int,
    ctypes.c_void_p,
    wintypes.DWORD,
]
_k32.SetInformationJobObject.restype = wintypes.BOOL
_k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
_k32.AssignProcessToJobObject.restype = wintypes.BOOL
_k32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
_k32.TerminateJobObject.restype = wintypes.BOOL
_k32.CloseHandle.argtypes = [wintypes.HANDLE]
_k32.CloseHandle.restype = wintypes.BOOL
_k32.ResumeThread.argtypes = [wintypes.HANDLE]
_k32.ResumeThread.restype = wintypes.DWORD
_k32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
_k32.TerminateProcess.restype = wintypes.BOOL
_k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
_k32.WaitForSingleObject.restype = wintypes.DWORD
_k32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
_k32.GetExitCodeProcess.restype = wintypes.BOOL
_k32.InitializeProcThreadAttributeList.argtypes = [
    ctypes.c_void_p,
    wintypes.DWORD,
    wintypes.DWORD,
    ctypes.POINTER(ctypes.c_size_t),
]
_k32.InitializeProcThreadAttributeList.restype = wintypes.BOOL
_k32.UpdateProcThreadAttribute.argtypes = [
    ctypes.c_void_p,
    wintypes.DWORD,
    ctypes.c_size_t,
    ctypes.c_void_p,
    ctypes.c_size_t,
    ctypes.c_void_p,
    ctypes.c_void_p,
]
_k32.UpdateProcThreadAttribute.restype = wintypes.BOOL
_k32.DeleteProcThreadAttributeList.argtypes = [ctypes.c_void_p]
_k32.DeleteProcThreadAttributeList.restype = None
_k32.CreateProcessW.argtypes = [
    wintypes.LPCWSTR,
    wintypes.LPWSTR,
    ctypes.c_void_p,
    ctypes.c_void_p,
    wintypes.BOOL,
    wintypes.DWORD,
    ctypes.c_void_p,
    wintypes.LPCWSTR,
    ctypes.c_void_p,
    ctypes.POINTER(_PROCESS_INFORMATION),
]
_k32.CreateProcessW.restype = wintypes.BOOL
_k32.LocalFree.argtypes = [ctypes.c_void_p]
_k32.LocalFree.restype = ctypes.c_void_p
_k32.QueryInformationJobObject.argtypes = [
    wintypes.HANDLE,
    ctypes.c_int,
    ctypes.c_void_p,
    wintypes.DWORD,
    ctypes.POINTER(wintypes.DWORD),
]
_k32.QueryInformationJobObject.restype = wintypes.BOOL

_userenv.CreateAppContainerProfile.argtypes = [
    wintypes.LPCWSTR,
    wintypes.LPCWSTR,
    wintypes.LPCWSTR,
    ctypes.c_void_p,
    wintypes.DWORD,
    ctypes.POINTER(ctypes.c_void_p),
]
_userenv.CreateAppContainerProfile.restype = ctypes.c_long
_userenv.DeleteAppContainerProfile.argtypes = [wintypes.LPCWSTR]
_userenv.DeleteAppContainerProfile.restype = ctypes.c_long

_adv.FreeSid.argtypes = [ctypes.c_void_p]
_adv.FreeSid.restype = ctypes.c_void_p
_adv.GetNamedSecurityInfoW.argtypes = [
    wintypes.LPCWSTR,
    wintypes.DWORD,
    wintypes.DWORD,
    ctypes.c_void_p,
    ctypes.c_void_p,
    ctypes.POINTER(ctypes.c_void_p),
    ctypes.c_void_p,
    ctypes.POINTER(ctypes.c_void_p),
]
_adv.GetNamedSecurityInfoW.restype = wintypes.DWORD
_adv.SetEntriesInAclW.argtypes = [
    wintypes.ULONG,
    ctypes.POINTER(_EXPLICIT_ACCESS_W),
    ctypes.c_void_p,
    ctypes.POINTER(ctypes.c_void_p),
]
_adv.SetEntriesInAclW.restype = wintypes.DWORD
_adv.SetNamedSecurityInfoW.argtypes = [
    wintypes.LPWSTR,
    wintypes.DWORD,
    wintypes.DWORD,
    ctypes.c_void_p,
    ctypes.c_void_p,
    ctypes.c_void_p,
    ctypes.c_void_p,
]
_adv.SetNamedSecurityInfoW.restype = wintypes.DWORD


class WindowsIsolationError(RuntimeError):
    """Raised when a Windows AppContainer or Job Object boundary cannot be established."""


@dataclass(frozen=True, slots=True)
class WindowsRunResult:
    exit_code: int
    timed_out: bool
    peak_memory_bytes: int
    appcontainer_profile: str


def _create_job(memory_limit_bytes: int, active_process_limit: int) -> wintypes.HANDLE:
    job = _k32.CreateJobObjectW(None, None)
    if not job:
        raise WindowsIsolationError(f"CreateJobObjectW failed: err={ctypes.get_last_error()}")
    info = _JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
    info.BasicLimitInformation.LimitFlags = (
        JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        | JOB_OBJECT_LIMIT_ACTIVE_PROCESS
        | JOB_OBJECT_LIMIT_PROCESS_MEMORY
        | JOB_OBJECT_LIMIT_JOB_MEMORY
    )
    info.BasicLimitInformation.ActiveProcessLimit = max(1, active_process_limit)
    info.ProcessMemoryLimit = memory_limit_bytes
    info.JobMemoryLimit = memory_limit_bytes
    ok = _k32.SetInformationJobObject(
        job,
        JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS,
        ctypes.byref(info),
        ctypes.sizeof(info),
    )
    if not ok:
        err = ctypes.get_last_error()
        _k32.CloseHandle(job)
        raise WindowsIsolationError(f"SetInformationJobObject failed: err={err}")
    return wintypes.HANDLE(job)


def _update_path_acl(
    path: Path, sid_ptr: ctypes.c_void_p, access_mask: int, *, revoke: bool
) -> None:
    path_str = str(path.resolve())
    old_dacl = ctypes.c_void_p()
    sd = ctypes.c_void_p()
    rc = _adv.GetNamedSecurityInfoW(
        path_str,
        SE_FILE_OBJECT,
        DACL_SECURITY_INFORMATION,
        None,
        None,
        ctypes.byref(old_dacl),
        None,
        ctypes.byref(sd),
    )
    if rc != 0:
        raise WindowsIsolationError(f"GetNamedSecurityInfoW({path_str}) failed: rc={rc}")
    try:
        ea = _EXPLICIT_ACCESS_W()
        ea.grfAccessPermissions = access_mask
        ea.grfAccessMode = REVOKE_ACCESS if revoke else GRANT_ACCESS
        ea.grfInheritance = SUB_CONTAINERS_AND_OBJECTS_INHERIT
        ea.Trustee.TrusteeForm = TRUSTEE_IS_SID
        ea.Trustee.TrusteeType = TRUSTEE_IS_UNKNOWN
        ea.Trustee.ptstrName = sid_ptr

        new_dacl = ctypes.c_void_p()
        rc = _adv.SetEntriesInAclW(1, ctypes.byref(ea), old_dacl, ctypes.byref(new_dacl))
        if rc != 0:
            raise WindowsIsolationError(f"SetEntriesInAclW({path_str}) failed: rc={rc}")
        try:
            rc = _adv.SetNamedSecurityInfoW(
                ctypes.c_wchar_p(path_str),
                SE_FILE_OBJECT,
                DACL_SECURITY_INFORMATION,
                None,
                None,
                new_dacl,
                None,
            )
            if rc != 0:
                raise WindowsIsolationError(f"SetNamedSecurityInfoW({path_str}) failed: rc={rc}")
        finally:
            if new_dacl:
                _k32.LocalFree(new_dacl)
    finally:
        if sd:
            _k32.LocalFree(sd)


def _build_env_block(env: dict[str, str]) -> ctypes.Array[ctypes.c_wchar]:
    items = [f"{k}={v}" for k, v in sorted(env.items())]
    joined = "\x00".join(items) + "\x00\x00"
    return ctypes.create_unicode_buffer(joined)


def _quote_cmdline(args: list[str]) -> str:
    return " ".join(f'"{a}"' if (" " in a or "\t" in a or not a) else a for a in args)


def run_in_windows_appcontainer(
    executable: Path,
    args: list[str],
    *,
    cwd: Path,
    read_only_dirs: tuple[Path, ...] = (),
    writable_dirs: tuple[Path, ...] = (),
    env: dict[str, str] | None = None,
    timeout_seconds: float = 15.0,
    memory_limit_bytes: int = 256 * 1024 * 1024,
    active_process_limit: int = 8,
) -> WindowsRunResult:
    """Execute ``executable`` inside a zero-capability AppContainer bound to a Win32 Job Object.

    Always grants read/execute ONLY to ``read_only_dirs`` and read/write ONLY to
    ``writable_dirs`` for this single ephemeral AppContainer SID. Revokes every DACL grant
    and deletes the AppContainer profile in ``finally``.
    """
    profile_name = f"neuroverse.sandbox.{uuid.uuid4().hex[:16]}"
    sid = ctypes.c_void_p()
    hr = _userenv.CreateAppContainerProfile(
        profile_name,
        "NEUROVERSE Sandbox",
        "Ephemeral zero-capability isolated runtime",
        None,
        0,
        ctypes.byref(sid),
    )
    if hr != S_OK:
        raise WindowsIsolationError(f"CreateAppContainerProfile failed: hr={hr:#x}")

    granted_acls: list[Path] = []
    job: wintypes.HANDLE | None = None
    attr_buf: ctypes.Array[ctypes.c_char] | None = None
    pi = _PROCESS_INFORMATION()
    timed_out = False
    peak_mem = 0
    exit_code = -1

    try:
        # Grant minimal explicit ACLs solely to this ephemeral AppContainer SID.
        for ro_dir in read_only_dirs:
            resolved = ro_dir.resolve()
            if resolved.exists():
                _update_path_acl(
                    resolved,
                    sid,
                    FILE_GENERIC_READ | FILE_GENERIC_EXECUTE,
                    revoke=False,
                )
                granted_acls.append(resolved)
        for rw_dir in writable_dirs:
            resolved = rw_dir.resolve()
            resolved.mkdir(parents=True, exist_ok=True)
            _update_path_acl(
                resolved,
                sid,
                FILE_GENERIC_READ | FILE_GENERIC_WRITE | FILE_GENERIC_EXECUTE | DELETE,
                revoke=False,
            )
            granted_acls.append(resolved)

        job = _create_job(memory_limit_bytes, active_process_limit)

        # Build zero-capability SECURITY_CAPABILITIES attribute.
        sc = _SECURITY_CAPABILITIES()
        sc.AppContainerSid = sid
        sc.Capabilities = None
        sc.CapabilityCount = 0
        sc.Reserved = 0

        attr_size = ctypes.c_size_t(0)
        _k32.InitializeProcThreadAttributeList(None, 1, 0, ctypes.byref(attr_size))
        attr_buf = ctypes.create_string_buffer(attr_size.value)
        if not _k32.InitializeProcThreadAttributeList(attr_buf, 1, 0, ctypes.byref(attr_size)):
            raise WindowsIsolationError(
                f"InitializeProcThreadAttributeList failed: err={ctypes.get_last_error()}"
            )
        if not _k32.UpdateProcThreadAttribute(
            attr_buf,
            0,
            PROC_THREAD_ATTRIBUTE_SECURITY_CAPABILITIES,
            ctypes.byref(sc),
            ctypes.sizeof(sc),
            None,
            None,
        ):
            raise WindowsIsolationError(
                f"UpdateProcThreadAttribute failed: err={ctypes.get_last_error()}"
            )

        si = _STARTUPINFOEXW()
        si.StartupInfo.cb = ctypes.sizeof(_STARTUPINFOEXW)
        si.lpAttributeList = ctypes.cast(attr_buf, ctypes.c_void_p)

        # Minimal sanitized environment block (zero host secrets).
        # Windows AppContainer CreateProcessW requires SystemRoot, LOCALAPPDATA, and
        # USERPROFILE keys (err=203 if missing). Scope them strictly to the bounded
        # writable output dir so host user-profile paths and credentials are never leaked.
        safe_env: dict[str, str] = {
            "SystemRoot": os.environ.get("SYSTEMROOT", r"C:\Windows"),
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        if writable_dirs:
            w = str(writable_dirs[0].resolve())
            safe_env["TEMP"] = w
            safe_env["TMP"] = w
            safe_env["LOCALAPPDATA"] = w
            safe_env["USERPROFILE"] = w
        for k, v in (env or {}).items():
            safe_env[k] = v
        env_buf = _build_env_block(safe_env)

        cmdline = ctypes.create_unicode_buffer(_quote_cmdline([str(executable), *args]))
        flags = (
            CREATE_SUSPENDED
            | CREATE_UNICODE_ENVIRONMENT
            | CREATE_NO_WINDOW
            | EXTENDED_STARTUPINFO_PRESENT
        )

        if not _k32.CreateProcessW(
            str(executable),
            cmdline,
            None,
            None,
            False,
            flags,
            ctypes.cast(env_buf, ctypes.c_void_p),
            str(cwd.resolve()),
            ctypes.byref(si),
            ctypes.byref(pi),
        ):
            raise WindowsIsolationError(f"CreateProcessW failed: err={ctypes.get_last_error()}")

        # MUST assign suspended child to Job Object before resuming.
        if not _k32.AssignProcessToJobObject(job, pi.hProcess):
            err = ctypes.get_last_error()
            _k32.TerminateProcess(pi.hProcess, 1)
            raise WindowsIsolationError(f"AssignProcessToJobObject failed: err={err}")

        if _k32.ResumeThread(pi.hThread) == 0xFFFFFFFF:
            err = ctypes.get_last_error()
            _k32.TerminateJobObject(job, 1)
            raise WindowsIsolationError(f"ResumeThread failed: err={err}")

        wait_ms = max(1, int(timeout_seconds * 1000))
        wait_rc = _k32.WaitForSingleObject(pi.hProcess, wait_ms)
        if wait_rc == WAIT_TIMEOUT:
            timed_out = True
            _k32.TerminateJobObject(job, 124)
            _k32.WaitForSingleObject(pi.hProcess, 5000)

        code = wintypes.DWORD(0)
        if _k32.GetExitCodeProcess(pi.hProcess, ctypes.byref(code)):
            exit_code = int(code.value)

        # Query peak memory usage from Job Object.
        jinfo = _JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        ret_len = wintypes.DWORD(0)
        if _k32.QueryInformationJobObject(
            job,
            JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS,
            ctypes.byref(jinfo),
            ctypes.sizeof(jinfo),
            ctypes.byref(ret_len),
        ):
            peak_mem = int(max(jinfo.PeakProcessMemoryUsed, jinfo.PeakJobMemoryUsed))
    finally:
        if job:
            with suppress(OSError):
                _k32.TerminateJobObject(job, 1)
        if pi.hThread:
            _k32.CloseHandle(pi.hThread)
        if pi.hProcess:
            _k32.CloseHandle(pi.hProcess)
        if job:
            _k32.CloseHandle(job)
        if attr_buf is not None:
            _k32.DeleteProcThreadAttributeList(attr_buf)
        for p in reversed(granted_acls):
            with suppress(WindowsIsolationError, OSError):
                _update_path_acl(p, sid, 0, revoke=True)
        if sid:
            _adv.FreeSid(sid)
        with suppress(OSError):
            _userenv.DeleteAppContainerProfile(profile_name)

    return WindowsRunResult(
        exit_code=exit_code,
        timed_out=timed_out,
        peak_memory_bytes=peak_mem,
        appcontainer_profile=profile_name,
    )
