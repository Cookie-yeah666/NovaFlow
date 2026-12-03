"""Install StudyForge's fail-closed test isolation in Python subprocesses."""

from __future__ import annotations

import os


if os.environ.get("STUDYFORGE_TEST_MODE") == "1":
    from app.test_isolation import IsolationGuard, install_process_guards

    install_process_guards(IsolationGuard.from_environment())
