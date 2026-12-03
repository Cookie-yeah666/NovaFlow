from __future__ import annotations

import logging
import subprocess
import sys
from typing import Any


CREATE_NO_WINDOW = 0x08000000


def run_hidden(args: Any, **kwargs: Any) -> subprocess.CompletedProcess:
    """Run a format conversion process without flashing a console window."""
    if sys.platform == "win32":
        kwargs["creationflags"] = int(kwargs.get("creationflags", 0)) | CREATE_NO_WINDOW
        if kwargs.get("startupinfo") is None:
            startup = subprocess.STARTUPINFO()
            startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            startup.wShowWindow = subprocess.SW_HIDE
            kwargs["startupinfo"] = startup
    completed = subprocess.run(args, **kwargs)
    if completed.returncode != 0:
        stderr = getattr(completed, "stderr", "") or ""
        logging.getLogger("studyforge.processes").warning(
            "hidden process failed code=%s args=%s stderr=%s",
            completed.returncode,
            PathLikeDisplay(args),
            str(stderr)[-4000:],
        )
    return completed


def PathLikeDisplay(value: Any) -> str:
    if isinstance(value, (list, tuple)):
        return " ".join(str(item) for item in value)
    return str(value)
