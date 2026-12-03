from __future__ import annotations

import csv
import io
import math
import threading
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from statistics import mean, median
from typing import Any


DOCUMENTS = [
    {
        "chunk_id": "chk-attention",
        "document_id": "doc-dl-03",
        "filename": "深度学习讲义 · 第 3 讲.pdf",
        "page": 12,
        "title": "自注意力与并行序列建模",
        "text": (
            "自注意力把序列中的每个位置映射为 Query、Key 和 Value。"
            "任意两个位置可以直接计算相关性，因此不必像循环网络那样按时间步串行。"
            "这正是 Transformer 能够并行处理序列的核心原因。"
        ),
        "citation": "深度学习讲义 · 第 3 讲.pdf p.12",
        "keywords": ["transformer", "注意力", "并行", "序列", "self-attention"],
    },
    {
        "chunk_id": "chk-overfit",
        "document_id": "doc-dl-02",
        "filename": "深度学习讲义 · 第 2 讲.pdf",
        "page": 7,
        "title": "过拟合与正则化",
        "text": (
            "当训练误差持续下降而验证误差开始上升时，模型可能已经过拟合。"
            "常见处理包括增加数据、权重衰减、Dropout 和早停。"
            "判断过拟合应同时观察训练集和验证集，而不能只看训练准确率。"
        ),
        "citation": "深度学习讲义 · 第 2 讲.pdf p.7",
        "keywords": ["过拟合", "正则化", "dropout", "验证", "训练误差"],
    },
    {
        "chunk_id": "chk-gradient",
        "document_id": "doc-math-04",
        "filename": "最优化方法笔记.pdf",
        "page": 4,
        "title": "梯度下降的步长",
        "text": (
            "学习率决定参数沿负梯度方向移动的幅度。"
            "学习率过大会导致震荡或发散，过小则收敛缓慢。"
            "实践中常结合动量或自适应方法选择步长。"
        ),
        "citation": "最优化方法笔记.pdf p.4",
        "keywords": ["梯度", "学习率", "步长", "收敛", "动量"],
    },
]


QUESTIONS = [
    {
        "id": "q-1",
        "topic": "注意力机制",
        "difficulty": "基础",
        "prompt": "自注意力机制相比循环神经网络，最主要的并行优势来自什么？",
        "options": [
            "不需要任何参数",
            "任意位置之间可以直接计算相关性",
            "只能处理固定长度输入",
            "必须逐时间步计算隐藏状态",
        ],
        "correct": "B",
        "explanation": (
            "自注意力通过 Query 与 Key 的相关性直接建立任意位置联系，"
            "不依赖时间步的串行递推。"
        ),
        "citation": DOCUMENTS[0]["citation"],
    },
    {
        "id": "q-2",
        "topic": "过拟合",
        "difficulty": "进阶",
        "prompt": "训练准确率上升，但验证误差开始明显上升，最合理的判断是什么？",
        "options": [
            "模型发生了欠拟合",
            "模型可能发生了过拟合",
            "训练数据一定存在噪声",
            "应当继续增加训练轮数",
        ],
        "correct": "B",
        "explanation": (
            "训练误差下降而验证误差上升是过拟合的重要信号，"
            "可考虑早停、权重衰减或补充数据。"
        ),
        "citation": DOCUMENTS[1]["citation"],
    },
    {
        "id": "q-3",
        "topic": "学习率",
        "difficulty": "基础",
        "prompt": "梯度下降中学习率过大最可能出现什么现象？",
        "options": [
            "训练立即停止",
            "损失震荡或发散",
            "验证集自动扩充",
            "模型参数全部变为零",
        ],
        "correct": "B",
        "explanation": "步长过大时参数可能跨过极小值，导致损失震荡甚至发散。",
        "citation": DOCUMENTS[2]["citation"],
    },
]


PAPERS = [
    {
        "paper_id": "paper-1",
        "title": "Attention Is All You Need",
        "authors": ["Vaswani et al."],
        "year": 2017,
        "venue": "NeurIPS",
        "citations": 128000,
        "abstract": "A transformer architecture based entirely on attention.",
        "tags": ["Transformer", "NLP"],
        "method": "Self-attention with multi-head projections",
        "evidence": "Strong sequence-modeling results on translation benchmarks",
        "limitation": "Quadratic attention cost for long sequences",
        "url": "https://arxiv.org/abs/1706.03762",
    },
    {
        "paper_id": "paper-2",
        "title": "Multimodal Learning with Transformers",
        "authors": ["Xu et al."],
        "year": 2023,
        "venue": "TPAMI",
        "citations": 1840,
        "abstract": (
            "A survey of multimodal learning methods that align vision, language, "
            "and audio representations for downstream reasoning."
        ),
        "tags": ["Multimodal", "Education"],
        "method": "Transformer-based multimodal representation alignment",
        "evidence": "Survey of vision-language-audio alignment methods",
        "limitation": "Evaluation practices vary across education settings",
        "url": "https://arxiv.org/",
    },
    {
        "paper_id": "paper-3",
        "title": "CLIP: Connecting Text and Images",
        "authors": ["Radford et al."],
        "year": 2021,
        "venue": "ICML",
        "citations": 38400,
        "abstract": (
            "A multimodal contrastive model connecting natural language supervision "
            "with visual representations."
        ),
        "tags": ["Multimodal", "Vision"],
        "method": "Contrastive image-text pretraining",
        "evidence": "Strong zero-shot transfer across visual tasks",
        "limitation": "Requires large paired datasets",
        "url": "https://arxiv.org/abs/2103.00020",
    },
    {
        "paper_id": "paper-4",
        "title": "Learning to Reason with Multimodal Evidence",
        "authors": ["Chen et al."],
        "year": 2024,
        "venue": "ACL",
        "citations": 312,
        "abstract": (
            "We study multimodal evidence selection and attribution for educational "
            "question answering."
        ),
        "tags": ["Multimodal", "RAG"],
        "method": "Evidence selection with attributed reasoning",
        "evidence": "Improves traceability for educational question answering",
        "limitation": "Sensitive to retrieval quality and source coverage",
        "url": "https://aclanthology.org/",
    },
    {
        "paper_id": "paper-5",
        "title": "Retrieval-Augmented Generation for Knowledge-Intensive Tasks",
        "authors": ["Lewis et al."],
        "year": 2020,
        "venue": "NeurIPS",
        "citations": 9200,
        "abstract": "RAG combines dense retrieval with generation for grounded answers.",
        "tags": ["RAG", "Evidence"],
        "method": "Dense retrieval plus conditional generation",
        "evidence": "Grounds answers in a non-parametric document index",
        "limitation": "Retrieval errors propagate into generation",
        "url": "https://arxiv.org/abs/2005.11401",
    },
    {
        "paper_id": "paper-6",
        "title": "Self-Regulated Learning in Digital Environments",
        "authors": ["Zimmerman and Lee"],
        "year": 2022,
        "venue": "Computers & Education",
        "citations": 620,
        "abstract": (
            "Digital learning traces help students monitor progress and adjust study "
            "strategies."
        ),
        "tags": ["Learning Science"],
        "method": "Review of digital traces and self-regulation",
        "evidence": "Links monitoring and strategy adjustment",
        "limitation": "General evidence, not a specific system design",
        "url": "https://doi.org/",
    },
]


DEFAULT_CSV = "\n".join(
    [
        "group,hours,score,sleep",
        "实验组,2.0,61,7.8",
        "实验组,2.5,64,7.5",
        "实验组,3.0,68,7.2",
        "实验组,3.5,71,7.0",
        "实验组,4.0,74,6.9",
        "实验组,4.5,79,7.1",
        "实验组,5.0,82,7.4",
        "实验组,5.5,85,7.6",
        "实验组,6.0,89,7.8",
        "对照组,1.5,55,8.2",
        "对照组,2.0,58,8.0",
        "对照组,2.5,62,7.9",
        "对照组,3.0,66,8.1",
        "对照组,3.5,,7.7",
        "对照组,4.0,72,7.6",
        "对照组,4.5,76,7.5",
        "对照组,4.5,76,7.5",
        "对照组,5.0,80,7.3",
    ]
)


@dataclass
class GuestDemoState:
    saved_papers: set[str] = field(default_factory=lambda: {"paper-1"})
    answered: dict[str, str] = field(default_factory=dict)
    mistake_count: int = 1
    workflow_tasks: list[str] = field(default_factory=list)
    notes: list[dict[str, Any]] = field(
        default_factory=lambda: [
            {
                "id": "note-seed-1",
                "title": "自注意力阅读笔记",
                "content": "任意位置可以直接计算相关性，因此不依赖时间步递推。",
                "source": "深度学习讲义 · 第 3 讲.pdf p.12",
                "created_at": date.today().isoformat(),
            }
        ]
    )
    tasks: list[dict[str, Any]] = field(
        default_factory=lambda: [
            {
                "id": "task-1",
                "title": "读完注意力机制讲义",
                "status": "open",
                "source": "课程",
                "due_date": date.today().isoformat(),
            },
            {
                "id": "task-2",
                "title": "整理实验组数据",
                "status": "open",
                "source": "实验",
                "due_date": (date.today() + timedelta(days=1)).isoformat(),
            },
        ]
    )
    attempt_history: list[dict[str, Any]] = field(
        default_factory=lambda: [
            {
                "attempt_id": "attempt-seed-1",
                "question_id": "q-1",
                "topic": "注意力机制",
                "answer": "B",
                "correct": True,
                "attempted_at": date.today().isoformat(),
                "next_review_date": (date.today() + timedelta(days=3)).isoformat(),
                "reason": "答案正确，延迟确认",
            }
        ]
    )
    review_queue: dict[str, dict[str, Any]] = field(default_factory=dict)
    literature_notes: list[dict[str, Any]] = field(
        default_factory=lambda: [
            {
                "note_id": "paper-note-seed-1",
                "paper_id": "paper-1",
                "content": "开头先区分编码器、解码器和自注意力三种结构。",
                "section": "question",
                "created_at": date.today().isoformat(),
            }
        ]
    )
    custom_questions: list[dict[str, Any]] = field(default_factory=list)
    flashcards: list[dict[str, Any]] = field(default_factory=list)
    study_packs: list[dict[str, Any]] = field(default_factory=list)
    focus_minutes: int = 72
    focus_started_at: str | None = None
    focus_task: str = ""
    focus_planned_minutes: int = 25
    focus_sessions: list[dict[str, Any]] = field(default_factory=list)
    dataset_version: int = 1
    dataset_history: list[dict[str, Any]] = field(default_factory=list)
    dataset_payload: dict[str, Any] | None = None
    career_projects: list[dict[str, Any]] = field(default_factory=list)


class DemoService:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._states: dict[str, GuestDemoState] = {}

    def state(self, owner_id: str) -> GuestDemoState:
        with self._lock:
            return self._states.setdefault(owner_id, GuestDemoState())

    def reset(self, owner_id: str) -> None:
        with self._lock:
            self._states.pop(owner_id, None)

    def bootstrap(self, user: dict[str, Any]) -> dict[str, Any]:
        state = self.state(user["user_id"])
        states_papers = [
            {**deepcopy(paper), "saved": paper["paper_id"] in state.saved_papers}
            for paper in PAPERS
        ]
        dataset = deepcopy(state.dataset_payload) if state.dataset_payload else self.profile_csv(DEFAULT_CSV)
        dataset["version"] = state.dataset_version
        dataset["csv_text"] = (
            dataset.get("csv_text")
            or DEFAULT_CSV
        )
        dataset["name"] = dataset.get("name", "注意力实验数据")
        dataset["filename"] = dataset.get("filename", "experiment.csv")
        dataset["history"] = deepcopy(state.dataset_history)
        project = self.project_snapshot(state)
        return {
            "brand": "NovaFlow",
            "tagline": "让资料变成下一步行动",
            "user": user,
            "courses": [
                {
                    "id": "course-dl",
                    "name": "深度学习导论",
                    "code": "CS 302",
                    "progress": 68,
                    "documents": 3,
                    "accent": "cobalt",
                    "next": "完成注意力机制复盘",
                    "weekday": 2,
                    "start_time": "10:00",
                    "end_time": "11:40",
                    "location": "工科楼 A201",
                },
                {
                    "id": "course-data",
                    "name": "数据分析方法",
                    "code": "STAT 214",
                    "progress": 42,
                    "documents": 2,
                    "accent": "sage",
                    "next": "整理实验组相关性",
                    "weekday": 2,
                    "start_time": "14:00",
                    "end_time": "15:40",
                    "location": "计算中心 3F",
                },
            ],
            "today": {
                "date": date.today().isoformat(),
                "greeting": "今天先弄懂一个概念，再开始做。",
                "next_action": {
                    "kind": "review",
                    "label": "用 20 分钟吃透自注意力",
                    "detail": "从第 3 讲第 12 页开始，随后完成 3 道诊断题。",
                    "course": "深度学习导论",
                },
                "schedule": [
                    {"time": "10:00", "title": "深度学习导论", "place": "工科楼 A201"},
                    {"time": "14:00", "title": "数据分析实验", "place": "计算中心 3F"},
                ],
                "stats": {
                    "focus_min": state.focus_minutes,
                    "focus_goal": 120,
                    "due_tasks": sum(1 for task in state.tasks if task["status"] == "open"),
                    "review_items": 4 + len(state.review_queue),
                    "streak_days": 8,
                },
                "insight": "你的过拟合题正确率低于概念题，今天适合先补一个应用场景。",
                "focus": {
                    "started_at": state.focus_started_at,
                    "task": state.focus_task,
                },
            },
            "practice": {
                "questions": [*deepcopy(QUESTIONS), *deepcopy(state.custom_questions)],
                "answered": deepcopy(state.answered),
                "mistake_count": state.mistake_count,
                "accuracy": 68 if state.mistake_count == 1 else 61,
                "attempt_history": deepcopy(state.attempt_history),
                "review_queue": list(deepcopy(state.review_queue).values()),
                "topics": [
                    {"name": "注意力机制", "mastery": 78},
                    {"name": "过拟合", "mastery": 46},
                    {"name": "学习率", "mastery": 71},
                ],
            },
            "literature": {
                "items": states_papers,
                "saved_count": len(state.saved_papers),
                "query": "",
                "notes": deepcopy(state.literature_notes),
            },
            "dataset": dataset,
            "workflow_tasks": deepcopy(state.workflow_tasks),
            "tasks": deepcopy(state.tasks),
            "notes": deepcopy(state.notes),
            "focus_history": deepcopy(state.focus_sessions),
            "focus_presets": [
                {"label": "25 / 5", "focus": 25, "break": 5},
                {"label": "50 / 10", "focus": 50, "break": 10},
                {"label": "90 / 20", "focus": 90, "break": 20},
            ],
            "flashcards": deepcopy(state.flashcards),
            "study_packs": deepcopy(state.study_packs),
            "project": project,
            "knowledge": {
                "sources": [
                    {
                        "document_id": document["document_id"],
                        "filename": document["filename"],
                        "page": document["page"],
                        "title": document["title"],
                        "status": "ready",
                    }
                    for document in DOCUMENTS
                ]
            },
            "career": {
                "projects": deepcopy(state.career_projects),
                "internships": [
                    {
                        "id": "intern-1",
                        "role": "AI 应用开发实习生",
                        "company": "示例科技",
                        "location": "上海 / 远程",
                        "tags": ["Python", "RAG", "Agent"],
                        "source": "https://example.com/jobs/ai-intern",
                        "verified_at": date.today().isoformat(),
                        "status": "示例数据",
                    },
                    {
                        "id": "intern-2",
                        "role": "数据分析实习生",
                        "company": "示例研究院",
                        "location": "北京",
                        "tags": ["统计", "可视化", "研究报告"],
                        "source": "https://example.com/jobs/data-intern",
                        "verified_at": date.today().isoformat(),
                        "status": "示例数据",
                    },
                ],
            },
            "guided_steps": [
                "选择一个课程资料问题",
                "核对回答的文件与页码",
                "完成一道诊断题并查看复习安排",
                "打开研究项目检查完整证据链",
            ],
        }

    def ask(
        self, question: str, source_ids: list[str] | None = None
    ) -> dict[str, Any]:
        text = question.strip().lower()
        allowed = set(source_ids) if source_ids is not None else None
        ranked: list[tuple[int, dict[str, Any]]] = []
        for document in DOCUMENTS:
            if allowed is not None and document["document_id"] not in allowed:
                continue
            score = sum(1 for keyword in document["keywords"] if keyword in text)
            if score:
                ranked.append((score, document))
        ranked.sort(key=lambda pair: pair[0], reverse=True)
        if not ranked:
            return {
                "mode": "sample",
                "answer": (
                    "当前课程资料中没有可靠依据，暂时无法回答这个问题。"
                    "换一个课程内概念，或先上传相关资料。"
                ),
                "citations": [],
                "support_level": "insufficient",
                "source_count": 0,
                "warnings": ["当前资料中没有可靠依据"],
                "followups": ["导入一份课程讲义", "换一个课程内问题"],
            }

        top = ranked[0][1]
        if top["chunk_id"] == "chk-attention":
            answer = (
                "核心原因是自注意力让序列中任意两个位置直接建立联系。每个位置生成 "
                "Query、Key 和 Value，通过相关性一次性计算各位置权重，所以不必像循环网络"
                "那样逐时间步传递隐藏状态。并行计算减少的是时间步依赖，并不意味着没有"
                "计算成本。"
            )
        elif top["chunk_id"] == "chk-overfit":
            answer = (
                "训练误差继续下降而验证误差开始上升，通常意味着模型开始记住训练集细节，"
                "泛化能力下降。更稳妥的做法是先比较训练/验证曲线，再考虑补充数据、权重"
                "衰减、Dropout 或早停。"
            )
        else:
            answer = (
                "学习率决定每次沿负梯度方向走多远。步长过大会跨过极小值并造成震荡，"
                "过小则收敛缓慢；判断时要结合损失曲线，而不是只看单次迭代。"
            )
        supporting = []
        seen_documents: set[str] = set()
        for _, document in ranked:
            if document["document_id"] in seen_documents:
                continue
            seen_documents.add(document["document_id"])
            supporting.append(document)
        support_level = (
            "single_source"
            if len(supporting) == 1
            else "multiple_sources"
        )
        return {
            "mode": "sample",
            "answer": answer,
            "citations": [
                {
                    "document_id": top["document_id"],
                    "chunk_id": top["chunk_id"],
                    "filename": top["filename"],
                    "page": top["page"],
                    "citation": top["citation"],
                    "quote": top["text"],
                },
                *[
                    {
                        "document_id": document["document_id"],
                        "chunk_id": document["chunk_id"],
                        "filename": document["filename"],
                        "page": document["page"],
                        "citation": document["citation"],
                        "quote": document["text"],
                    }
                    for document in supporting[1:]
                ],
            ],
            "support_level": support_level,
            "source_count": len(supporting),
            "warnings": (
                ["当前结论仅由一份资料支持，建议交叉核对"]
                if support_level == "single_source"
                else []
            ),
            "followups": ["把这个知识点做成题目", "加入今天的学习任务"],
        }

    def create_study_pack(
        self,
        owner_id: str,
        document_id: str,
    ) -> dict[str, Any]:
        document = next(
            (item for item in DOCUMENTS if item["document_id"] == document_id),
            None,
        )
        if document is None:
            raise KeyError(document_id)
        state = self.state(owner_id)
        pack_number = len(state.study_packs) + 1
        citation = document["citation"]

        if document["chunk_id"] == "chk-attention":
            title = "自注意力学习包"
            questions = [
                {
                    "prompt": "自注意力中，任意两个位置为什么可以直接计算相关性？",
                    "options": ["靠固定窗口", "通过 Query 与 Key", "靠循环状态", "只能读取前一个词"],
                    "correct": "B",
                    "explanation": "Query 与 Key 的相关性为各位置直接建立权重，不需要时间步递推。",
                },
                {
                    "prompt": "自注意力的并行性主要减少了哪类依赖？",
                    "options": ["参数数量依赖", "时间步之间的串行依赖", "数据存储依赖", "词表大小依赖"],
                    "correct": "B",
                    "explanation": "并行计算减少的是序列时间步之间的串行依赖。",
                },
                {
                    "prompt": "自注意力并行是否意味着没有计算成本？",
                    "options": ["是，成本为零", "否，仍有权重和上下文计算成本", "只对短序列有成本", "只对训练有成本"],
                    "correct": "B",
                    "explanation": "并行化改善执行方式，但不会消除注意力计算成本。",
                },
            ]
            concepts = ["Query / Key / Value", "位置相关性", "时间步依赖"]
            flashcards = [
                {"front": "自注意力为何能并行？", "back": "任意位置可直接计算相关性，不依赖时间步递推。"},
                {"front": "Attention 的核心三元组？", "back": "Query、Key、Value。"},
            ]
            tasks = ["复习自注意力的并行条件", "对照讲义完成 3 道诊断题"]
        elif document["chunk_id"] == "chk-overfit":
            title = "过拟合诊断学习包"
            questions = [
                {
                    "prompt": "训练误差下降而验证误差上升，最可能发生了什么？",
                    "options": ["欠拟合", "过拟合", "数据泄漏消失", "学习率归零"],
                    "correct": "B",
                    "explanation": "训练与验证表现分化是过拟合的重要信号。",
                },
                {
                    "prompt": "哪个做法最有助于缓解过拟合？",
                    "options": ["无限增加训练轮数", "增加噪声特征", "早停与权重衰减", "关闭验证集"],
                    "correct": "C",
                    "explanation": "早停、权重衰减和补充数据都是常见手段。",
                },
                {
                    "prompt": "判断过拟合时最应比较什么？",
                    "options": ["训练集与验证集", "文件名长度", "GPU 数量", "代码行数"],
                    "correct": "A",
                    "explanation": "需要同时观察训练和验证误差。",
                },
            ]
            concepts = ["训练误差", "验证误差", "正则化"]
            flashcards = [
                {"front": "过拟合的信号？", "back": "训练误差下降但验证误差上升。"},
                {"front": "三个常见缓解方法？", "back": "补数据、权重衰减、早停。"},
            ]
            tasks = ["复习过拟合信号", "完成 3 道正则化诊断题"]
        else:
            title = "学习率与梯度学习包"
            questions = [
                {
                    "prompt": "学习率过大会带来什么风险？",
                    "options": ["收敛更稳定", "损失震荡或发散", "验证集自动扩展", "梯度恒为零"],
                    "correct": "B",
                    "explanation": "过大的步长可能跨过极小值。",
                },
                {
                    "prompt": "学习率过小通常会造成什么？",
                    "options": ["收敛缓慢", "参数自动减少", "必然过拟合", "不需要梯度"],
                    "correct": "A",
                    "explanation": "步长太小会让训练推进缓慢。",
                },
                {
                    "prompt": "判断步长是否合适应优先观察什么？",
                    "options": ["损失曲线", "文件名", "代码缩进", "电脑温度"],
                    "correct": "A",
                    "explanation": "损失曲线的震荡和下降速度是直接证据。",
                },
            ]
            concepts = ["学习率", "梯度方向", "收敛与发散"]
            flashcards = [
                {"front": "学习率决定什么？", "back": "沿负梯度方向移动的步长。"},
                {"front": "学习率过大？", "back": "可能震荡或发散。"},
            ]
            tasks = ["复习学习率与步长", "记录一次学习率实验"]

        generated_questions = []
        for index, item in enumerate(questions, start=1):
            generated_questions.append(
                {
                    "id": f"pack-{pack_number}-{index}",
                    "topic": concepts[0],
                    "difficulty": "基础" if index < 3 else "进阶",
                    "prompt": item["prompt"],
                    "options": item["options"],
                    "correct": item["correct"],
                    "explanation": item["explanation"],
                    "citation": citation,
                    "source": "学习包",
                }
            )
        generated_flashcards = [
            {
                "id": f"card-{pack_number}-{index}",
                "front": card["front"],
                "back": card["back"],
                "citation": citation,
            }
            for index, card in enumerate(flashcards, start=1)
        ]
        state.custom_questions.extend(generated_questions)
        state.flashcards.extend(generated_flashcards)
        pack = {
            "pack_id": f"pack-{pack_number}",
            "title": title,
            "document_id": document_id,
            "summary": document["text"],
            "concepts": concepts,
            "questions": generated_questions,
            "flashcards": generated_flashcards,
            "tasks": tasks,
            "citations": [
                {
                    "document_id": document["document_id"],
                    "chunk_id": document["chunk_id"],
                    "filename": document["filename"],
                    "page": document["page"],
                    "citation": citation,
                    "quote": document["text"],
                }
            ],
        }
        state.study_packs.insert(0, pack)
        existing_titles = {task["title"] for task in state.tasks}
        for task_title in tasks:
            if task_title not in existing_titles:
                state.tasks.insert(
                    0,
                    {
                        "id": f"task-{len(state.tasks) + 1}",
                        "title": task_title,
                        "content": f"由「{title}」生成",
                        "source": "学习包",
                        "status": "open",
                        "created_at": date.today().isoformat(),
                        "due_date": date.today().isoformat(),
                    },
                )
        return deepcopy(pack)

    def answer_question(
        self, owner_id: str, question_id: str, answer: str
    ) -> dict[str, Any]:
        question = next(
            (
                item
                for item in [*QUESTIONS, *self.state(owner_id).custom_questions]
                if item["id"] == question_id
            ),
            None,
        )
        if question is None:
            raise KeyError(question_id)
        state = self.state(owner_id)
        was_answered = question_id in state.answered
        correct = answer.strip().upper() == question["correct"]
        normalized_answer = answer.strip().upper()
        state.answered[question_id] = normalized_answer
        if not correct and not was_answered:
            state.mistake_count += 1
        next_review_date = (
            date.today() + timedelta(days=3 if correct else 1)
        ).isoformat()
        attempt = {
            "attempt_id": f"attempt-{len(state.attempt_history) + 1}",
            "question_id": question_id,
            "topic": question["topic"],
            "answer": normalized_answer,
            "correct": correct,
            "attempted_at": date.today().isoformat(),
            "next_review_date": next_review_date,
            "reason": "答案正确，延迟确认" if correct else "答案错误，先重返原题",
        }
        state.attempt_history.insert(0, attempt)
        state.review_queue[question_id] = {
            "question_id": question_id,
            "topic": question["topic"],
            "prompt": question["prompt"],
            "due_date": next_review_date,
            "reason": attempt["reason"],
            "citation": question["citation"],
        }
        return {
            "question_id": question_id,
            "correct": correct,
            "correct_answer": question["correct"],
            "explanation": question["explanation"],
            "citation": question["citation"],
            "scheduled_review": not correct,
            "next_review": "明天" if not correct else "3 天后",
            "next_review_date": next_review_date,
            "mistake_count": state.mistake_count,
        }

    def create_action(
        self,
        owner_id: str,
        kind: str,
        title: str,
        content: str,
        source: str,
    ) -> dict[str, Any]:
        state = self.state(owner_id)
        created_at = date.today().isoformat()
        if kind == "note":
            item = {
                "id": f"note-{len(state.notes) + 1}",
                "title": title,
                "content": content,
                "source": source,
                "created_at": created_at,
            }
            state.notes.insert(0, item)
            return {"kind": "note", "item": item, "count": len(state.notes)}
        if kind == "task":
            item = {
                "id": f"task-{len(state.tasks) + 1}",
                "title": title,
                "content": content,
                "source": source,
                "status": "open",
                "created_at": created_at,
                "due_date": created_at,
            }
            state.tasks.insert(0, item)
            return {"kind": "task", "item": item, "count": len(state.tasks)}
        raise ValueError("不支持的动作类型")

    def toggle_task(self, owner_id: str, task_id: str) -> dict[str, Any]:
        state = self.state(owner_id)
        task = next((item for item in state.tasks if item["id"] == task_id), None)
        if task is None:
            raise KeyError(task_id)
        task["status"] = "completed" if task["status"] == "open" else "open"
        return deepcopy(task)

    def add_literature_note(
        self,
        owner_id: str,
        paper_id: str,
        content: str,
        section: str,
    ) -> dict[str, Any]:
        if paper_id not in {paper["paper_id"] for paper in PAPERS}:
            raise KeyError(paper_id)
        state = self.state(owner_id)
        note = {
            "note_id": f"paper-note-{len(state.literature_notes) + 1}",
            "paper_id": paper_id,
            "content": content,
            "section": section,
            "created_at": date.today().isoformat(),
        }
        state.literature_notes.insert(0, note)
        return note

    def literature_review(self, owner_id: str) -> dict[str, Any]:
        state = self.state(owner_id)
        rows = []
        for paper in PAPERS:
            if paper["paper_id"] not in state.saved_papers:
                continue
            notes = [
                note["content"]
                for note in state.literature_notes
                if note["paper_id"] == paper["paper_id"]
            ]
            rows.append(
                {
                    "paper_id": paper["paper_id"],
                    "title": paper["title"],
                    "year": paper["year"],
                    "method": paper["method"],
                    "evidence": paper["evidence"],
                    "limitation": paper["limitation"],
                    "notes": notes,
                }
            )
        return {
            "title": "已收藏文献的证据矩阵",
            "columns": ["method", "evidence", "limitation"],
            "rows": rows,
            "gaps": [
                "缺少同一数据集上的直接比较",
                "需要补充反例或争议证据",
                "阅读笔记尚不能替代全文精读",
            ],
        }

    def search_literature(self, owner_id: str, query: str) -> dict[str, Any]:
        state = self.state(owner_id)
        needle = query.strip().lower()
        items = []
        for paper in PAPERS:
            haystack = (
                f"{paper['title']} {paper['abstract']} {' '.join(paper['tags'])}".lower()
            )
            if not needle or needle in haystack:
                items.append(
                    {
                        **deepcopy(paper),
                        "saved": paper["paper_id"] in state.saved_papers,
                    }
                )
        return {"items": items, "query": query}

    def save_literature(self, owner_id: str, paper_id: str) -> dict[str, Any]:
        if paper_id not in {paper["paper_id"] for paper in PAPERS}:
            raise KeyError(paper_id)
        state = self.state(owner_id)
        if paper_id in state.saved_papers:
            state.saved_papers.remove(paper_id)
            saved = False
        else:
            state.saved_papers.add(paper_id)
            saved = True
        return {
            "paper_id": paper_id,
            "saved": saved,
            "saved_count": len(state.saved_papers),
        }

    def profile_csv(self, csv_text: str) -> dict[str, Any]:
        text = csv_text.strip()
        if not text:
            raise ValueError("CSV 内容不能为空")
        rows = list(csv.DictReader(io.StringIO(text)))
        if not rows:
            raise ValueError("CSV 中没有数据行")
        columns = list(rows[0].keys())
        numeric_columns: dict[str, dict[str, float | int]] = {}
        numeric_values: dict[str, list[float]] = {}
        for column in columns:
            values: list[float] = []
            for row in rows:
                raw = (row.get(column) or "").strip()
                if not raw:
                    continue
                try:
                    values.append(float(raw))
                except ValueError:
                    values = []
                    break
            if values:
                numeric_values[column] = values
                numeric_columns[column] = {
                    "mean": round(mean(values), 2),
                    "median": round(median(values), 2),
                    "min": round(min(values), 2),
                    "max": round(max(values), 2),
                    "std": round(
                        math.sqrt(
                            mean((value - mean(values)) ** 2 for value in values)
                        ),
                        2,
                    ),
                }

        numeric_names = list(numeric_values)
        correlation: dict[str, Any] = {"columns": [], "value": None}
        if len(numeric_names) >= 2:
            x_col, y_col = numeric_names[0], numeric_names[1]
            paired_x: list[float] = []
            paired_y: list[float] = []
            for row in rows:
                raw_x = (row.get(x_col) or "").strip()
                raw_y = (row.get(y_col) or "").strip()
                if not raw_x or not raw_y:
                    continue
                try:
                    paired_x.append(float(raw_x))
                    paired_y.append(float(raw_y))
                except ValueError:
                    continue
            corr = _pearson(paired_x, paired_y)
            correlation = {
                "columns": [x_col, y_col],
                "value": round(corr, 2) if corr is not None else None,
                "pairwise_rows": len(paired_x),
            }

        group_column = next(
            (column for column in columns if column.lower() in {"group", "组别"}),
            None,
        )
        preferred_labels = {"score", "result", "accuracy", "target", "成绩", "分数", "结果"}
        score_column = next(
            (name for name in numeric_names if name.lower() in preferred_labels),
            numeric_names[-1] if numeric_names else None,
        )
        chart: dict[str, Any] = {"labels": [], "values": [], "title": "分组均值"}
        if group_column and score_column:
            grouped: dict[str, list[float]] = {}
            for row in rows:
                raw = (row.get(score_column) or "").strip()
                if raw:
                    grouped.setdefault(row[group_column], []).append(float(raw))
            chart = {
                "labels": list(grouped),
                "values": [round(mean(values), 1) for values in grouped.values()],
                "title": f"{group_column} × {score_column}",
            }

        duplicate_rows = len(rows) - len({tuple(row.values()) for row in rows})
        missing_cells = sum(
            1 for row in rows for value in row.values() if not (value or "").strip()
        )
        return {
            "row_count": len(rows),
            "column_count": len(columns),
            "columns": columns,
            "rows": rows[:5000],
            "truncated": len(rows) > 5000,
            "numeric_columns": numeric_columns,
            "correlation": correlation,
            "chart": chart,
            "quality": {
                "missing_cells": missing_cells,
                "duplicate_rows": duplicate_rows,
                "score": max(62, 100 - missing_cells * 3 - duplicate_rows * 4),
            },
        }

    def remember_dataset(
        self,
        owner_id: str,
        csv_text: str,
        filename: str,
        profile: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        state = self.state(owner_id)
        result = profile or self.profile_csv(csv_text)
        state.dataset_version = 1
        state.dataset_history = []
        state.dataset_payload = {
            **result,
            "csv_text": csv_text,
            "filename": filename,
            "name": "新上传的实验数据",
        }
        return deepcopy(state.dataset_payload)

    def run_workflow(self, owner_id: str, kind: str, topic: str) -> dict[str, Any]:
        state = self.state(owner_id)
        saved_papers = [
            paper for paper in PAPERS if paper["paper_id"] in state.saved_papers
        ]
        if kind == "review":
            note_count = len(state.literature_notes)
            missing_sources = [
                paper["title"] for paper in saved_papers if not paper.get("url")
            ]
            steps = [
                {
                    "label": "读取文献库与阅读笔记",
                    "status": "completed",
                    "detail": f"{len(saved_papers)} 篇收藏论文 · {note_count} 条阅读笔记",
                },
                {
                    "label": "检查来源可核验性",
                    "status": "completed",
                    "detail": (
                        "所有收藏论文都有来源链接"
                        if not missing_sources
                        else f"{len(missing_sources)} 篇缺少来源链接"
                    ),
                },
                {
                    "label": "生成可直接执行的整理清单",
                    "status": "completed",
                    "detail": "按“结论—证据—局限—待核验”形成下一步",
                },
            ]
            tasks = [f"为「{topic}」写清研究问题和交付标准"]
            if saved_papers:
                tasks.append(f"核对 {len(saved_papers)} 篇收藏文献的来源与年份")
            if note_count == 0:
                tasks.append("为至少两篇论文补一条方法或局限笔记")
            else:
                tasks.append("把阅读笔记整理成“结论—证据—局限”表")
        else:
            course_materials = len(state.notes)
            steps = [
                {
                    "label": "读取课程笔记",
                    "status": "completed",
                    "detail": f"{course_materials} 条课程笔记",
                },
                {
                    "label": "定位可复习材料",
                    "status": "completed",
                    "detail": f"{len(state.attempt_history)} 次真实作答可回看",
                },
                {
                    "label": "生成核验清单",
                    "status": "completed",
                    "detail": "只从已有记录生成下一步",
                },
            ]
            tasks = [
                f"列出「{topic}」已经掌握和仍然模糊的知识点",
                "从最近错题中挑一道重做并口述解题理由",
                "把课程笔记中最不确定的一条标成待核验",
            ]
        state.workflow_tasks = tasks
        existing_titles = {task["title"] for task in state.tasks}
        for title in tasks:
            if title in existing_titles:
                continue
            state.tasks.insert(
                0,
                {
                    "id": f"task-{len(state.tasks) + 1}",
                    "title": title,
                    "content": f"由 {topic} 的研究工作流创建",
                    "source": "研究 Agent",
                    "status": "open",
                    "created_at": date.today().isoformat(),
                    "due_date": date.today().isoformat(),
                },
            )
        return {
            "status": "completed",
            "topic": topic,
            "steps": steps,
            "created_tasks": tasks,
            "artifact": {
                "title": f"{topic} · 研究草稿",
                "sections": ["研究问题", "方法比较", "证据与结论", "局限与下一步"],
            },
        }

    def clean_csv(
        self,
        owner_id: str,
        csv_text: str,
        operations: list[str],
    ) -> dict[str, Any]:
        rows = list(csv.DictReader(io.StringIO(csv_text.strip())))
        if not rows:
            raise ValueError("CSV 中没有数据行")
        columns = list(rows[0].keys())
        transform_log: list[dict[str, Any]] = []

        if "remove_duplicates" in operations:
            before = len(rows)
            seen: set[tuple[str, ...]] = set()
            unique_rows = []
            for row in rows:
                signature = tuple((row.get(column) or "").strip() for column in columns)
                if signature not in seen:
                    seen.add(signature)
                    unique_rows.append(row)
            rows = unique_rows
            transform_log.append(
                {
                    "operation": "remove_duplicates",
                    "affected_rows": before - len(rows),
                }
            )

        if "fill_missing_mean" in operations:
            affected = 0
            for column in columns:
                numeric: list[float] = []
                for row in rows:
                    raw = (row.get(column) or "").strip()
                    try:
                        numeric.append(float(raw))
                    except ValueError:
                        continue
                if not numeric:
                    continue
                replacement = mean(numeric)
                for row in rows:
                    if not (row.get(column) or "").strip():
                        row[column] = f"{replacement:.2f}"
                        affected += 1
            transform_log.append(
                {
                    "operation": "fill_missing_mean",
                    "affected_rows": affected,
                }
            )

        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
        cleaned_text = output.getvalue()
        result = self.profile_csv(cleaned_text)
        result["csv_text"] = cleaned_text
        state = self.state(owner_id)
        state.dataset_version += 1
        result["version"] = state.dataset_version
        result["transform_log"] = transform_log
        result["assumptions"] = [
            "均值填充只用于数值列",
            "去重按整行完全相同判断",
            "清洗结果保留为新的数据版本",
        ]
        state.dataset_history.append(
            {
                "version": result["version"],
                "operations": deepcopy(transform_log),
            }
        )
        state.dataset_payload = {
            **result,
            "filename": state.dataset_payload.get("filename", "experiment.csv")
            if state.dataset_payload
            else "experiment.csv",
            "name": "清洗后的实验数据",
        }
        return deepcopy(state.dataset_payload)

    def start_focus(
        self,
        owner_id: str,
        task_title: str,
        planned_minutes: int = 25,
    ) -> dict[str, Any]:
        state = self.state(owner_id)
        state.focus_started_at = datetime.now().astimezone().isoformat(timespec="seconds")
        state.focus_task = task_title
        state.focus_planned_minutes = planned_minutes
        return {
            "status": "running",
            "started_at": state.focus_started_at,
            "task": state.focus_task,
            "planned_minutes": state.focus_planned_minutes,
        }

    def stop_focus(self, owner_id: str, elapsed_seconds: int) -> dict[str, Any]:
        state = self.state(owner_id)
        if not state.focus_started_at:
            raise ValueError("当前没有正在进行的专注")
        added_minutes = max(0, elapsed_seconds // 60)
        state.focus_minutes += added_minutes
        task_title = state.focus_task
        started_at = state.focus_started_at
        planned_minutes = state.focus_planned_minutes
        session = {
            "session_id": f"focus-{len(state.focus_sessions) + 1}",
            "task": task_title,
            "phase": "focus",
            "started_at": started_at,
            "ended_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "planned_minutes": planned_minutes,
            "actual_minutes": added_minutes,
        }
        state.focus_sessions.insert(0, session)
        state.focus_started_at = None
        state.focus_task = ""
        return {
            "status": "completed",
            "added_minutes": added_minutes,
            "focus_minutes": state.focus_minutes,
            "task": task_title,
            "session": session,
        }

    def create_career_project(self, owner_id: str, title: str) -> dict[str, Any]:
        state = self.state(owner_id)
        evidence = []
        for note in state.notes[:3]:
            evidence.append(
                {
                    "kind": "note",
                    "title": note["title"],
                    "source": note["source"],
                }
            )
        for attempt in state.attempt_history[:3]:
            evidence.append(
                {
                    "kind": "attempt",
                    "title": f"{attempt['topic']}诊断题",
                    "source": f"作答记录 {attempt['attempt_id']}",
                }
            )
        for task in state.tasks:
            if task.get("source") == "课程":
                evidence.append(
                    {
                        "kind": "task",
                        "title": task["title"],
                        "source": task.get("source", "今日任务"),
                    }
                )
        if not evidence:
            raise ValueError("先完成一条学习记录，才能生成有证据的项目")
        bullets = [
            f"围绕「{title}」整理了 {len(evidence)} 条可追溯的学习证据。",
            "将课程资料、作答记录与下一步任务连接为可复盘的学习闭环。",
            "保留来源与原始记录，避免把生成文案当作未经核验的成果。",
        ]
        project = {
            "project_id": f"project-{len(state.career_projects) + 1}",
            "title": title,
            "evidence_count": len(evidence),
            "evidence": evidence,
            "bullets": bullets,
            "status": "draft",
        }
        state.career_projects.insert(0, project)
        return {"project": project}

    def project_snapshot(self, state: GuestDemoState) -> dict[str, Any]:
        evidence: list[dict[str, Any]] = []
        for note in state.notes:
            evidence.append(
                {
                    "id": note["id"],
                    "kind": "course_note",
                    "title": note["title"],
                    "source": note["source"],
                    "created_at": note["created_at"],
                }
            )
        for paper in PAPERS:
            if paper["paper_id"] in state.saved_papers:
                evidence.append(
                    {
                        "id": paper["paper_id"],
                        "kind": "paper",
                        "title": paper["title"],
                        "source": paper["url"],
                        "created_at": date.today().isoformat(),
                    }
                )
        for note in state.literature_notes:
            paper = next(
                (item for item in PAPERS if item["paper_id"] == note["paper_id"]),
                None,
            )
            evidence.append(
                {
                    "id": note["note_id"],
                    "kind": "paper_note",
                    "title": f"{paper['title'] if paper else note['paper_id']} · 阅读笔记",
                    "source": paper["url"] if paper else note["paper_id"],
                    "created_at": note["created_at"],
                }
            )
        for attempt in state.attempt_history:
            question = next(
                (
                    item
                    for item in [*QUESTIONS, *state.custom_questions]
                    if item["id"] == attempt["question_id"]
                ),
                None,
            )
            evidence.append(
                {
                    "id": attempt["attempt_id"],
                    "kind": "attempt",
                    "title": f"{attempt['topic']} · {'答对' if attempt['correct'] else '答错'}",
                    "source": question["citation"] if question else "练习记录",
                    "created_at": attempt["attempted_at"],
                }
            )
        for item in state.review_queue.values():
            evidence.append(
                {
                    "id": f"review-{item['question_id']}",
                    "kind": "review",
                    "title": f"{item['topic']} · 待复习",
                    "source": item["citation"],
                    "created_at": item["due_date"],
                }
            )
        dataset = state.dataset_payload
        evidence.append(
            {
                "id": "dataset-active",
                "kind": "data",
                "title": dataset["name"] if dataset else "注意力实验数据",
                "source": (
                    f"{dataset.get('filename', 'experiment.csv')} · V{state.dataset_version}"
                    if dataset
                    else f"experiment.csv · V{state.dataset_version}"
                ),
                "created_at": date.today().isoformat(),
            }
        )
        edges = []
        for attempt in state.attempt_history:
            if attempt["question_id"] in state.review_queue:
                edges.append(
                    {
                        "from": attempt["attempt_id"],
                        "to": f"review-{attempt['question_id']}",
                        "relation": "答错后进入复习",
                    }
                )
        for note in state.literature_notes:
            edges.append(
                {
                    "from": note["paper_id"],
                    "to": note["note_id"],
                    "relation": "论文产生阅读笔记",
                }
            )
        return {
            "project_id": "project-course-research",
            "title": "多模态学习中的教育应用",
            "goal": "把课程资料、论文证据与实验数据整理成可核验的课程研究项目。",
            "evidence_count": len(evidence),
            "evidence": evidence,
            "edges": edges,
            "artifacts": [
                *[
                    {
                        "kind": "study_pack",
                        "title": pack["title"],
                        "source": pack["citations"][0]["citation"],
                    }
                    for pack in state.study_packs
                ],
                *[
                    {
                        "kind": "workflow_task",
                        "title": task,
                        "source": "研究 Agent",
                    }
                    for task in state.workflow_tasks
                ],
                *[
                    {
                        "kind": "career_project",
                        "title": project["title"],
                        "source": f"{project['evidence_count']} 条项目证据",
                    }
                    for project in state.career_projects
                ],
            ],
            "gaps": [
                "课程资料与论文尚未形成同一结论下的直接对照",
                "实验数据样本量有限，不能据此推断普遍因果",
                "部分资料结论仍需通过更多来源复核",
            ],
        }

    def project_report(self, owner_id: str) -> str:
        state = self.state(owner_id)
        project = self.project_snapshot(state)
        lines = [
            "# NovaFlow 项目报告",
            "",
            f"## {project['title']}",
            "",
            project["goal"],
            "",
            "## 证据清单",
            "",
        ]
        for item in project["evidence"]:
            lines.append(f"- **{item['kind']}** · {item['title']} · 来源：{item['source']}")
        lines.extend(["", "## 学习与复习记录", ""])
        if state.attempt_history:
            for attempt in state.attempt_history:
                lines.append(
                    f"- {attempt['topic']}：{'答对' if attempt['correct'] else '答错'}，"
                    f"下次复习 {attempt['next_review_date']}"
                )
        else:
            lines.append("- 尚无作答记录")
        lines.extend(["", "## 数据与产物", ""])
        lines.append(
            f"- 数据集版本 V{state.dataset_version}，"
            f"清洗记录 {len(state.dataset_history)} 条"
        )
        for artifact in project["artifacts"]:
            lines.append(f"- {artifact['title']} · {artifact['source']}")
        lines.extend(["", "## 局限", ""])
        for gap in project["gaps"]:
            lines.append(f"- {gap}")
        lines.extend(
            [
                "",
                "> 本报告由当前匿名学习记录生成。示例数据不能替代真实实验结论。",
            ]
        )
        return "\n".join(lines)


def _pearson(xs: list[float], ys: list[float]) -> float | None:
    size = min(len(xs), len(ys))
    if size < 2:
        return None
    xs, ys = xs[:size], ys[:size]
    mx, my = mean(xs), mean(ys)
    numerator = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    denominator = math.sqrt(
        sum((x - mx) ** 2 for x in xs) * sum((y - my) ** 2 for y in ys)
    )
    return numerator / denominator if denominator else None
