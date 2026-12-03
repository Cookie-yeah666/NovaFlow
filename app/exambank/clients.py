"""C2/C3 解析与导出适配门面。

cyq 不直接接 PDF/DOCX/OCR；这里只冻结 jyj 需要实现的协议和 fake，
让后端测试先跑起来。真实实现接入时替换 ``UnavailableDocumentParser``。
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from app.exambank.models import DocumentRef, Job


@runtime_checkable
class DocumentParserClient(Protocol):
    """文档解析客户端协议；所有方法异步化由 job_id 承载。"""

    def submit(self, filename: str, content: bytes) -> Job:
        """提交解析任务。"""
        ...

    def get(self, job_id: str) -> Job:
        """查询任务。"""
        ...


@dataclass
class FakeDocumentParser:
    """测试用同步假实现；不解析真实文件，只返回可定位的假 chunk。"""

    def submit(self, filename: str, content: bytes) -> Job:
        job_id = f"job-{uuid.uuid4().hex[:10]}"
        return Job(
            job_id=job_id,
            type="document_parse",
            status="succeeded",
            progress=100,
            result={
                "document": DocumentRef(
                    document_id=f"doc-{uuid.uuid4().hex[:10]}",
                    filename=filename,
                    format=filename.rsplit(".", 1)[-1].lower() if "." in filename else "",
                    page_count=1,
                    sha256="",
                ).__dict__,
                "chunks": [
                    {
                        "chunk_id": "chunk-1",
                        "page": 1,
                        "char_start": 0,
                        "char_end": len(content),
                        "text": content.decode("utf-8", errors="replace")[:2000],
                    }
                ],
            },
        )

    def get(self, job_id: str) -> Job:
        return Job(
            job_id=job_id,
            type="document_parse",
            status="failed",
            error="fake 客户端只支持 submit 后立即取结果",
        )


class UnavailableDocumentParser:
    """未接入 jyj 解析器时的明确失败，不伪装成功。"""

    def submit(self, filename: str, content: bytes) -> Job:
        del filename, content
        return Job(
            job_id=f"job-{uuid.uuid4().hex[:10]}",
            type="document_parse",
            status="failed",
            error="document_parser_not_configured",
        )

    def get(self, job_id: str) -> Job:
        return Job(
            job_id=job_id,
            type="document_parse",
            status="failed",
            error="document_parser_not_configured",
        )
