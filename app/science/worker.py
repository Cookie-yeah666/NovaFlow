from __future__ import annotations

import argparse
import threading
import time
import uuid
from typing import Any

from app.science.process_control import run_registered_process
from app.science.service import ScienceService


def run_claimed_job(
    service: ScienceService,
    job: dict[str, Any],
    *,
    timeout_seconds: int | None = None,
    runner_command: list[str] | None = None,
) -> dict[str, Any]:
    """Execute one registered method in a killable process and settle its state."""
    owner_id = str(job["owner_id"])
    worker_id = str(job["worker_id"])
    version = service.store.get_version(job["dataset_version_id"], owner_id)
    if version is None:
        return service.store.fail_job(
            job_id=job["id"],
            owner_id=owner_id,
            worker_id=worker_id,
            error="任务引用的数据版本不存在",
        ) or {"status": "failed"}
    payload = {
        "storage_path": version["storage_path"],
        "method_id": job["method_id"],
        "parameters": job.get("parameters") or {},
        "units": version.get("units") or job.get("units") or {},
    }
    started = time.monotonic()
    timeout_limit = max(
        1,
        int(
            timeout_seconds
            if timeout_seconds is not None
            else job.get("timeout_seconds")
            or service.settings.science_job_timeout_seconds
        ),
    )

    def heartbeat() -> bool:
        elapsed = time.monotonic() - started
        return service.store.renew_job_lease(
            job_id=job["id"],
            owner_id=owner_id,
            worker_id=worker_id,
            lease_seconds=service.settings.science_worker_lease_seconds,
            progress=min(90, max(2, int(10 + 70 * elapsed / timeout_limit))),
        )

    def cancel_requested() -> bool:
        current = service.store.get_job(job["id"], owner_id)
        return bool(current and current.get("cancel_requested"))

    outcome = run_registered_process(
        payload,
        timeout_seconds=timeout_limit,
        heartbeat_seconds=service.settings.science_worker_heartbeat_seconds,
        heartbeat=heartbeat,
        cancel_requested=cancel_requested,
        grace_seconds=service.settings.science_process_grace_seconds,
        temp_root=service.settings.science_root / "tmp",
        runner_command=runner_command,
        memory_limit_mb=service.settings.science_process_memory_mb,
        cpu_seconds=service.settings.science_process_cpu_seconds,
    )
    log_text = "\n".join(
        [
            f"method={job['method_id']}@{job['method_version']}",
            f"dataset_version={job['dataset_version_id']}",
            f"process_pid={outcome.get('pid')}",
            f"elapsed_seconds={outcome.get('elapsed_seconds')}",
            f"worker_id={worker_id}",
            f"runner_log={outcome.get('log') or ''}",
            f"runner_stderr={outcome.get('process_log') or ''}",
        ]
    )
    status = outcome.get("status")
    if status == "succeeded":
        results = dict(outcome.get("results") or {})
        explanation = service._local_explanation(results)
        finished = service.store.finish_job(
            job_id=job["id"],
            owner_id=owner_id,
            worker_id=worker_id,
            results=results,
            log_text=log_text,
            explanation=explanation,
        )
        service.refresh_completeness(job["project_id"], owner_id)
        return finished or {}
    if status == "timed_out":
        return service.store.timeout_job(
            job_id=job["id"],
            owner_id=owner_id,
            worker_id=worker_id,
            message=str(outcome.get("error") or "计算超时"),
        ) or outcome
    if status == "cancelled":
        return service.store.cancel_job_now(
            job_id=job["id"],
            owner_id=owner_id,
            worker_id=worker_id,
            message=str(outcome.get("error") or "用户取消计算"),
        ) or outcome
    return service.store.fail_job(
        job_id=job["id"],
        owner_id=owner_id,
        worker_id=worker_id,
        error=str(outcome.get("error") or "科学计算失败"),
        log_text=log_text,
    ) or outcome


def enqueue_inline(service: ScienceService, job: dict[str, Any]) -> None:
    if job.get("duplicate"):
        return
    worker_id = f"science-inline-{uuid.uuid4().hex[:8]}"
    claimed = service.store.claim_job_by_id(
        job["id"],
        worker_id,
        service.settings.science_worker_lease_seconds,
    )
    if claimed is None:
        return
    thread = threading.Thread(
        target=run_claimed_job,
        args=(service, claimed),
        kwargs={"timeout_seconds": claimed.get("timeout_seconds")},
        name=f"science-monitor-{job['id']}",
        daemon=True,
    )
    thread.start()


def enqueue_profile_inline(
    service: ScienceService, job: dict[str, Any]
) -> None:
    def target() -> None:
        try:
            service.execute_profile_job(job)
        except Exception as exc:  # noqa: BLE001
            service.store.fail_profile_job(
                job["id"], job["owner_id"], str(exc)
            )

    threading.Thread(
        target=target,
        name=f"science-profile-{job['id']}",
        daemon=True,
    ).start()


class ScienceWorker:
    def __init__(self, service: ScienceService, worker_id: str | None = None) -> None:
        self.service = service
        self.worker_id = worker_id or f"science-worker-{uuid.uuid4().hex[:8]}"
        self._stop = threading.Event()

    def run_once(self) -> bool:
        self.service.store.recover_expired_jobs()
        profile_job = self.service.store.claim_profile_job(self.worker_id)
        if profile_job is not None:
            try:
                self.service.execute_profile_job(profile_job)
            except Exception as exc:  # noqa: BLE001
                self.service.store.fail_profile_job(
                    profile_job["id"],
                    profile_job["owner_id"],
                    str(exc),
                )
            return True
        job = self.service.store.claim_job(
            self.worker_id,
            self.service.settings.science_worker_lease_seconds,
        )
        if job is None:
            return False
        run_claimed_job(
            self.service,
            job,
            timeout_seconds=int(job.get("timeout_seconds") or 0),
        )
        return True

    def run_forever(self) -> None:
        while not self._stop.is_set():
            worked = self.run_once()
            if not worked:
                self._stop.wait(self.service.settings.science_worker_poll_seconds)

    def stop(self) -> None:
        self._stop.set()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="NovaFlow registered-method science worker"
    )
    parser.add_argument("--once", action="store_true", help="process at most one job")
    parser.add_argument("--worker-id", default="")
    args = parser.parse_args()
    from app.deps import get_container

    container = get_container()
    worker = ScienceWorker(container.science, args.worker_id or None)
    if args.once:
        worked = worker.run_once()
        print("processed=1" if worked else "processed=0")
        return
    print(f"{worker.worker_id} polling")
    worker.run_forever()


if __name__ == "__main__":
    main()
