from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

import pytest


_TEST_DATA = Path(tempfile.mkdtemp(prefix="studyforge-tests-"))
_PROJECT_ROOT = Path(__file__).resolve().parents[1]
_ARTIFACT_ROOT = _PROJECT_ROOT / ".test-artifacts"
_PYTHON_PATH = os.pathsep.join(
    value
    for value in (
        str(_PROJECT_ROOT),
        os.environ.get("PYTHONPATH", ""),
    )
    if value
)
os.environ["PYTHONPATH"] = _PYTHON_PATH
os.environ["STUDYFORGE_DATA_DIR"] = str(_TEST_DATA)
os.environ["STUDYFORGE_ENVIRONMENT"] = "development"
os.environ["STUDYFORGE_CLOUD_AUTH_CONTROL_DB"] = str(
    _TEST_DATA / "control" / "auth_control.db"
)
os.environ["STUDYFORGE_RUNTIME_INSTALL_DIR"] = str(_TEST_DATA / "runtime")
os.environ["STUDYFORGE_LOCAL_DEMO_STUDENT_ID"] = "2527405091"
os.environ["STUDYFORGE_LOCAL_DEMO_PASSWORD"] = "740591"
os.environ["STUDYFORGE_LOCAL_DEMO_DISPLAY_NAME"] = "陈昱麒"
os.environ["STUDYFORGE_TEST_MODE"] = "1"
os.environ["STUDYFORGE_TEST_ROOT"] = os.pathsep.join(
    [
        str(Path(tempfile.gettempdir()).resolve()),
        str(_ARTIFACT_ROOT.resolve()),
    ]
)
os.environ["STUDYFORGE_FORMAL_DATA_ROOT"] = str(
    (_PROJECT_ROOT / "studyforge_data").resolve()
)

from app.test_isolation import IsolationGuard, install_process_guards

install_process_guards(IsolationGuard.from_environment())


@pytest.fixture(scope="session", autouse=True)
def isolated_test_data():
    yield
    from app.config import reset_settings_cache
    from app.deps import reset_container

    reset_container()
    reset_settings_cache()
    shutil.rmtree(_TEST_DATA, ignore_errors=True)
