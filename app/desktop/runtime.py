from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import secrets
import socket
from dataclasses import dataclass
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path


@dataclass(frozen=True)
class RuntimeLaunchConfig:
    host: str
    port: int
    token: str
    data_dir: Path
    handshake_path: Path

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}"

    @classmethod
    def allocate(cls, data_dir: Path) -> "RuntimeLaunchConfig":
        root = Path(data_dir).resolve()
        runtime_root = root / "runtime"
        runtime_root.mkdir(parents=True, exist_ok=True)
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.bind(("127.0.0.1", 0))
            port = int(probe.getsockname()[1])
        return cls(
            host="127.0.0.1",
            port=port,
            token=secrets.token_urlsafe(48),
            data_dir=root,
            handshake_path=runtime_root / "handshake.json",
        )

    @classmethod
    def create(cls, data_dir: Path) -> "RuntimeLaunchConfig":
        """Allocate and write a handshake for isolated tests and tooling."""
        config = cls.allocate(data_dir)
        config.write_handshake()
        return config

    def write_handshake(self) -> None:
        payload = {
            "pid": os.getpid(),
            "port": self.port,
            "token": self.token,
            "url": self.url,
            "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        temporary = self.handshake_path.with_suffix(".tmp")
        descriptor = os.open(
            temporary,
            os.O_WRONLY | os.O_CREAT | os.O_TRUNC,
            0o600,
        )
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, ensure_ascii=False, indent=2)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(temporary, 0o600)
            temporary.replace(self.handshake_path)
        finally:
            temporary.unlink(missing_ok=True)

    def cleanup(self) -> None:
        self.handshake_path.unlink(missing_ok=True)


def _configure_logging(data_dir: Path) -> Path:
    log_dir = data_dir / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / "runtime.log"
    handler = RotatingFileHandler(
        log_path,
        maxBytes=2 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    handler.setFormatter(
        logging.Formatter(
            "%(asctime)s %(levelname)s %(name)s %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
    )
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    for existing in list(root.handlers):
        root.removeHandler(existing)
        existing.close()
    root.addHandler(handler)
    return log_path


async def _serve_until_stopped(config: RuntimeLaunchConfig, log_path: Path) -> None:
    import uvicorn
    from app.main import create_app

    server = uvicorn.Server(
        uvicorn.Config(
            create_app(),
            host=config.host,
            port=config.port,
            log_level="info",
            log_config=None,
            access_log=False,
        )
    )
    serving = asyncio.create_task(server.serve())
    while not server.started:
        if serving.done():
            await serving
            raise RuntimeError("local runtime stopped before it started listening")
        await asyncio.sleep(0.02)
    config.write_handshake()
    logging.getLogger("studyforge.desktop.runtime").info(
        "runtime listening url=%s handshake=%s log=%s",
        config.url,
        config.handshake_path,
        log_path,
    )
    try:
        await serving
    finally:
        config.cleanup()
        logging.getLogger("studyforge.desktop.runtime").info("runtime stopped")


def run_local_runtime(config: RuntimeLaunchConfig) -> None:
    log_path = _configure_logging(config.data_dir)
    logging.getLogger("studyforge.desktop.runtime").info(
        "runtime process starting pid=%s port=%s token=generated",
        os.getpid(),
        config.port,
    )
    os.environ["STUDYFORGE_RUNTIME_ROLE"] = "desktop-local"
    os.environ["STUDYFORGE_RUNTIME_TOKEN"] = config.token
    os.environ["STUDYFORGE_DATA_DIR"] = str(config.data_dir)
    from app.config import reset_settings_cache
    from app.deps import reset_container

    reset_container()
    reset_settings_cache()
    try:
        asyncio.run(_serve_until_stopped(config, log_path))
    except Exception:
        logging.getLogger("studyforge.desktop.runtime").exception(
            "runtime process failed"
        )
        raise


def main() -> None:
    parser = argparse.ArgumentParser(description="NovaFlow Desktop local runtime")
    parser.add_argument("--data-dir", default="")
    args = parser.parse_args()
    data_dir = Path(args.data_dir or Path.cwd() / "studyforge_data")
    config = RuntimeLaunchConfig.allocate(data_dir)
    run_local_runtime(config)


if __name__ == "__main__":
    main()
