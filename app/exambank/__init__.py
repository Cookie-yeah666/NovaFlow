"""错题与老师题库域。

该包与 ``app.learning`` 分域存放：错题本仍归学习空间，题库导入、
去重、标签、校对和后续学情分析在这里扩展。数据库使用独立的
``exams.db``，避免把老师题库混进学生个人学习库。
"""

from app.exambank.store import ExamBankStore

__all__ = ["ExamBankStore"]
