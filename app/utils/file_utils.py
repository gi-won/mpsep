from __future__ import annotations

"""
MPSEP File Utils — 파일명 생성, 중복 처리, 폴더 열기

파일명 규칙: {날짜}_{제목}_{원본파일명}.pdf
중복 시: _1, _2 접미사 추가
"""

import os
import re
import sys
import subprocess
from datetime import datetime

from app.utils.logger import get_logger

logger = get_logger("MPSEP.file_utils")


def resource_path(*parts: str) -> str:
    """리소스 파일의 절대 경로를 반환합니다. (PyInstaller 번들 호환)

    개발 환경에서는 프로젝트 루트 기준, PyInstaller 번들에서는
    sys._MEIPASS 기준으로 경로를 해석합니다.
    """
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    return os.path.join(base, *parts)


# 파일명에 사용할 수 없는 문자
INVALID_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
MAX_FILENAME_LENGTH = 200  # Windows 경로 길이 제한 고려


def sanitize_filename(name: str) -> str:
    """
    파일명에 사용할 수 없는 문자를 제거/치환합니다.

    Args:
        name: 원본 문자열

    Returns:
        안전한 파일명 문자열
    """
    # 무효 문자를 언더스코어로 치환
    sanitized = INVALID_CHARS.sub("_", name)
    # 연속 언더스코어 정리
    sanitized = re.sub(r"_+", "_", sanitized)
    # 앞뒤 공백/점/언더스코어 제거
    sanitized = sanitized.strip(" ._")
    # 길이 제한
    if len(sanitized) > MAX_FILENAME_LENGTH:
        sanitized = sanitized[:MAX_FILENAME_LENGTH]
    return sanitized or "unnamed"


def generate_pdf_filename(
    subject: str,
    original_filename: str,
    date: datetime | None = None,
    template: str = "{date}_{subject}_{original}",
) -> str:
    """
    MPSEP 규칙에 따른 PDF 파일명을 생성합니다.

    형식: {날짜}_{제목}_{원본파일명}.pdf

    Args:
        subject: 메일 제목
        original_filename: 원본 첨부파일명
        date: 날짜 (기본: 오늘)

    Returns:
        생성된 파일명
    """
    if date is None:
        date = datetime.now()

    date_str = date.strftime("%Y-%m-%d")
    safe_subject = sanitize_filename(subject)
    # 원본 파일명에서 .pdf 확장자 제거
    base_name = os.path.splitext(original_filename)[0]
    safe_base = sanitize_filename(base_name)
    mapping = {
        "subject": safe_subject,
        "original": safe_base,
        "date": date_str,
        "yyyymmdd": date.strftime("%Y%m%d"),
        "mmdd": date.strftime("%m%d"),
        "yyyy": date.strftime("%Y"),
        "mm": date.strftime("%m"),
        "dd": date.strftime("%d"),
    }
    raw_template = (template or "").strip() or "{date}_{subject}_{original}"

    try:
        rendered = raw_template.format(**mapping)
    except (KeyError, ValueError):
        rendered = "{date}_{subject}_{original}".format(**mapping)

    rendered = rendered.strip()
    if rendered.lower().endswith(".pdf"):
        rendered = rendered[:-4]
    safe_rendered = sanitize_filename(rendered)
    return f"{safe_rendered}.pdf"


def resolve_duplicate(folder: str, filename: str) -> str:
    """
    폴더 내 중복 파일명이 있으면 _1, _2 접미사를 추가합니다.

    Args:
        folder: 대상 폴더 경로
        filename: 원본 파일명

    Returns:
        중복이 없는 최종 파일명
    """
    filepath = os.path.join(folder, filename)
    if not os.path.exists(filepath):
        return filename

    base, ext = os.path.splitext(filename)
    counter = 1
    while True:
        new_filename = f"{base}_{counter}{ext}"
        new_filepath = os.path.join(folder, new_filename)
        if not os.path.exists(new_filepath):
            logger.debug(f"중복 파일명 해결: {filename} → {new_filename}")
            return new_filename
        counter += 1


def save_pdf(data: bytes, folder: str, filename: str) -> str:
    """
    PDF 데이터를 파일로 저장합니다 (중복 자동 처리).

    Args:
        data: PDF 바이너리 데이터
        folder: 저장 폴더 경로
        filename: 파일명

    Returns:
        실제 저장된 전체 경로
    """
    os.makedirs(folder, exist_ok=True)
    final_name = resolve_duplicate(folder, filename)
    filepath = os.path.join(folder, final_name)

    with open(filepath, "wb") as f:
        f.write(data)

    logger.info(f"PDF 저장 완료: {filepath} ({len(data):,} bytes)")
    return filepath


def open_folder_in_explorer(folder_path: str):
    """
    Windows 탐색기에서 폴더를 엽니다.
    폴더가 없으면 자동 생성을 시도한 뒤 엽니다.
    생성에도 실패하면 상위 폴더를 열거나 경고를 기록합니다.

    Args:
        folder_path: 열 폴더 경로
    """
    if not os.path.isdir(folder_path):
        # 폴더가 없으면 생성 시도
        try:
            os.makedirs(folder_path, exist_ok=True)
            logger.info(f"폴더 자동 생성: {folder_path}")
        except OSError as e:
            logger.warning(f"폴더 생성 실패: {folder_path} — {e}")
            # 생성 실패 시 상위 폴더 열기 시도
            parent = os.path.dirname(folder_path)
            if os.path.isdir(parent):
                logger.info(f"상위 폴더 열기: {parent}")
                folder_path = parent
            else:
                logger.warning(f"상위 폴더도 없습니다: {parent}")
                return

    if sys.platform == "win32":
        os.startfile(folder_path)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", folder_path])
    else:
        subprocess.Popen(["xdg-open", folder_path])

    logger.debug(f"탐색기에서 폴더 열기: {folder_path}")


def open_file_in_explorer(file_path: str):
    """
    Windows 탐색기에서 파일을 선택한 상태로 엽니다.

    Args:
        file_path: 파일 경로
    """
    if sys.platform == "win32":
        subprocess.Popen(["explorer", "/select,", os.path.normpath(file_path)])
    else:
        # 비-Windows에서는 파일이 있는 폴더를 열기
        open_folder_in_explorer(os.path.dirname(file_path))

    logger.debug(f"탐색기에서 파일 선택: {file_path}")


if __name__ == "__main__":
    print("=== MPSEP File Utils 테스트 ===")

    # 파일명 생성 테스트
    name = generate_pdf_filename(
        subject="[일일보고] 2026년 4월 10일",
        original_filename="daily_report.pdf",
    )
    print(f"생성된 파일명: {name}")

    # 특수문자 처리 테스트
    name2 = generate_pdf_filename(
        subject='회의록: "전략회의" <긴급>',
        original_filename="meeting/notes?.pdf",
    )
    print(f"특수문자 처리: {name2}")

    # sanitize 테스트
    print(f"sanitize: {sanitize_filename('a/b:c*d?e')}")

    print("\n✅ File Utils 테스트 완료")
