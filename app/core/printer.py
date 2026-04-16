"""
MPSEP Printer — Windows 인쇄 처리

기능:
- 기본 프린터 자동 출력
- 지정 프린터 선택
- 인쇄 매수 설정
- 인쇄 실패 시 재시도 (최대 3회)

인쇄 방식 (우선순위):
  1. SumatraPDF CLI (설치된 경우, 가장 안정적)
  2. Microsoft Edge headless 인쇄 (Windows 11 기본 제공)
  3. Adobe Acrobat Reader CLI
  4. win32api.ShellExecute fallback
"""

import os
import shutil
import subprocess
import sys
import time
from typing import Optional

from app.models.profile import PrintConfig
from app.utils.logger import get_logger

logger = get_logger("MPSEP.printer")

MAX_RETRIES = 3
RETRY_DELAY = 2  # 초

# 저장 대화창이 필요한 가상(소프트웨어) 프린터 이름 목록 (소문자 비교)
_INTERACTIVE_PRINTERS = (
    "microsoft print to pdf",
    "microsoft xps document writer",
    "onenote",
    "onenote for windows 10",
    "send to onenote",
    "send to onenote 2016",
    "fax",
)


def get_default_printer() -> Optional[str]:
    """
    Windows 기본 프린터 이름을 반환합니다.

    Returns:
        프린터 이름, 없으면 None
    """
    if sys.platform != "win32":
        logger.warning("비-Windows 환경 — 기본 프린터 조회 불가")
        return None

    try:
        import win32print
        printer_name = win32print.GetDefaultPrinter()
        logger.debug(f"기본 프린터: {printer_name}")
        return printer_name
    except Exception as e:
        logger.error(f"기본 프린터 조회 실패: {e}")
        return None


def get_available_printers() -> list[str]:
    """
    사용 가능한 프린터 목록을 반환합니다.

    Returns:
        프린터 이름 리스트
    """
    if sys.platform != "win32":
        logger.warning("비-Windows 환경 — 프린터 목록 조회 불가")
        return []

    try:
        import win32print
        printers = win32print.EnumPrinters(
            win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS,
            None, 1
        )
        printer_names = [p[2] for p in printers]
        logger.debug(f"사용 가능한 프린터: {len(printer_names)}개")
        return printer_names
    except Exception as e:
        logger.error(f"프린터 목록 조회 실패: {e}")
        return []


def print_pdf(
    pdf_path: str,
    print_config: PrintConfig,
) -> tuple[bool, str]:
    """
    PDF 파일을 인쇄합니다.

    Args:
        pdf_path: 인쇄할 PDF 파일 경로
        print_config: 인쇄 설정

    Returns:
        (성공 여부, 메시지)
    """
    if not os.path.exists(pdf_path):
        return False, f"PDF 파일을 찾을 수 없습니다: {pdf_path}"

    if sys.platform != "win32":
        logger.warning("비-Windows 환경 — 인쇄 시뮬레이션")
        return True, "인쇄 시뮬레이션 완료 (비-Windows)"

    # 프린터 결정
    if print_config.mode == "advanced" and print_config.printer_name:
        printer_name = print_config.printer_name
    else:
        printer_name = get_default_printer()
        if not printer_name:
            return False, "기본 프린터를 찾을 수 없습니다"

    # 재시도 로직
    last_error = ""
    for attempt in range(1, MAX_RETRIES + 1):
        success, msg = _do_print(
            pdf_path=pdf_path,
            printer_name=printer_name,
            copies=print_config.copies,
            duplex=print_config.duplex,
        )
        if success:
            return True, msg
        else:
            last_error = msg
            logger.warning(f"인쇄 시도 {attempt}/{MAX_RETRIES} 실패: {msg}")
            if attempt < MAX_RETRIES:
                time.sleep(RETRY_DELAY)

    return False, f"인쇄 실패 ({MAX_RETRIES}회 재시도 후): {last_error}"


def _find_sumatra() -> Optional[str]:
    """SumatraPDF 실행파일 경로를 찾습니다."""
    candidates = [
        shutil.which("SumatraPDF"),
        shutil.which("SumatraPDF.exe"),
        r"C:\Program Files\SumatraPDF\SumatraPDF.exe",
        r"C:\Program Files (x86)\SumatraPDF\SumatraPDF.exe",
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "SumatraPDF", "SumatraPDF.exe"),
        os.path.join(os.environ.get("USERPROFILE", ""), "AppData", "Local", "SumatraPDF", "SumatraPDF.exe"),
    ]
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return None



def _find_acrobat() -> Optional[str]:
    """Adobe Acrobat/Reader 실행파일 경로를 찾습니다."""
    candidates = [
        shutil.which("AcroRd32"),
        shutil.which("Acrobat"),
        r"C:\Program Files (x86)\Adobe\Acrobat Reader DC\Reader\AcroRd32.exe",
        r"C:\Program Files\Adobe\Acrobat DC\Acrobat\Acrobat.exe",
        r"C:\Program Files (x86)\Adobe\Reader 11.0\Reader\AcroRd32.exe",
    ]
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return None


def _is_interactive_printer(printer_name: str) -> bool:
    """
    저장/대화창이 필요한 가상(소프트웨어) 프린터인지 확인합니다.

    Microsoft Print to PDF, XPS, OneNote, Fax 등은 사용자가
    저장 위치를 지정해야 하므로 대화창 모드로 열어야 합니다.
    """
    name_lower = printer_name.lower()
    return any(keyword in name_lower for keyword in _INTERACTIVE_PRINTERS)


def _do_print(
    pdf_path: str,
    printer_name: str,
    copies: int = 1,
    duplex: bool = False,
) -> tuple[bool, str]:
    """
    실제 인쇄 수행.

    우선순위:
    0. 가상 프린터(Microsoft Print to PDF 등) → 대화창 모드
    1. SumatraPDF CLI
    2. Adobe Acrobat Reader CLI
    3. win32api.ShellExecute "printto" fallback
    """
    filename = os.path.basename(pdf_path)

    # --- 방법 0: 가상 프린터 — 사용자 대화창으로 열기 ---
    if _is_interactive_printer(printer_name):
        logger.info(f"가상 프린터 감지 — 대화창 모드: {printer_name}")
        return _print_interactive(pdf_path, printer_name, filename)

    # --- 방법 1: SumatraPDF CLI ---
    sumatra = _find_sumatra()
    if sumatra:
        return _print_via_sumatra(sumatra, pdf_path, printer_name, copies, filename, duplex=duplex)

    # --- 방법 2: Adobe Acrobat Reader CLI ---
    acrobat = _find_acrobat()
    if acrobat:
        return _print_via_acrobat(acrobat, pdf_path, printer_name, copies, filename)

    # --- 방법 3: win32api ShellExecute "printto" fallback ---
    return _print_via_shell(pdf_path, printer_name, copies, filename)


def _run_silent(cmd: list, timeout: int = 60) -> tuple[bool, str]:
    """명령어를 창 없이 실행하고 결과를 반환합니다."""
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW

    try:
        result = subprocess.run(
            cmd,
            startupinfo=si,
            capture_output=True,
            timeout=timeout,
        )
        return result.returncode == 0, result.stderr.decode("utf-8", errors="ignore").strip()
    except subprocess.TimeoutExpired:
        return False, "인쇄 시간 초과"
    except Exception as e:
        return False, str(e)


def _print_via_sumatra(
    sumatra: str, pdf_path: str, printer_name: str, copies: int, filename: str,
    duplex: bool = False,
) -> tuple[bool, str]:
    """SumatraPDF CLI로 인쇄합니다."""
    try:
        cmd = [sumatra, "-print-to", printer_name]
        settings_parts = []
        if copies > 1:
            settings_parts.append(f"{copies}x")
        if duplex:
            settings_parts.append("duplex")
        if settings_parts:
            cmd.extend(["-print-settings", ",".join(settings_parts)])
        cmd.append(pdf_path)

        ok, err = _run_silent(cmd, timeout=60)
        if ok:
            msg = f"인쇄 완료(SumatraPDF): {filename} → {printer_name} ({copies}매)"
            logger.info(msg)
            return True, msg
        else:
            msg = f"SumatraPDF 인쇄 오류: {err}"
            logger.error(msg)
            return False, msg
    except Exception as e:
        return False, f"SumatraPDF 인쇄 실패: {e}"


def _print_interactive(
    pdf_path: str, printer_name: str, filename: str
) -> tuple[bool, str]:
    """
    가상 프린터(Microsoft Print to PDF, XPS, OneNote, Fax 등) 전용.

    기본 인쇄 동사가 없거나 실패하는 경우가 많으므로,
    확실하게 '저장 위치 지정' 대화창을 띄워 파일을 해당 위치로 복사하는
    가상 인쇄 동작을 직접 수행합니다.
    """
    import subprocess
    import sys

    # PyQt 및 스레드 충돌을 피하기 위해 별도 프로세스로 tkinter 대화창 실행
    script = f"""
import sys, shutil
import tkinter as tk
from tkinter import filedialog

pdf_path = {repr(pdf_path)}
filename = {repr(filename)}
printer_name = {repr(printer_name)}

root = tk.Tk()
root.withdraw()
root.attributes('-topmost', True)

save_path = filedialog.asksaveasfilename(
    title=f"저장 위치 지정 ({printer_name})",
    defaultextension=".pdf",
    filetypes=[("PDF Document", "*.pdf"), ("All files", "*.*")],
    initialfile=filename
)

if save_path:
    shutil.copy(pdf_path, save_path)
    sys.exit(0)
else:
    sys.exit(1)
"""
    try:
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW

        result = subprocess.run(
            [sys.executable, "-c", script],
            startupinfo=si,
            capture_output=True,
            timeout=300  # 사용자가 입력할 때까지 넉넉히 대기
        )
        if result.returncode == 0:
            msg = f"대화창 저장 완료: {filename} (가상 프린터: {printer_name})"
            logger.info(msg)
            return True, msg
        else:
            msg = f"인쇄(저장) 취소됨: {filename}"
            logger.warning(msg)
            return False, msg
    except Exception as e:
        error_msg = f"가상 프린터 저장 대화창 오류: {e}"
        logger.error(error_msg)
        return False, error_msg


def _print_via_acrobat(
    acrobat: str, pdf_path: str, printer_name: str, copies: int, filename: str
) -> tuple[bool, str]:
    """Adobe Acrobat Reader CLI로 인쇄합니다."""
    try:
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW

        for _ in range(copies):
            # /t 플래그: 인쇄 후 자동 종료
            cmd = [acrobat, "/t", pdf_path, printer_name]

            proc = subprocess.Popen(cmd, startupinfo=si,
                                    stdin=subprocess.DEVNULL,
                                    stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL)
            # Acrobat는 인쇄 후 자동 종료됨, 최대 30초 대기
            try:
                proc.wait(timeout=30)
            except subprocess.TimeoutExpired:
                proc.kill()

        msg = f"인쇄 완료(Acrobat): {filename} → {printer_name} ({copies}매)"
        logger.info(msg)
        return True, msg
    except Exception as e:
        return False, f"Acrobat 인쇄 실패: {e}"


def _print_via_shell(
    pdf_path: str, printer_name: str, copies: int, filename: str
) -> tuple[bool, str]:
    """
    win32api.ShellExecute "printto" 동사로 인쇄합니다.
    "print" 대신 "printto"를 사용하면 프린터를 직접 지정할 수 있습니다.
    """
    try:
        import win32api

        for copy_num in range(copies):
            # "printto" 동사: 대화창 없이 지정 프린터로 직접 인쇄
            win32api.ShellExecute(
                0,
                "printto",
                pdf_path,
                f'"{printer_name}"',
                ".",
                0,
            )
            logger.debug(
                f"인쇄 전송(ShellExecute): {filename} → {printer_name} "
                f"(매수 {copy_num + 1}/{copies})"
            )

        # ShellExecute는 비동기: 스풀러에 전달됐으면 성공
        time.sleep(1)
        msg = f"인쇄 완료: {filename} → {printer_name} ({copies}매)"
        logger.info(msg)
        return True, msg

    except Exception as e:
        error_msg = f"인쇄 오류: {type(e).__name__}: {e}"
        logger.error(error_msg)
        return False, error_msg


def print_pdf_sumatra(
    pdf_path: str,
    printer_name: Optional[str] = None,
    copies: int = 1,
) -> tuple[bool, str]:
    """
    SumatraPDF CLI를 사용한 인쇄 (외부에서 직접 호출용).
    SumatraPDF가 설치되어 있어야 합니다.
    """
    sumatra = _find_sumatra()
    if not sumatra:
        return False, "SumatraPDF를 찾을 수 없습니다"

    target_printer = printer_name or get_default_printer() or "default"
    return _print_via_sumatra(sumatra, pdf_path, target_printer, copies, os.path.basename(pdf_path))


if __name__ == "__main__":
    print("=== MPSEP Printer 테스트 ===")
    print(f"플랫폼: {sys.platform}")

    if sys.platform == "win32":
        default = get_default_printer()
        print(f"기본 프린터: {default}")

        printers = get_available_printers()
        print(f"사용 가능한 프린터 ({len(printers)}개):")
        for p in printers:
            marker = " ← 기본" if p == default else ""
            print(f"  - {p}{marker}")

        # SumatraPDF 감지
        sumatra = _find_sumatra()
        acrobat = _find_acrobat()
        print(f"\n인쇄 엔진 감지:")
        print(f"  SumatraPDF: {sumatra or '미설치'}")
        print(f"  Acrobat: {acrobat or '미설치'}")
    else:
        print("(Windows에서만 실제 인쇄 테스트 가능)")

    print("\n✅ Printer 모듈 구조 테스트 완료")
