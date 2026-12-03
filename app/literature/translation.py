"""Durable, bounded background translation jobs for literature papers."""

from __future__ import annotations

import hashlib
import logging
import threading
import time
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime
from typing import Any

from app.literature.ai import (
    TRANSLATION_PROMPT_VERSION,
    LiteratureAI,
    chunk_translation_text,
    translation_quality_problems,
)
from app.literature.errors import (
    LiteratureAIConfigurationError,
    LiteratureAIInvalidResponseError,
    LiteratureAITimeoutError,
    LiteratureAIUnavailableError,
    LiteratureError,
    LiteratureTranslationChunkError,
    LiteratureTranslationJobConflictError,
    LiteratureTranslationQualityError,
)
from app.literature.store import LiteratureStore


TRANSLATION_MAX_WORKERS = 2
TRANSLATION_MAX_ACTIVE_JOBS = 4
TRANSLATION_MAX_ACTIVE_JOBS_PER_OWNER = 2
TRANSLATION_JOB_TIMEOUT_SECONDS = 12 * 60
TRANSLATION_CHUNK_MAX_ATTEMPTS = 2
TRANSLATION_POLL_RECOMMENDED_MS = 1_500
TRANSLATION_IDLE_WORKER_STOP_SECONDS = 30
logger = logging.getLogger(__name__)


class TranslationTaskManager:
    """One bounded executor with database-backed ownership and checkpoints."""

    def __init__(
        self,
        store: LiteratureStore,
        ai: LiteratureAI,
        *,
        max_workers: int = TRANSLATION_MAX_WORKERS,
        max_active_jobs: int = TRANSLATION_MAX_ACTIVE_JOBS,
        job_timeout_seconds: int = TRANSLATION_JOB_TIMEOUT_SECONDS,
        chunk_max_attempts: int = TRANSLATION_CHUNK_MAX_ATTEMPTS,
    ) -> None:
        self.store = store
        self.ai = ai
        self.max_active_jobs = max(1, max_active_jobs)
        self.job_timeout_seconds = job_timeout_seconds
        self.chunk_max_attempts = max(1, chunk_max_attempts)
        self.worker_id = f"worker-{uuid.uuid4().hex[:16]}"
        self._executor = ThreadPoolExecutor(
            max_workers=max(1, min(4, max_workers)),
            thread_name_prefix="literature-translation",
        )
        self._lock = threading.RLock()
        self._futures: dict[tuple[str, str], Future] = {}
        self._worker_started = False
        self._worker_lock = threading.Lock()
        self._heartbeat_stop = threading.Event()
        self._heartbeat_thread: threading.Thread | None = None
        self._idle_stop_timer: threading.Timer | None = None
        self._shutdown = False
        self._pending_ai: LiteratureAI | None = None

    def recover(self) -> None:
        self.store.prune_all_translation_jobs()
        for job in self.store.recover_translation_jobs():
            self.submit(job["owner_id"], job["job_id"])

    def _ensure_worker(self) -> None:
        with self._worker_lock:
            if self._idle_stop_timer is not None:
                self._idle_stop_timer.cancel()
                self._idle_stop_timer = None
            if self._worker_started:
                return
            self._heartbeat_stop.clear()
            self.store.register_translation_worker(self.worker_id)
            self._heartbeat_thread = threading.Thread(
                target=self._heartbeat_loop,
                name=f"literature-heartbeat-{self.worker_id[-6:]}",
                daemon=True,
            )
            self._heartbeat_thread.start()
            self._worker_started = True

    def _heartbeat_loop(self) -> None:
        while not self._heartbeat_stop.wait(10):
            if not self.store.path.exists():
                return
            try:
                self.store.heartbeat_translation_worker(self.worker_id)
                for job in self.store.recover_translation_jobs():
                    if job["status"] == "queued":
                        self.submit(job["owner_id"], job["job_id"])
            except Exception:
                logger.debug(
                    "Failed to update translation worker heartbeat",
                    exc_info=True,
                )

    def submit(self, owner_id: str, job_id: str) -> None:
        if self._shutdown:
            return
        self._ensure_worker()
        key = (owner_id, job_id)
        with self._lock:
            current = self._futures.get(key)
            if current is not None and not current.done():
                return
            if len(self._futures) >= self.max_active_jobs:
                return
            future = self._executor.submit(self._run, owner_id, job_id)
            self._futures[key] = future
            future.add_done_callback(
                lambda _future, job_key=key: self._forget(job_key)
            )

    def _forget(self, key: tuple[str, str]) -> None:
        with self._lock:
            self._futures.pop(key, None)
            if not self._futures and self._pending_ai is not None:
                self.ai = self._pending_ai
                self._pending_ai = None
        self._dispatch_queued()
        with self._lock:
            idle = not self._futures
        if idle:
            self._schedule_idle_worker_stop()

    def _schedule_idle_worker_stop(self) -> None:
        with self._worker_lock:
            if self._shutdown or self._idle_stop_timer is not None:
                return
            timer = threading.Timer(
                TRANSLATION_IDLE_WORKER_STOP_SECONDS,
                self._stop_idle_worker,
            )
            timer.daemon = True
            self._idle_stop_timer = timer
            timer.start()

    def _stop_idle_worker(self) -> None:
        with self._worker_lock:
            self._idle_stop_timer = None
            with self._lock:
                if self._futures or self._shutdown:
                    return
            if not self._worker_started:
                return
            self._heartbeat_stop.set()
            self._worker_started = False
            self._heartbeat_thread = None
        try:
            self.store.unregister_translation_worker(self.worker_id)
        except Exception:
            logger.exception("Failed to retire idle translation worker")

    def _dispatch_queued(self) -> None:
        if self._shutdown:
            return
        for job in self.store.list_recoverable_translation_jobs():
            if job["status"] != "queued":
                continue
            with self._lock:
                if len(self._futures) >= self.max_active_jobs:
                    return
                key = (job["owner_id"], job["job_id"])
                if key in self._futures:
                    continue
            self.submit(job["owner_id"], job["job_id"])

    @staticmethod
    def _chunk_fingerprint(
        job: dict[str, Any],
        *,
        index: int,
        chunk: str,
        provider: str,
        model_name: str,
    ) -> str:
        payload = "\0".join(
            [
                job["source_sha256"],
                job["scope"],
                job["target_language"],
                str(index),
                hashlib.sha256(chunk.encode("utf-8")).hexdigest(),
                provider,
                model_name,
                TRANSLATION_PROMPT_VERSION,
            ]
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def _reusable_chunks(
        self,
        job: dict[str, Any],
        chunks: list[str],
        *,
        provider_name: str,
        model_name: str,
    ) -> dict[int, str]:
        existing = job.get("translated_chunks", {})
        if not isinstance(existing, dict) or not existing:
            return {}
        reusable: dict[int, str] = {}
        for index, chunk in enumerate(chunks):
            saved = existing.get(str(index))
            if not isinstance(saved, dict):
                continue
            text = saved.get("text")
            fingerprint = saved.get("fingerprint")
            chunk_sha256 = saved.get("chunk_sha256")
            expected_fingerprint = self._chunk_fingerprint(
                job,
                index=index,
                chunk=chunk,
                provider=provider_name,
                model_name=model_name,
            )
            expected_chunk_hash = hashlib.sha256(chunk.encode("utf-8")).hexdigest()
            if (
                isinstance(text, str)
                and text.strip()
                and fingerprint == expected_fingerprint
                and chunk_sha256 == expected_chunk_hash
            ):
                reusable[index] = text
        return reusable if len(reusable) == len(existing) else {}

    def _translate_chunk_with_retry(
        self,
        owner_id: str,
        job: dict[str, Any],
        *,
        index: int,
        total: int,
        chunk: str,
        deadline: float,
    ) -> str:
        last_error: BaseException | None = None
        for attempt in range(1, self.chunk_max_attempts + 1):
            current = self.store.get_translation_job(
                owner_id,
                job_id=job["job_id"],
            )
            if current is None:
                raise LiteratureTranslationJobConflictError("翻译任务不存在")
            if current["status"] != "running":
                raise LiteratureTranslationJobConflictError(
                    f"翻译任务已进入 {current['status']} 状态"
                )
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise LiteratureAITimeoutError("整篇翻译任务已超过总时限")
            try:
                return self.ai.translate_chunk(
                    owner_id,
                    chunk=chunk,
                    target_language=job["target_language"],
                    scope=job["scope"],
                    timeout_seconds=min(120, max(1, remaining)),
                )
            except (
                LiteratureAITimeoutError,
                LiteratureAIUnavailableError,
                LiteratureAIInvalidResponseError,
                LiteratureTranslationQualityError,
                TimeoutError,
            ) as exc:
                last_error = exc
                if attempt >= self.chunk_max_attempts:
                    break
                time.sleep(min(1.5, 0.25 * attempt))
            except LiteratureAIConfigurationError:
                raise
        error_code = getattr(
            last_error,
            "code",
            "literature_translation_chunk_failed",
        )
        raise LiteratureTranslationChunkError(
            f"第 {index + 1}/{total} 个分段在 "
            f"{self.chunk_max_attempts} 次尝试后失败；"
            f"原因：{error_code}",
            detail={
                "chunk_index": index,
                "chunk_number": index + 1,
                "total_chunks": total,
                "attempts": self.chunk_max_attempts,
                "cause_code": error_code,
            },
        ) from last_error

    def _run(self, owner_id: str, job_id: str) -> None:
        job = self.store.claim_translation_job(
            owner_id,
            job_id,
            worker_id=self.worker_id,
        )
        if job is None:
            return
        deadline = time.monotonic() + self.job_timeout_seconds
        provider_name = self.ai.provider_name
        model_name = self.ai.model_name
        try:
            chunks = chunk_translation_text(job["source_text"])
            if not chunks:
                raise LiteratureTranslationQualityError(
                    detail={"problems": ["translation_source_empty"]}
                )
            completed = self._reusable_chunks(
                job,
                chunks,
                provider_name=provider_name,
                model_name=model_name,
            )
            if job.get("translated_chunks") and not completed:
                self.store.reset_translation_job_chunks(owner_id, job_id)
            self.store.update_translation_job(
                owner_id,
                job_id,
                status="running",
                progress=min(95, round(len(completed) / len(chunks) * 95)),
                chunk_count=len(chunks),
            )
            for index, chunk in enumerate(chunks):
                self.store.heartbeat_translation_worker(self.worker_id)
                if index in completed:
                    continue
                translated = self._translate_chunk_with_retry(
                    owner_id,
                    job,
                    index=index,
                    total=len(chunks),
                    chunk=chunk,
                    deadline=deadline,
                )
                chunk_sha256 = hashlib.sha256(chunk.encode("utf-8")).hexdigest()
                fingerprint = self._chunk_fingerprint(
                    job,
                    index=index,
                    chunk=chunk,
                    provider=provider_name,
                    model_name=model_name,
                )
                completed[index] = translated
                self.store.save_translation_job_chunk(
                    owner_id,
                    job_id,
                    chunk_index=index,
                    chunk_count=len(chunks),
                    translated_text=translated,
                    fingerprint=fingerprint,
                    chunk_sha256=chunk_sha256,
                    worker_id=self.worker_id,
                )

            translated_text = "\n\n".join(
                completed[index] for index in range(len(chunks))
            )
            problems = translation_quality_problems(
                job["source_text"],
                translated_text,
            )
            if problems:
                raise LiteratureTranslationQualityError(
                    detail={"problems": problems},
                )
            self.store.complete_translation_job(
                owner_id,
                job_id,
                worker_id=self.worker_id,
                translated_text=translated_text,
                chunk_count=len(chunks),
                provider=provider_name,
                model_name=model_name,
            )
        except BaseException as exc:
            if isinstance(exc, (KeyboardInterrupt, SystemExit)):
                raise
            current = self.store.get_translation_job(owner_id, job_id=job_id)
            if current is None or current["status"] in {
                "completed",
                "cancelled",
                "failed",
            }:
                return
            error_code = getattr(exc, "code", "translation_failed")
            error_message = getattr(exc, "message", None) or str(exc)
            try:
                if error_code == "literature_translation_quality_failed":
                    self.store.reset_translation_job_chunks(owner_id, job_id)
                self.store.update_translation_job(
                    owner_id,
                    job_id,
                    status="failed",
                    error_code=error_code,
                    error_message=error_message,
                )
            except LiteratureTranslationJobConflictError:
                logger.info("Translation job %s changed state while failing", job_id)
            except Exception:
                logger.exception(
                    "Failed to persist terminal translation job error: %s",
                    job_id,
                )

    def expire_timed_out(self, job: dict[str, Any]) -> dict[str, Any]:
        if job.get("status") != "running" or not job.get("started_at"):
            return job
        try:
            started = datetime.fromisoformat(job["started_at"])
            age = (datetime.now(started.tzinfo) - started).total_seconds()
        except (TypeError, ValueError):
            return job
        if age <= self.job_timeout_seconds:
            return job
        try:
            return self.store.update_translation_job(
                job["owner_id"],
                job["job_id"],
                status="failed",
                error_code="literature_translation_timeout",
                error_message="翻译任务超过整篇总时限，可从已完成分段重试",
            )
        except LiteratureTranslationJobConflictError:
            current = self.store.get_translation_job(
                job["owner_id"],
                job_id=job["job_id"],
            )
            return current or job

    def replace_ai(self, ai: LiteratureAI) -> bool:
        with self._lock:
            active = [
                future
                for future in self._futures.values()
                if not future.done()
            ]
            if active:
                self._pending_ai = ai
                return False
            self.ai = ai
            self._pending_ai = None
            return True

    def shutdown(self, *, wait: bool = False) -> None:
        self._shutdown = True
        self._heartbeat_stop.set()
        if self._idle_stop_timer is not None:
            self._idle_stop_timer.cancel()
            self._idle_stop_timer = None
        self._executor.shutdown(wait=wait, cancel_futures=True)
        if self._worker_started:
            try:
                self.store.unregister_translation_worker(self.worker_id)
            except Exception:
                logger.exception("Failed to unregister translation worker")
