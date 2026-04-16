"""
MPSEP Stamp Engine — PDF 도장/도장방 합성 (PyMuPDF)

기능:
- PDF 페이지에 PNG 이미지(도장 또는 도장방)를 좌표/크기 기반으로 합성
- 프리셋 위치(9곳) 또는 커스텀 좌표(x%, y%) 지원
- 적용 범위: 첫 페이지, 마지막 페이지, 모든 페이지
- 미리보기용 렌더링 (바이트 반환)
"""

import os
from typing import Optional

import fitz  # PyMuPDF

from app.models.profile import StampConfig
from app.utils.logger import get_logger

logger = get_logger("MPSEP.stamp_engine")


def apply_stamp(
    pdf_path: str,
    output_path: str,
    stamp_config: StampConfig,
) -> str:
    """
    PDF에 도장/도장방 이미지를 합성하여 새 파일로 저장합니다.

    Args:
        pdf_path: 원본 PDF 파일 경로
        output_path: 합성 결과 저장 경로
        stamp_config: 도장/도장방 설정

    Returns:
        저장된 파일 경로

    Raises:
        FileNotFoundError: PDF 또는 도장 이미지가 없을 때
        ValueError: 잘못된 설정일 때
    """
    # 입력 검증
    if not os.path.exists(pdf_path):
        raise FileNotFoundError(f"PDF 파일을 찾을 수 없습니다: {pdf_path}")
    if not os.path.exists(stamp_config.image_path):
        raise FileNotFoundError(f"도장 이미지를 찾을 수 없습니다: {stamp_config.image_path}")

    doc = fitz.open(pdf_path)
    stamp_img = fitz.open(stamp_config.image_path)

    try:
        # 이미지의 원본 크기
        img_page = stamp_img[0]  # 이미지를 단일 페이지 PDF로 취급
        img_rect = img_page.rect

        # 적용할 페이지 인덱스 결정
        page_indices = _get_target_pages(doc, stamp_config.apply_to)

        for page_idx in page_indices:
            page = doc[page_idx]
            page_rect = page.rect

            # 도장 위치 및 크기 계산
            stamp_rect = _calculate_stamp_rect(
                page_rect=page_rect,
                img_width=img_rect.width,
                img_height=img_rect.height,
                stamp_config=stamp_config,
            )

            # 이미지 삽입
            page.insert_image(
                stamp_rect,
                filename=stamp_config.image_path,
                overlay=True,  # 기존 내용 위에 겹침
            )

            logger.debug(
                f"도장 합성: 페이지 {page_idx + 1}, "
                f"위치=({stamp_rect.x0:.1f}, {stamp_rect.y0:.1f}), "
                f"크기=({stamp_rect.width:.1f}x{stamp_rect.height:.1f})"
            )

        # 출력 디렉토리 생성
        os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)

        doc.save(output_path)
    finally:
        doc.close()
        stamp_img.close()

    logger.info(
        f"도장 합성 완료: {os.path.basename(output_path)} "
        f"({len(page_indices)}페이지, 유형={stamp_config.type})"
    )
    return output_path


def render_preview(
    pdf_path: str,
    stamp_config: StampConfig,
    page_index: int = -1,
    dpi: int = 150,
) -> bytes:
    """
    도장 합성 미리보기를 PNG 바이트로 반환합니다.

    Args:
        pdf_path: PDF 파일 경로
        stamp_config: 도장 설정
        page_index: 미리볼 페이지 (-1이면 apply_to에 따라 자동 선택)
        dpi: 렌더링 해상도

    Returns:
        PNG 이미지 바이트 데이터
    """
    doc = fitz.open(pdf_path)
    try:
        # 미리볼 페이지 결정
        if page_index < 0:
            if stamp_config.apply_to == "first_page":
                page_index = 0
            elif stamp_config.apply_to == "last_page":
                page_index = len(doc) - 1
            else:
                page_index = 0  # all_pages인 경우 첫 페이지 표시

        page = doc[page_index]

        # 도장 이미지가 있으면 임시로 합성
        if stamp_config.image_path and os.path.exists(stamp_config.image_path):
            stamp_img = fitz.open(stamp_config.image_path)
            try:
                img_rect = stamp_img[0].rect

                stamp_rect = _calculate_stamp_rect(
                    page_rect=page.rect,
                    img_width=img_rect.width,
                    img_height=img_rect.height,
                    stamp_config=stamp_config,
                )

                page.insert_image(
                    stamp_rect,
                    filename=stamp_config.image_path,
                    overlay=True,
                )
            finally:
                stamp_img.close()

        # PNG로 렌더링
        zoom = dpi / 72.0
        matrix = fitz.Matrix(zoom, zoom)
        pix = page.get_pixmap(matrix=matrix)
        png_data = pix.tobytes("png")
    finally:
        doc.close()

    return png_data


def render_page_only(
    pdf_path: str,
    page_index: int = 0,
    dpi: int = 150,
) -> bytes:
    """
    도장 없이 PDF 페이지만 PNG로 렌더링합니다 (미리보기 배경용).

    Args:
        pdf_path: PDF 파일 경로
        page_index: 페이지 인덱스
        dpi: 렌더링 해상도

    Returns:
        PNG 이미지 바이트 데이터
    """
    doc = fitz.open(pdf_path)
    try:
        page = doc[page_index]
        zoom = dpi / 72.0
        matrix = fitz.Matrix(zoom, zoom)
        pix = page.get_pixmap(matrix=matrix)
        png_data = pix.tobytes("png")
    finally:
        doc.close()
    return png_data


def get_pdf_page_count(pdf_path: str) -> int:
    """PDF 페이지 수 반환"""
    doc = fitz.open(pdf_path)
    try:
        return len(doc)
    finally:
        doc.close()


def get_pdf_page_size(pdf_path: str, page_index: int = 0) -> tuple[float, float]:
    """PDF 페이지 크기를 (width, height) 포인트로 반환"""
    doc = fitz.open(pdf_path)
    try:
        page = doc[page_index]
        return (page.rect.width, page.rect.height)
    finally:
        doc.close()


def _get_target_pages(doc: fitz.Document, apply_to: str) -> list[int]:
    """적용 대상 페이지 인덱스 리스트 반환"""
    total = len(doc)
    if total == 0:
        return []

    if apply_to == "first_page":
        return [0]
    elif apply_to == "last_page":
        return [total - 1]
    elif apply_to == "all_pages":
        return list(range(total))
    else:
        # 기본값: 마지막 페이지
        return [total - 1]


def _calculate_stamp_rect(
    page_rect: fitz.Rect,
    img_width: float,
    img_height: float,
    stamp_config: StampConfig,
) -> fitz.Rect:
    """
    페이지 내에서 도장의 실제 위치(Rect)를 계산합니다.

    좌표 체계:
    - position_x_percent: 페이지 너비에서 도장 중심의 X 위치 (0%=좌, 100%=우)
    - position_y_percent: 페이지 높이에서 도장 중심의 Y 위치 (0%=상, 100%=하)
    - scale_percent: 도장 크기 배율 (100% = 원본)
    """
    page_w = page_rect.width
    page_h = page_rect.height

    # 크기 계산 (scale 적용)
    scale = stamp_config.scale_percent / 100.0
    stamp_w = img_width * scale
    stamp_h = img_height * scale

    # 페이지 크기 대비 비율 제한 (도장이 페이지보다 크지 않도록)
    max_ratio = 0.8
    if stamp_w > page_w * max_ratio:
        ratio = (page_w * max_ratio) / stamp_w
        stamp_w *= ratio
        stamp_h *= ratio
    if stamp_h > page_h * max_ratio:
        ratio = (page_h * max_ratio) / stamp_h
        stamp_w *= ratio
        stamp_h *= ratio

    # 좌표 계산 (중심점 기준)
    x_pct, y_pct = stamp_config.get_position()
    center_x = page_w * (x_pct / 100.0)
    center_y = page_h * (y_pct / 100.0)

    # Rect 생성 (좌상단, 우하단)
    x0 = center_x - stamp_w / 2
    y0 = center_y - stamp_h / 2
    x1 = center_x + stamp_w / 2
    y1 = center_y + stamp_h / 2

    # 페이지 경계 내 클램핑
    if x0 < 0:
        x1 -= x0
        x0 = 0
    if y0 < 0:
        y1 -= y0
        y0 = 0
    if x1 > page_w:
        x0 -= (x1 - page_w)
        x1 = page_w
    if y1 > page_h:
        y0 -= (y1 - page_h)
        y1 = page_h

    return fitz.Rect(x0, y0, x1, y1)


if __name__ == "__main__":
    print("=== MPSEP Stamp Engine 테스트 ===")
    print("(PyMuPDF 설치 확인)")

    import fitz
    print(f"PyMuPDF 버전: {fitz.version}")

    # 테스트용 PDF 생성
    test_pdf = "/tmp/mpsep_test.pdf"
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)  # A4
    page.insert_text((50, 50), "MPSEP Stamp Engine Test", fontsize=20)
    page.insert_text((50, 100), "이 문서는 도장 합성 테스트용입니다.", fontsize=14)
    doc.save(test_pdf)
    doc.close()
    print(f"테스트 PDF 생성: {test_pdf}")

    # 페이지 정보 확인
    count = get_pdf_page_count(test_pdf)
    size = get_pdf_page_size(test_pdf)
    print(f"페이지 수: {count}, 크기: {size}")

    # 페이지 렌더링 테스트
    png_data = render_page_only(test_pdf, dpi=72)
    print(f"페이지 렌더링: {len(png_data):,} bytes PNG")

    print("\n✅ Stamp Engine 구조 테스트 완료")
    print("(도장 이미지를 사용한 실제 합성 테스트는 Windows에서 진행)")
