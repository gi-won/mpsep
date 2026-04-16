from __future__ import annotations

import ctypes
from ctypes import wintypes
import sys
import atexit
import os


ERROR_ALREADY_EXISTS = 183
_mutex_handle = None
_lock_file = None


def acquire_single_instance(name: str = "MPSEP.Singleton") -> bool:
    """Acquire a process-wide singleton lock on Windows.

    Returns True when this is the first instance, False when another instance
    is already running.
    """
    global _mutex_handle, _lock_file

    if sys.platform != "win32":
        return True

    # Windows mutex 방식이 일부 환경에서 불안정한 경우가 있어 파일 락을 우선 사용
    try:
        import msvcrt
        appdata = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        lock_dir = os.path.join(appdata, "MPSEP")
        os.makedirs(lock_dir, exist_ok=True)
        lock_path = os.path.join(lock_dir, f"{name}.lock")

        lock_file = open(lock_path, "a+b")
        lock_file.seek(0)
        try:
            msvcrt.locking(lock_file.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            lock_file.close()
            return False

        _lock_file = lock_file

        def _release_lock() -> None:
            global _lock_file
            if _lock_file:
                try:
                    _lock_file.seek(0)
                    msvcrt.locking(_lock_file.fileno(), msvcrt.LK_UNLCK, 1)
                except OSError:
                    pass
                finally:
                    _lock_file.close()
                    _lock_file = None

        atexit.register(_release_lock)
        return True
    except Exception:
        # 최후 fallback: 기존 mutex 방식 시도
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
        kernel32.CreateMutexW.restype = wintypes.HANDLE

        ctypes.set_last_error(0)
        handle = kernel32.CreateMutexW(None, False, f"Local\\{name}")
        if not handle:
            return True

        if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
            kernel32.CloseHandle(handle)
            return False

        _mutex_handle = handle
        return True


def show_already_running_message(title: str = "MPSEP") -> None:
    """Show a simple native warning dialog when another instance exists."""
    if sys.platform != "win32":
        return
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.MessageBoxW(
        None,
        "MPSEP가 이미 실행 중입니다.\n작업 표시줄 트레이에서 확인해 주세요.",
        title,
        0x00000030,  # MB_ICONWARNING
    )


def activate_existing_window(window_title: str = "MPSEP") -> bool:
    """Try to bring the existing MPSEP window to foreground on Windows."""
    if sys.platform != "win32":
        return False

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.FindWindowW.restype = wintypes.HWND
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.IsIconic.restype = wintypes.BOOL
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.ShowWindow.restype = wintypes.BOOL
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.SetForegroundWindow.restype = wintypes.BOOL

    hwnd = user32.FindWindowW(None, window_title)
    if not hwnd:
        return False

    # Restore minimized windows; otherwise force show.
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)   # SW_RESTORE
    else:
        user32.ShowWindow(hwnd, 5)   # SW_SHOW

    return bool(user32.SetForegroundWindow(hwnd))
