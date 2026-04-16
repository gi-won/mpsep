"""
MPSEP Autostart — Windows 시작 프로그램 등록/해제

레지스트리: HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run
키 이름: MPSEP
값: EXE 경로 + --minimized 플래그
"""

import sys
import os

from app.utils.logger import get_logger

logger = get_logger("MPSEP.autostart")

REGISTRY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP_NAME = "MPSEP"


def _get_exe_path() -> str:
    """현재 실행 파일(EXE 또는 python 스크립트) 경로를 반환"""
    if getattr(sys, "frozen", False):
        # PyInstaller로 빌드된 EXE — console=False가 spec에 설정되어 있으므로 그대로 사용
        return sys.executable
    else:
        # 개발 모드 — pythonw.exe를 사용해 CMD 창 없이 백그라운드 실행
        # python.exe는 콘솔 서브시스템이라 시작 시 CMD 창이 뜸
        # pythonw.exe는 윈도우 서브시스템이라 CMD 창 없이 실행됨
        python_exe = sys.executable  # 예: .venv311\Scripts\python.exe
        pythonw_exe = python_exe.replace("python.exe", "pythonw.exe")

        if os.path.exists(pythonw_exe):
            interpreter = pythonw_exe
            logger.debug(f"pythonw.exe 사용: {interpreter}")
        else:
            # pythonw.exe가 없으면 python.exe 사용 (CMD 창 뜰 수 있음, 경고 기록)
            interpreter = python_exe
            logger.warning(
                "pythonw.exe를 찾을 수 없습니다. python.exe를 사용합니다. "
                "시작 시 CMD 창이 잠깐 나타날 수 있습니다."
            )

        script = os.path.abspath("main.py")
        return f'"{interpreter}" "{script}"'


def is_autostart_enabled() -> bool:
    """
    Windows 시작 프로그램에 MPSEP가 등록되어 있는지 확인합니다.

    Returns:
        True: 등록됨, False: 미등록 또는 비-Windows
    """
    if sys.platform != "win32":
        logger.debug("비-Windows 환경 — 자동 시작 미지원")
        return False

    try:
        import winreg
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            REGISTRY_PATH,
            0,
            winreg.KEY_READ,
        )
        try:
            winreg.QueryValueEx(key, APP_NAME)
            return True
        except FileNotFoundError:
            return False
        finally:
            winreg.CloseKey(key)
    except Exception as e:
        logger.error(f"자동 시작 상태 확인 실패: {e}")
        return False


def enable_autostart():
    """
    Windows 시작 프로그램에 MPSEP를 등록합니다.
    시작 시 --minimized 플래그로 트레이 모드 실행.
    """
    if sys.platform != "win32":
        logger.warning("비-Windows 환경 — 자동 시작 등록 불가")
        return

    try:
        import winreg
        exe_path = _get_exe_path()
        value = f'{exe_path} --minimized'

        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            REGISTRY_PATH,
            0,
            winreg.KEY_WRITE,
        )
        winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, value)
        winreg.CloseKey(key)

        logger.info(f"자동 시작 등록 완료: {value}")
    except Exception as e:
        logger.error(f"자동 시작 등록 실패: {e}")
        raise


def disable_autostart():
    """
    Windows 시작 프로그램에서 MPSEP를 제거합니다.
    """
    if sys.platform != "win32":
        logger.warning("비-Windows 환경 — 자동 시작 해제 불가")
        return

    try:
        import winreg
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            REGISTRY_PATH,
            0,
            winreg.KEY_WRITE,
        )
        try:
            winreg.DeleteValue(key, APP_NAME)
            logger.info("자동 시작 해제 완료")
        except FileNotFoundError:
            logger.debug("자동 시작이 이미 해제된 상태")
        finally:
            winreg.CloseKey(key)
    except Exception as e:
        logger.error(f"자동 시작 해제 실패: {e}")
        raise


def set_autostart(enabled: bool):
    """
    자동 시작 설정을 변경합니다.

    Args:
        enabled: True=등록, False=해제
    """
    if enabled:
        enable_autostart()
    else:
        disable_autostart()


if __name__ == "__main__":
    print("=== MPSEP Autostart 테스트 ===")
    print(f"플랫폼: {sys.platform}")
    print(f"EXE 경로: {_get_exe_path()}")
    print(f"자동 시작 상태: {is_autostart_enabled()}")

    if sys.platform == "win32":
        print("\n등록 테스트...")
        enable_autostart()
        print(f"등록 후 상태: {is_autostart_enabled()}")

        print("해제 테스트...")
        disable_autostart()
        print(f"해제 후 상태: {is_autostart_enabled()}")
    else:
        print("(Windows에서만 실제 테스트 가능)")

    print("\n✅ Autostart 테스트 완료")
