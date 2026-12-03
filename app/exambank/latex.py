"""题库文本的本地 LaTeX 清洗。

这里只做确定性修复，不调用模型：半截转义、漏写反斜杠、替换字符。
目标是让导入结果在进入模型/页面之前就尽量没有硬乱码，AI 重排只做兜底。
"""

from __future__ import annotations

import re

# 只修“前面不是字母/反斜杠”的裸命令；短命令 le/ge/ne/in 容易误伤英文，不自动补。
_BARE_COMMANDS = (
    "oplus",
    "ominus",
    "otimes",
    "cup",
    "cap",
    "times",
    "subseteq",
    "subset",
    "supseteq",
    "supset",
    "varnothing",
    "emptyset",
    "langle",
    "rangle",
    "mid",
    "notin",
    "setminus",
    "sqsubseteq",
    "sqsupseteq",
    "nsubseteq",
    "nsupseteq",
)

_BARE_RE = re.compile(
    r"(?<=[A-Z0-9}\)\]\$\{])(?:" + "|".join(_BARE_COMMANDS) + r")(?![A-Za-z])"
)
_HALF_ESCAPE_RE = re.compile(
    r"\\\{(langle|rangle|ldots|cdots|forall|exists|subseteq|subset|in|notin|cup|cap|emptyset|varnothing|mathbb|text|left|right)"
)


def fix_bare_commands(text: str) -> str:
    """把 ``Aoplus`` / ``Bcup`` 这类漏写反斜杠的命令补成 ``A\\oplus``。"""
    return _BARE_RE.sub(lambda match: "\\" + match.group(0), text or "")


def normalize_math_text(text: str) -> str:
    """清理常见硬乱码，但不改变题意、数字和中文说明。"""
    value = str(text or "")
    if not value:
        return value
    value = value.replace("\ufeff", "").replace("\u200b", "")
    value = _HALF_ESCAPE_RE.sub(r"\\\1", value)
    value = fix_bare_commands(value)
    return value.strip()
