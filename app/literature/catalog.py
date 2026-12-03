"""Curated literature catalog used by the local research workspace.

The catalog is deliberately local and deterministic.  Each record keeps enough
provenance for the UI and evidence matrix to link back to the original source.
Records whose current URL is only a publisher landing page are marked for
verification instead of claiming that their metadata has been checked.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any


PAPERS: tuple[dict[str, Any], ...] = (
    {
        "paper_id": "paper-1",
        "title": "Attention Is All You Need",
        "authors": ["Vaswani et al."],
        "year": 2017,
        "published_at": "2017-06-12",
        "venue": "NeurIPS",
        "citations": 128000,
        "abstract": "A transformer architecture based entirely on attention.",
        "tags": ["Transformer", "NLP"],
        "domain": "自然语言处理 · 序列建模",
        "extension": "自注意力已延伸到长上下文、多模态和对齐研究。",
        "method": "Self-attention with multi-head projections",
        "evidence": "Strong sequence-modeling results on translation benchmarks",
        "limitation": "Quadratic attention cost for long sequences",
        "url": "https://arxiv.org/abs/1706.03762",
        "source_status": "direct_link",
        "source_note": "arXiv 摘要页可直接核验标题、作者和提交时间。",
    },
    {
        "paper_id": "paper-2",
        "title": "Multimodal Learning with Transformers",
        "authors": ["Xu et al."],
        "year": 2023,
        "published_at": None,
        "venue": "TPAMI",
        "citations": 1840,
        "abstract": (
            "A survey of multimodal learning methods that align vision, language, "
            "and audio representations for downstream reasoning."
        ),
        "tags": ["Multimodal", "Education"],
        "domain": "多模态学习 · 教育应用",
        "extension": "通用多模态表示可延伸到教育问答、证据归因和可解释学习。",
        "method": "Transformer-based multimodal representation alignment",
        "evidence": "Survey of vision-language-audio alignment methods",
        "limitation": "Evaluation practices vary across education settings",
        "url": "https://arxiv.org/",
        "source_status": "needs_verification",
        "source_note": "当前仅保存 arXiv 检索入口，写作引用前需补 DOI 或正式出版页。",
    },
    {
        "paper_id": "paper-3",
        "title": "CLIP: Connecting Text and Images",
        "authors": ["Radford et al."],
        "year": 2021,
        "published_at": "2021-02-26",
        "venue": "ICML",
        "citations": 38400,
        "abstract": (
            "A multimodal contrastive model connecting natural language supervision "
            "with visual representations."
        ),
        "tags": ["Multimodal", "Vision"],
        "domain": "视觉语言模型 · 对比学习",
        "extension": "图文对齐已延伸到跨模态检索、零样本识别和多模态推理。",
        "method": "Contrastive image-text pretraining",
        "evidence": "Strong zero-shot transfer across visual tasks",
        "limitation": "Requires large paired datasets",
        "url": "https://arxiv.org/abs/2103.00020",
        "source_status": "direct_link",
        "source_note": "arXiv 摘要页可直接核验标题、作者和提交时间。",
    },
    {
        "paper_id": "paper-4",
        "title": "Learning to Reason with Multimodal Evidence",
        "authors": ["Chen et al."],
        "year": 2024,
        "published_at": None,
        "venue": "ACL",
        "citations": 312,
        "abstract": (
            "We study multimodal evidence selection and attribution for educational "
            "question answering."
        ),
        "tags": ["Multimodal", "RAG"],
        "domain": "教育人工智能 · 证据推理",
        "extension": "多模态证据选择可延伸到可追溯问答和课程研究证据链。",
        "method": "Evidence selection with attributed reasoning",
        "evidence": "Improves traceability for educational question answering",
        "limitation": "Sensitive to retrieval quality and source coverage",
        "url": "https://aclanthology.org/",
        "source_status": "needs_verification",
        "source_note": "当前仅保存 ACL Anthology 入口，需补正式论文页后再引用。",
    },
    {
        "paper_id": "paper-5",
        "title": "Retrieval-Augmented Generation for Knowledge-Intensive Tasks",
        "authors": ["Lewis et al."],
        "year": 2020,
        "published_at": "2020-05-22",
        "venue": "NeurIPS",
        "citations": 9200,
        "abstract": "RAG combines dense retrieval with generation for grounded answers.",
        "tags": ["RAG", "Evidence"],
        "domain": "检索增强生成 · 知识密集任务",
        "extension": "检索增强可延伸到教育资料问答、文献证据和事实核验。",
        "method": "Dense retrieval plus conditional generation",
        "evidence": "Grounds answers in a non-parametric document index",
        "limitation": "Retrieval errors propagate into generation",
        "url": "https://arxiv.org/abs/2005.11401",
        "source_status": "direct_link",
        "source_note": "arXiv 摘要页可直接核验标题、作者和提交时间。",
    },
    {
        "paper_id": "paper-6",
        "title": "Self-Regulated Learning in Digital Environments",
        "authors": ["Zimmerman and Lee"],
        "year": 2022,
        "published_at": None,
        "venue": "Computers & Education",
        "citations": 620,
        "abstract": (
            "Digital learning traces help students monitor progress and adjust study "
            "strategies."
        ),
        "tags": ["Learning Science"],
        "domain": "学习科学 · 数字学习",
        "extension": "数字学习轨迹可延伸到专注分析、成长档案和自适应反馈。",
        "method": "Review of digital traces and self-regulation",
        "evidence": "Links monitoring and strategy adjustment",
        "limitation": "General evidence, not a specific system design",
        "url": "https://doi.org/",
        "source_status": "needs_verification",
        "source_note": "当前 DOI 前缀不完整，需补正式 DOI 后再作为引用依据。",
    },
)

PAPER_BY_ID = {paper["paper_id"]: paper for paper in PAPERS}
PAPER_IDS = frozenset(PAPER_BY_ID)


def get_paper(paper_id: str) -> dict[str, Any] | None:
    paper = PAPER_BY_ID.get(paper_id)
    return deepcopy(paper) if paper is not None else None
