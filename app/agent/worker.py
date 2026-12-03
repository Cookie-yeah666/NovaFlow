from __future__ import annotations

import argparse
import os
import socket
import threading
import time
import uuid
from typing import Any

from app.agent.store import AgentStore
from app.deps import get_container


class TaskHeartbeat:
    def __init__(
        self,
        *,
        store: AgentStore,
        runtime: Any,
        task_id: str,
        owner_id: str,
        worker_id: str,
        lease_seconds: int,
    ) -> None:
        self.store = store
        self.runtime = runtime
        self.task_id = task_id
        self.owner_id = owner_id
        self.worker_id = worker_id
        self.lease_seconds = lease_seconds
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout=2)

    def _run(self) -> None:
        interval = max(1.0, min(2.0, self.lease_seconds / 3))
        while not self._stop.wait(interval):
            self.store.worker_heartbeat(self.worker_id)
            task = self.store.heartbeat_task(
                self.task_id,
                self.owner_id,
                self.worker_id,
                lease_seconds=self.lease_seconds,
            )
            if task is None:
                return
            if task["status"] in {"paused", "cancelled"} or task["cancel_requested"]:
                self.runtime.interrupt(self.task_id)
                return


class AgentWorker:
    def __init__(
        self,
        *,
        worker_id: str | None = None,
        poll_seconds: float | None = None,
        lease_seconds: int | None = None,
    ) -> None:
        self.container = get_container()
        self.store = self.container.agent_store
        self.runtime = self.container.agent_runtime
        self.settings = self.container.settings
        self.worker_id = worker_id or (
            f"worker-{socket.gethostname()}-{os.getpid()}-{uuid.uuid4().hex[:6]}"
        )
        self.poll_seconds = poll_seconds or self.settings.agent_worker_poll_seconds
        self.lease_seconds = lease_seconds or self.settings.agent_worker_lease_seconds

    def run_once(self) -> bool:
        self.store.recover_expired_leases()
        task = self.store.claim_next_task(
            self.worker_id,
            lease_seconds=self.lease_seconds,
        )
        if task is None:
            return False
        heartbeat = TaskHeartbeat(
            store=self.store,
            runtime=self.runtime,
            task_id=task["id"],
            owner_id=task["owner_id"],
            worker_id=self.worker_id,
            lease_seconds=self.lease_seconds,
        )
        heartbeat.start()
        self.runtime.clear_interrupt(task["id"])
        try:
            self.runtime.execute_claimed(task["id"], task["owner_id"])
        finally:
            heartbeat.stop()
            self.store.release_task(task["id"], task["owner_id"], self.worker_id)
        return True

    def run_forever(self) -> None:
        self.store.register_worker(self.worker_id)
        try:
            while True:
                self.store.worker_heartbeat(self.worker_id)
                if not self.run_once():
                    time.sleep(max(0.2, self.poll_seconds))
        finally:
            self.store.unregister_worker(self.worker_id)


def main() -> None:
    parser = argparse.ArgumentParser(description="NovaFlow Coding Agent Worker")
    parser.add_argument("--worker-id", default="")
    parser.add_argument("--poll-seconds", type=float, default=0.0)
    parser.add_argument("--lease-seconds", type=int, default=0)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    worker = AgentWorker(
        worker_id=args.worker_id or None,
        poll_seconds=args.poll_seconds or None,
        lease_seconds=args.lease_seconds or None,
    )
    if args.once:
        worker.store.register_worker(worker.worker_id)
        try:
            worker.run_once()
        finally:
            worker.store.unregister_worker(worker.worker_id)
    else:
        worker.run_forever()


if __name__ == "__main__":
    main()
