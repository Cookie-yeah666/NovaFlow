"""NovaFlow application package."""

from app.test_isolation import IsolationGuard, install_process_guards

install_process_guards(IsolationGuard.from_environment())

