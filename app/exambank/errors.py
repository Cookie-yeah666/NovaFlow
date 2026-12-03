"""错题/题库域异常。"""

from __future__ import annotations

from app.core.exceptions import CampusAgentError


class ExamBankError(CampusAgentError):
    """导入/题库业务错误。"""

    code = "exam_bank_error"
    status_code = 400
    message = "题库操作失败"


class ExamBankNotFoundError(ExamBankError):
    """题库对象不存在。"""

    code = "exam_bank_not_found"
    status_code = 404
    message = "题库记录不存在"


class ExamBankConflictError(ExamBankError):
    """状态不允许当前操作。"""

    code = "exam_bank_conflict"
    status_code = 409
    message = "当前题库记录状态不允许该操作"
