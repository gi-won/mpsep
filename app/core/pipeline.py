from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Optional
import os
import shutil

from app.core.mail_fetcher import fetch_pdf_attachments, download_attachments
from app.core.notifier import notify_failure, notify_info, notify_success
from app.core.printer import print_pdf
from app.core.stamp_engine import apply_stamp
from app.models.config import AppConfig
from app.models.history import HistoryItem
from app.models.profile import Profile
from app.utils.file_utils import generate_pdf_filename, resolve_duplicate
from app.utils.logger import get_logger

logger = get_logger("MPSEP.pipeline")

STEPS = ("fetch", "download", "stamp", "save", "print")

STEP_DEPENDENCIES: dict[str, set[str]] = {
    "download": set(),
    "stamp": {"download"},
    "save": {"download"},
    "print": {"download"},
}


@dataclass
class StepEvent:
    profile_id: str
    profile_name: str
    filename: str
    step: str
    status: str
    message: str = ""


@dataclass
class RunSummary:
    profile_id: str
    profile_name: str
    checked_mails: int = 0
    found_attachments: int = 0
    success_count: int = 0
    failed_count: int = 0
    errors: list[str] = field(default_factory=list)


class PipelineRunner:
    """메일 수신부터 PDF 인쇄/알림까지 한 프로필 전체 실행."""

    def __init__(self, config: AppConfig):
        self.config = config

    def run_profile(
        self,
        profile: Profile,
        on_step: Optional[Callable[[StepEvent], None]] = None,
        ignore_time_filter: bool = False,
    ) -> RunSummary:
        summary = RunSummary(profile_id=profile.id, profile_name=profile.name)

        def emit(filename: str, step: str, status: str, message: str = "") -> None:
            if on_step:
                on_step(
                    StepEvent(
                        profile_id=profile.id,
                        profile_name=profile.name,
                        filename=filename,
                        step=step,
                        status=status,
                        message=message,
                    )
                )

        logger.info("프로필 실행 시작: %s (%s)", profile.name, profile.id)
        emit("", "fetch", "started", "메일 검색 시작")

        enabled_steps = self._validate_processing_steps(profile)
        if enabled_steps is None:
            message = "자동화 순서가 유효하지 않습니다. 프로필에서 실행 순서를 다시 저장하세요."
            summary.errors.append(message)
            summary.failed_count += 1
            emit("", "fetch", "failed", message)
            notify_failure("자동화 순서", message, profile.paths.output_folder)
            return summary
        if not enabled_steps:
            message = "활성화된 자동화 단계가 없습니다. 프로필에서 최소 1개 단계를 켜세요."
            summary.errors.append(message)
            summary.failed_count += 1
            emit("", "fetch", "failed", message)
            notify_failure("자동화 순서", message, profile.paths.output_folder)
            return summary

        fetch_result = fetch_pdf_attachments(profile, ignore_time_filter=ignore_time_filter)
        summary.checked_mails = fetch_result.total_mails_checked
        if fetch_result.errors:
            summary.errors.extend(fetch_result.errors)
            # 첨부파일이 하나도 없으면 조기 종료, 있으면 부분 성공으로 계속 진행
            if not fetch_result.attachments:
                summary.failed_count += 1
                first_error = fetch_result.errors[0]
                emit("", "fetch", "failed", first_error)
                notify_failure("메일 검색", first_error, profile.paths.output_folder)
                self.config.save()
                return summary
            logger.warning("메일 검색 중 일부 오류 발생, 성공 건은 계속 처리: %s", fetch_result.errors)
        emit("", "fetch", "done", f"{len(fetch_result.attachments)}개 첨부 발견")

        pending = [a for a in fetch_result.attachments if not self.config.is_processed(a.message_id)]
        summary.found_attachments = len(pending)

        if not pending:
            item = HistoryItem.create(profile.id, profile.name, "새 문서 없음")
            item.mark_step("fetch")
            item.mark_success("")
            self.config.history.add(item)
            self.config.save()
            notify_info("MPSEP", f"{profile.name}: 처리할 새 PDF가 없습니다.")
            return summary

        for attachment in pending:
            item = HistoryItem.create(profile.id, profile.name, attachment.filename)
            item.mark_step("fetch")
            filename = attachment.filename
            downloaded_path = ""
            stamped_path = ""
            saved_output_path = ""
            last_step = "fetch"

            if profile.paths.output_folder:
                os.makedirs(profile.paths.output_folder, exist_ok=True)

            try:
                for step in enabled_steps:
                    last_step = step
                    if step == "download":
                        emit(filename, "download", "started", "PDF 저장")
                        paths = download_attachments(
                            [attachment],
                            profile.paths.download_folder,
                            use_filename_template=profile.paths.use_download_filename_template,
                            filename_template=profile.paths.download_filename_template,
                        )
                        if not paths:
                            raise RuntimeError("다운로드 실패: 저장된 파일이 없습니다.")
                        downloaded_path = paths[0]
                        filename = os.path.basename(downloaded_path)
                        item.filename = filename
                        item.mark_step("download")
                        emit(filename, "download", "done", downloaded_path)
                    elif step == "stamp":
                        if not downloaded_path:
                            raise RuntimeError("도장 합성 전 PDF 저장 단계가 필요합니다.")
                        emit(filename, "stamp", "started", "도장/도장방 합성")
                        output_name = self._build_output_filename(profile, attachment, downloaded_path)
                        output_filename = resolve_duplicate(
                            profile.paths.output_folder,
                            output_name,
                        )
                        output_path = os.path.join(profile.paths.output_folder, output_filename)
                        stamped_path = apply_stamp(
                            pdf_path=downloaded_path,
                            output_path=output_path,
                            stamp_config=profile.stamp,
                        )
                        item.mark_step("stamp")
                        emit(filename, "stamp", "done", "도장 적용 완료")
                    elif step == "save":
                        emit(filename, "save", "started", "파일 저장 중")
                        if stamped_path:
                            saved_output_path = stamped_path
                        else:
                            output_name = self._build_output_filename(profile, attachment, downloaded_path)
                            output_filename = resolve_duplicate(
                                profile.paths.output_folder,
                                output_name,
                            )
                            output_path = os.path.join(profile.paths.output_folder, output_filename)
                            shutil.copy2(downloaded_path, output_path)
                            saved_output_path = output_path
                        item.mark_step("save")
                        emit(filename, "save", "done", saved_output_path)
                    elif step == "print":
                        print_source = saved_output_path or stamped_path or downloaded_path
                        if not print_source:
                            raise RuntimeError("인쇄 전 PDF 저장 단계가 필요합니다.")
                        emit(filename, "print", "started", "인쇄 중")
                        ok, message = print_pdf(print_source, profile.print_config)
                        if not ok:
                            raise RuntimeError(message)
                        item.mark_step("print")
                        emit(filename, "print", "done", message)

                final_output = saved_output_path or stamped_path or downloaded_path
                item.mark_success(final_output)
                self.config.mark_processed(attachment.message_id)
                notify_success(os.path.basename(final_output), profile.paths.output_folder)
                summary.success_count += 1
            except Exception as exc:
                error_msg = str(exc)
                item.mark_failed(error_msg)
                summary.failed_count += 1
                summary.errors.append(f"{filename}: {error_msg}")
                notify_failure(filename, error_msg, profile.paths.output_folder)
                emit(filename, last_step, "failed", error_msg)
                logger.exception("파일 처리 실패: %s", filename)

            self.config.history.add(item)

        self.config.save()
        logger.info(
            "프로필 실행 종료: %s, 성공=%d, 실패=%d",
            profile.name,
            summary.success_count,
            summary.failed_count,
        )
        return summary

    def run_active_profiles(
        self,
        on_step: Optional[Callable[[StepEvent], None]] = None,
    ) -> list[RunSummary]:
        summaries: list[RunSummary] = []
        for profile in self.config.get_active_profiles():
            summaries.append(self.run_profile(profile, on_step=on_step))
        return summaries

    def _validate_processing_steps(self, profile: Profile) -> list[str] | None:
        steps = list(profile.processing_steps)
        if len(steps) != 4 or len(set(steps)) != 4:
            return None
        enabled_set = set(profile.enabled_processing_steps)
        if len(enabled_set) != len(profile.enabled_processing_steps):
            return None
        for step in enabled_set:
            if step not in STEP_DEPENDENCIES:
                return None

        enabled_steps = [step for step in steps if step in enabled_set]

        completed: set[str] = set()
        for step in enabled_steps:
            if step not in STEP_DEPENDENCIES:
                return None
            required_enabled_dependencies = STEP_DEPENDENCIES[step].intersection(enabled_set)
            if not required_enabled_dependencies.issubset(completed):
                return None
            completed.add(step)
        return enabled_steps

    def _build_output_filename(
        self,
        profile: Profile,
        attachment,
        downloaded_path: str,
    ) -> str:
        if not profile.paths.use_output_filename_template:
            return os.path.basename(downloaded_path)
        return generate_pdf_filename(
            subject=attachment.subject,
            original_filename=attachment.filename,
            date=attachment.date,
            template=profile.paths.output_filename_template,
        )
