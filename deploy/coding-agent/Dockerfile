FROM python:3.12-slim

RUN useradd --create-home --uid 10001 sandbox \
    && mkdir -p /workspace \
    && chown -R sandbox:sandbox /workspace

RUN python -m pip install --no-cache-dir pytest

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

USER sandbox
WORKDIR /workspace

CMD ["python", "-c", "print('StudyForge Coding Agent sandbox ready')"]
