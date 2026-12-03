from __future__ import annotations

import re

from app.internships.sources.base import RawPosting


_INTERNSHIP_TERM = re.compile(
    r"(?<![a-z])(?:intern(?:ship)?s?|trainees?|co[- ]?ops?)(?![a-z])",
    re.IGNORECASE,
)

_COMPUTER_TERMS = re.compile(
    r"(?<![a-z])("
    r"ai|artificial intelligence|machine learning|deep learning|"
    r"software|developer|programmer|data|algorithm|computer|"
    r"cloud|cyber|security|information technology|it|"
    r"embedded|electronics?|automation|robotic|robotics|"
    r"frontend|front-end|backend|back-end|full[- ]?stack|"
    r"devops|database|analytics|business intelligence|"
    r"qa|quality assurance|test|testing|"
    r"python|java|c\+\+|golang|typescript|javascript|"
    r"informatik|digital|künstliche intelligenz"
    r")(?![a-z])",
    re.IGNORECASE,
)

_COMPUTER_CJK = (
    "算法",
    "开发",
    "软件",
    "数据",
    "计算机",
    "人工智能",
    "机器学习",
    "深度学习",
    "测试",
    "前端",
    "后端",
    "全栈",
    "运维",
    "网络安全",
    "信息安全",
    "嵌入式",
    "电子",
    "自动化",
    "机器人",
    "视觉",
    "语音",
    "大模型",
    "推荐",
    "搜索",
    "研发",
    "技术产品",
)

_NON_COMPUTER_TERMS = re.compile(
    r"(?<![a-z])("
    r"marketing|sales|business|procurement|purchasing|accounting|"
    r"financial|finance|legal|law|human resources|hr|"
    r"pharmacy|pharmaceutical|medical|clinical|"
    r"communications?|brand|creative|video production|"
    r"supply chain|logistics|customer service|customer support|"
    r"广告|营销|销售|商务|采购|会计|法律|法务|人力资源|"
    r"药房|医药|医疗|临床|创意|视频|客户服务"
    r")(?![a-z])",
    re.IGNORECASE,
)

_DESIGN_TERMS = re.compile(
    r"(?<![a-z])(?:design|designer|ux|ui|visual|graphic|"
    r"设计|视觉传达|平面)(?![a-z])",
    re.IGNORECASE,
)

_ELECTRONICS_TERMS = re.compile(
    r"(?<![a-z])(?:embedded|electronics?|hardware|firmware|"
    r"semiconductor|telecommunication|telecom|communication|"
    r"\u5d4c\u5165\u5f0f|\u7535\u5b50|\u901a\u4fe1|\u786c\u4ef6|"
    r"\u56fa\u4ef6|\u82af\u7247|\u534a\u5bfc\u4f53)(?![a-z])",
    re.IGNORECASE,
)

_MECHANICAL_TERMS = re.compile(
    r"(?<![a-z])(?:mechanical|manufacturing|machining|"
    r"\u673a\u68b0|\u5236\u9020|\u5de5\u827a|\u6570\u63a7|"
    r"\u6a21\u5177|\u7ed3\u6784\u8bbe\u8ba1)(?![a-z])",
    re.IGNORECASE,
)


def is_internship_opportunity(
    title: str,
    employment_type: str | None = None,
) -> bool:
    normalized_title = title.casefold()
    normalized_employment = (employment_type or "").casefold()
    if "实习" in normalized_title:
        return True
    return bool(
        _INTERNSHIP_TERM.search(normalized_title)
        or _INTERNSHIP_TERM.search(normalized_employment)
    )


def is_internship_posting(raw: RawPosting) -> bool:
    return is_internship_opportunity(raw.title, raw.employment_type)


def is_computer_posting(raw: RawPosting) -> bool:
    title = raw.title.casefold()
    if (
        _NON_COMPUTER_TERMS.search(title)
        or _DESIGN_TERMS.search(title)
        or _ELECTRONICS_TERMS.search(title)
        or _MECHANICAL_TERMS.search(title)
    ):
        return False
    return (
        any(term in title for term in _COMPUTER_CJK)
        or _COMPUTER_TERMS.search(title) is not None
    )


def posting_category(raw: RawPosting) -> str:
    title = raw.title.casefold()
    if _MECHANICAL_TERMS.search(title):
        return "mechanical"
    if _ELECTRONICS_TERMS.search(title):
        return "electronics"
    if _DESIGN_TERMS.search(title):
        return "design"
    if re.search(
        r"finance|financial|accounting|investment|tax|insurance|"
        r"金融|财务|会计|投资|保险|税务",
        title,
        re.I,
    ):
        return "finance"
    if is_computer_posting(raw):
        return "computer"
    return "other"
