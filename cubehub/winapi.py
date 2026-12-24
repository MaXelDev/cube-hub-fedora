"""The few Windows calls the app needs (ctypes, no dependency): processes, windows, idle time."""
from __future__ import annotations

import ctypes
import os
from ctypes import wintypes as W

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
user32 = ctypes.WinDLL("user32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")

kernel32.OpenProcess.restype = W.HANDLE
kernel32.OpenProcess.argtypes = (W.DWORD, W.BOOL, W.DWORD)
kernel32.CloseHandle.argtypes = (W.HANDLE,)
kernel32.QueryFullProcessImageNameW.argtypes = (W.HANDLE, W.DWORD, W.LPWSTR, ctypes.POINTER(W.DWORD))
kernel32.WaitForSingleObject.argtypes = (W.HANDLE, W.DWORD)
kernel32.TerminateProcess.argtypes = (W.HANDLE, W.UINT)
kernel32.CreateToolhelp32Snapshot.restype = W.HANDLE
kernel32.CreateToolhelp32Snapshot.argtypes = (W.DWORD, W.DWORD)
user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.GetWindowLongPtrW.argtypes = (W.HWND, ctypes.c_int)
user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.SetWindowLongPtrW.argtypes = (W.HWND, ctypes.c_int, ctypes.c_ssize_t)
user32.SetWindowPos.argtypes = (W.HWND, W.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, W.UINT)
user32.GetWindowThreadProcessId.argtypes = (W.HWND, ctypes.POINTER(W.DWORD))
user32.GetWindow.restype = W.HWND
user32.GetWindow.argtypes = (W.HWND, W.UINT)
for _name in ("IsWindowVisible", "IsIconic", "SetForegroundWindow", "GetWindowTextLengthW"):
    getattr(user32, _name).argtypes = (W.HWND,)
user32.ShowWindow.argtypes = (W.HWND, ctypes.c_int)
user32.RegisterHotKey.argtypes = (W.HWND, ctypes.c_int, W.UINT, W.UINT)

QUERY_LIMITED, SYNCHRONIZE, TERMINATE = 0x1000, 0x00100000, 0x0001
GWL_EXSTYLE, WS_EX_TRANSPARENT, WS_EX_LAYERED, WS_EX_NOACTIVATE = -20, 0x20, 0x80000, 0x08000000
CREATE_NO_WINDOW = 0x08000000


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [("dwSize", W.DWORD), ("cntUsage", W.DWORD), ("th32ProcessID", W.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", W.DWORD), ("cntThreads", W.DWORD),
                ("th32ParentProcessID", W.DWORD), ("pcPriClassBase", ctypes.c_long), ("dwFlags", W.DWORD),
                ("szExeFile", ctypes.c_wchar * 260)]


def processes() -> dict[int, tuple[int, str]]:
    """pid → (parent pid, program name) of every process."""
    result = {}
    snapshot = kernel32.CreateToolhelp32Snapshot(2, 0)
    entry = PROCESSENTRY32W(dwSize=ctypes.sizeof(PROCESSENTRY32W))
    ok = kernel32.Process32FirstW(W.HANDLE(snapshot), ctypes.byref(entry))
    while ok:
        result[entry.th32ProcessID] = (entry.th32ParentProcessID, entry.szExeFile)
        ok = kernel32.Process32NextW(W.HANDLE(snapshot), ctypes.byref(entry))
    kernel32.CloseHandle(snapshot)
    return result


def ancestors(pid: int, table=None) -> list[int]:
    """The process, its parent, its parent's parent…"""
    table = table or processes()
    chain = []
    while pid and pid in table and pid not in chain and len(chain) < 32:
        chain.append(pid)
        pid = table[pid][0]
    return chain


def process_path(pid) -> str | None:
    """Program of a running process; None when it has ended (or belongs to the system)."""
    if not isinstance(pid, int) or pid <= 0:
        return None
    handle = kernel32.OpenProcess(QUERY_LIMITED | SYNCHRONIZE, False, pid)
    if not handle:
        return None
    try:
        if kernel32.WaitForSingleObject(handle, 0) == 0:   # ended, but someone still holds it
            return None
        buffer, size = ctypes.create_unicode_buffer(1024), W.DWORD(1024)
        if not kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return None
        return buffer.value
    finally:
        kernel32.CloseHandle(handle)


def is_claude_path(path) -> bool:
    path = (path or "").replace("\\", "/").lower()
    return path.rsplit("/", 1)[-1] in ("claude.exe", "claude") or "/claude/versions/" in path


def terminate(pid: int) -> bool:
    handle = kernel32.OpenProcess(TERMINATE, False, pid)
    if not handle:
        return False
    try:
        return bool(kernel32.TerminateProcess(handle, 1))
    finally:
        kernel32.CloseHandle(handle)


def seconds_since_last_input() -> float:
    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", W.UINT), ("dwTime", W.DWORD)]
    info = LASTINPUTINFO(cbSize=ctypes.sizeof(LASTINPUTINFO))
    if not user32.GetLastInputInfo(ctypes.byref(info)):
        return 0.0
    return ((kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF) / 1000


def windows_of(pids) -> list[tuple[int, int]]:
    """(window, pid) of the visible main windows of these processes, front one first."""
    found = []

    @ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
    def visit(hwnd, _):
        if user32.IsWindowVisible(hwnd) and not user32.GetWindow(hwnd, 4) and user32.GetWindowTextLengthW(hwnd):
            pid = W.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value in pids:
                found.append((hwnd, pid.value))
        return True
    user32.EnumWindows(visit, 0)
    return found


def raise_window(hwnd):
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)
    user32.SetForegroundWindow(hwnd)


def set_click_through(hwnd: int, on: bool):
    """Mouse events go to the windows below (on), or to this window (off)."""
    old = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
    new = (old | WS_EX_TRANSPARENT | WS_EX_LAYERED) if on else (old & ~WS_EX_TRANSPARENT)
    if new != old:
        user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, new)


def keep_on_top(hwnd: int):
    user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)   # no size, no move, no activate


def is_left_button_down() -> bool:
    button = 2 if user32.GetSystemMetrics(23) else 1   # buttons swapped for left-handers
    return bool(user32.GetAsyncKeyState(button) & 0x8000)


def dark_title_bar(hwnd: int):
    value = ctypes.c_int(1)
    dwmapi.DwmSetWindowAttribute(W.HWND(hwnd), 20, ctypes.byref(value), 4)
    black = W.DWORD(0x000B0A0A)   # caption in the Hub's black (Windows 11)
    dwmapi.DwmSetWindowAttribute(W.HWND(hwnd), 35, ctypes.byref(black), 4)


def clean_environment() -> dict:
    """The environment for a new Claude: when the app itself was started from a Claude Code
    session, that session's variables must not reach the ones it starts."""
    env = dict(os.environ)
    if "CLAUDECODE" in env:
        env = {k: v for k, v in env.items() if not k.upper().startswith("CLAUDE")}
    env.pop("CUBE_HUB_TERMINAL", None)
    return env
