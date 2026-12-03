from __future__ import annotations

import base64
import io
import json
import shutil
import sqlite3
import threading
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from PIL import Image

from app.exambank.models import QuestionDraft


SEED_VERSION = "judge-demo-2026-11-30-v3"
ANCHOR_DATE = date(2026, 11, 30)
_LOCK = threading.RLock()


def _pdf_bytes(title: str, lines: list[str], *, pages: int = 1) -> bytes:
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.pdfgen import canvas

    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    buffer = io.BytesIO()
    document = canvas.Canvas(buffer)
    for page in range(pages):
        document.setFont("STSong-Light", 18)
        document.drawString(58, 800, f"{title} · 第 {page + 1} 页")
        document.setFont("STSong-Light", 12)
        y = 764
        for line in lines:
            for start in range(0, len(line), 38):
                document.drawString(58, y, line[start : start + 38])
                y -= 24
                if y < 64:
                    break
            if y < 64:
                break
        document.showPage()
    document.save()
    return buffer.getvalue()


def _text_png(path: Path, title: str, lines: list[str]) -> None:
    import pymupdf

    path.parent.mkdir(parents=True, exist_ok=True)
    source = pymupdf.open(stream=_pdf_bytes(title, lines), filetype="pdf")
    try:
        pixmap = source[0].get_pixmap(matrix=pymupdf.Matrix(1.7, 1.7), alpha=False)
        pixmap.save(str(path))
    finally:
        source.close()


def _image_data_url(path: Path) -> str:
    mime = "image/png"
    return f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode('ascii')}"


def _ensure_question_image(base: Path, name: str, title: str, lines: list[str]) -> Path:
    path = base / name
    if not path.is_file():
        _text_png(path, title, lines)
    return path


def _seed_marker(path: Path, owner_id: str) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as db:
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS judge_demo_seed_runs(
                owner_id TEXT PRIMARY KEY,
                seed_version TEXT NOT NULL,
                status TEXT NOT NULL,
                seeded_at TEXT NOT NULL
            )
            """
        )
        existing = db.execute(
            "SELECT seed_version, status FROM judge_demo_seed_runs WHERE owner_id = ?",
            (owner_id,),
        ).fetchone()
        if existing is not None:
            if existing[1] == "complete" and existing[0] == SEED_VERSION:
                return "skip"
            db.execute(
                "UPDATE judge_demo_seed_runs SET seed_version = ?, status = 'running', "
                "seeded_at = ? WHERE owner_id = ?",
                (SEED_VERSION, datetime.now(timezone.utc).isoformat(), owner_id),
            )
            db.commit()
            return "upgrade"
        db.execute(
            "INSERT INTO judge_demo_seed_runs "
            "(owner_id, seed_version, status, seeded_at) VALUES (?, ?, 'running', ?)",
            (owner_id, SEED_VERSION, datetime.now(timezone.utc).isoformat()),
        )
        db.commit()
    return "seed"


def _complete_marker(path: Path, owner_id: str) -> None:
    with sqlite3.connect(path) as db:
        db.execute(
            "UPDATE judge_demo_seed_runs SET status = 'complete', seeded_at = ? "
            "WHERE owner_id = ?",
            (datetime.now(timezone.utc).isoformat(), owner_id),
        )


def _clear_marker(path: Path, owner_id: str) -> None:
    with sqlite3.connect(path) as db:
        db.execute(
            "DELETE FROM judge_demo_seed_runs WHERE owner_id = ? AND status = 'running'",
            (owner_id,),
        )


def _seed_learning(container: Any, owner: str) -> dict[str, Any]:
    store = container.learning_store
    result: dict[str, Any] = {}

    existing_tasks = {task["title"]: task for task in store.list_tasks(owner)}
    task_specs = [
        {
            "title": "完成离散数学第三章集合关系作业",
            "detail": "完成教材第 3-6、3-9 题，并把错因整理到错题本。",
            "duration_min": 60,
            "priority": "high",
            "start_date": "2026-11-30",
            "due_date": "2026-11-30",
        },
        {
            "title": "复习二叉树与遍历",
            "detail": "手写前序、中序、后序和层序遍历，再做 2 道在线练习。",
            "duration_min": 45,
            "priority": "high",
            "start_date": "2026-11-30",
            "due_date": "2026-11-30",
        },
        {
            "title": "整理 RAG 证据追溯文献",
            "detail": "比较 RAG、Self-RAG 与 Lost in the Middle 的检索和证据策略。",
            "duration_min": 50,
            "priority": "medium",
            "start_date": "2026-11-29",
            "due_date": "2026-12-01",
        },
        {
            "title": "运行 C++ 奇偶判断实验",
            "detail": "检查负数、零和普通正整数的输出。",
            "duration_min": 35,
            "priority": "medium",
            "start_date": "2026-11-30",
            "due_date": "2026-12-01",
        },
        {
            "title": "完成学术英语摘要改写",
            "detail": "压缩到 120 词，保留研究问题、方法、结果和局限。",
            "duration_min": 40,
            "priority": "low",
            "start_date": "2026-11-28",
            "due_date": "2026-11-30",
        },
        {
            "title": "准备数字逻辑实验报告",
            "detail": "补齐真值表、卡诺图和组合逻辑仿真截图。",
            "duration_min": 70,
            "priority": "medium",
            "start_date": "2026-11-27",
            "due_date": "2026-11-29",
        },
    ]
    missing = [item for item in task_specs if item["title"] not in existing_tasks]
    created_tasks = store.create_tasks(owner, missing) if missing else []
    all_tasks = store.list_tasks(owner)
    completed_titles = {
        "整理 RAG 证据追溯文献",
        "完成学术英语摘要改写",
        "准备数字逻辑实验报告",
    }
    for index, task in enumerate(all_tasks):
        if task["title"] in completed_titles:
            store.update_task(
                task["id"],
                owner,
                {
                    "status": "completed",
                    "actual_min": [48, 36, 76][index % 3],
                },
            )
    result["tasks"] = len(store.list_tasks(owner))

    library = next(
        (
            item
            for item in store.list_libraries(owner)
            if item["name"] == "离散数学易错题"
        ),
        None,
    ) or store.create_library(owner, "离散数学易错题", "离散数学")
    existing_questions = {
        item["question_text"]: item
        for item in store.list_questions(owner, library["id"])
    }
    learning_question_specs = [
        (
            "判断集合 $A=\\{1,2,3\\}$ 上的关系 $R$ 是否具有自反性、对称性和传递性。",
            "先检查所有 (a,a) 是否属于 R，再检查有序对的反向和复合关系。",
            "集合关系",
            "relations.png",
        ),
        (
            "求模 2 同余关系在集合 $\\{1,2,3,4\\}$ 上形成的商集。",
            "商集为 {{1,3},{2,4}}，奇数和偶数各形成一个等价类。",
            "等价关系",
            "equivalence.png",
        ),
        (
            "Warshall 算法求传递闭包的时间复杂度是多少？",
            "O(n³)，算法通过三重循环逐步扩展可达关系。",
            "关系闭包",
            "warshall.png",
        ),
        (
            "完全图 $K_6$ 的边数和每个顶点的度数分别是多少？",
            "边数为 15，每个顶点度数为 5。",
            "图论",
            "complete-graph.png",
        ),
    ]
    image_root = container.settings.learning_images_path / owner
    created_learning_questions = []
    for text, answer, point, image_name in learning_question_specs:
        if text in existing_questions:
            created_learning_questions.append(existing_questions[text])
            continue
        image_path = _ensure_question_image(
            image_root,
            image_name,
            "离散数学错题示例",
            [text, answer],
        )
        created_learning_questions.append(
            store.create_question(
                library_id=library["id"],
                owner_id=owner,
                question_text=text,
                image_path=str(image_path),
                options=[],
                reference_answer=answer,
                analysis=answer,
                knowledge_points=point,
                difficulty="medium",
            )
        )
    for index, question in enumerate(created_learning_questions[:3]):
        if store.list_recent_attempts(owner, limit=200):
            existing_attempt_ids = {
                item["id"] for item in store.list_recent_attempts(owner, limit=200)
            }
        else:
            existing_attempt_ids = set()
        if not any(
            item.get("question_id") == question["id"]
            for item in store.list_recent_attempts(owner, limit=200)
        ):
            correct = index == 0
            store.create_attempt(
                question_id=question["id"],
                owner_id=owner,
                answer_text="" if correct else "只检查了部分元素。",
                correctness="correct" if correct else "incorrect",
                score=1.0 if correct else 0.3,
                feedback={
                    "correctness": "correct" if correct else "incorrect",
                    "feedback": (
                        "关系性质判断完整，继续保持。"
                        if correct
                        else "需要逐项检查自反、对称、传递和反对称定义。"
                    ),
                    "reference_answer": question["reference_answer"],
                },
                client_event_id=f"judge-learning-attempt-{index}",
            )
            store.update_question_review(
                question["id"],
                owner,
                due="2026-11-29" if index else "2026-12-03",
                streak=0 if index else 1,
                reviewed_at="2026-11-28T20:15:00+08:00",
            )
    result["wrong_book"] = library["id"]
    result["wrong_questions"] = len(created_learning_questions)

    courses = [
        {
            "name": "数据结构与算法",
            "teacher": "周老师",
            "course_code": "CS203",
            "location": "博远楼 A302",
            "weekday": 1,
            "start_time": "08:00",
            "end_time": "09:40",
            "weeks": "1-16周",
            "assignment": "第 8 周：图与最短路径作业",
            "color": "#2f6f78",
            "credits": 4,
        },
        {
            "name": "离散数学",
            "teacher": "沈老师",
            "course_code": "CS205",
            "location": "博远楼 B107",
            "weekday": 2,
            "start_time": "10:00",
            "end_time": "11:40",
            "weeks": "1-16周",
            "assignment": "第三章：集合、关系和函数",
            "color": "#7a6aa8",
            "credits": 3,
        },
        {
            "name": "学术英语",
            "teacher": "Linda Chen",
            "course_code": "EN204",
            "location": "文科楼 214",
            "weekday": 3,
            "start_time": "14:00",
            "end_time": "15:40",
            "weeks": "1-12周",
            "assignment": "Research abstract revision",
            "color": "#c78c49",
            "credits": 2,
        },
        {
            "name": "数字逻辑实验",
            "teacher": "陆老师",
            "course_code": "CS207L",
            "location": "工程训练中心 305",
            "weekday": 4,
            "start_time": "15:00",
            "end_time": "17:30",
            "weeks": "3-16周",
            "assignment": "组合逻辑电路实验",
            "color": "#4e8b69",
            "credits": 1,
        },
    ]
    existing_courses = {item["name"] for item in store.list_courses(owner)}
    for course in courses:
        if course["name"] not in existing_courses:
            store.create_course(owner, course)
    result["courses"] = len(store.list_courses(owner))

    exams = [
        {
            "course_name": "离散数学",
            "exam_date": "2026-12-08",
            "start_time": "09:00",
            "end_time": "11:00",
            "location": "博远楼 B107",
            "seat_number": "22",
            "note": "重点复习关系闭包、图论和组合计数。",
        },
        {
            "course_name": "数据结构与算法",
            "exam_date": "2026-12-15",
            "start_time": "14:00",
            "end_time": "16:00",
            "location": "博远楼 A302",
            "seat_number": "18",
            "note": "闭卷，允许携带一张手写 A4 公式表。",
        },
    ]
    existing_exams = {(item["course_name"], item["exam_date"]) for item in store.list_exams(owner)}
    for exam in exams:
        if (exam["course_name"], exam["exam_date"]) not in existing_exams:
            store.create_exam(owner, exam)

    academic_events = [
        {
            "title": "大学英语四级模拟考",
            "start_date": "2026-12-05",
            "end_date": "2026-12-05",
            "start_time": "18:30",
            "end_time": "20:30",
            "kind": "exam",
            "note": "携带学生证和耳机。",
        },
        {
            "title": "数据结构课程设计开题",
            "start_date": "2026-12-02",
            "end_date": "2026-12-02",
            "kind": "deadline",
            "note": "提交一页选题说明和系统模块图。",
        },
        {
            "title": "计算机学院创新项目展示",
            "start_date": "2026-12-12",
            "end_date": "2026-12-12",
            "start_time": "13:30",
            "kind": "event",
            "note": "准备 5 分钟现场演示与 3 分钟答辩。",
        },
    ]
    if not store.list_academic_events(owner):
        store.create_academic_events(owner, academic_events)

    if len(store.recent_focus(owner, limit=5)) < 3:
        for minutes in (25, 45, 30):
            focus = store.start_focus(owner, None, minutes)
            store.stop_focus(
                focus["id"],
                owner,
                True,
                elapsed_seconds=minutes * 60,
            )
    store.record_activity(owner, 86 * 60)

    if not store.list_ai_conversations(owner):
        conversation = store.create_ai_conversation(owner, "示例：Dijkstra 为什么不能处理负权边")
        store.append_ai_message(
            conversation["id"],
            owner,
            "user",
            "为什么 Dijkstra 算法不能处理负权边？请用一个具体图说明。",
        )
        store.append_ai_message(
            conversation["id"],
            owner,
            "assistant",
            "Dijkstra 的核心假设是：从当前未访问节点中选出的最小距离节点，其距离已经最终确定。负权边会破坏这个前提。\n\n例如 A→B=2，A→C=5，C→B=-4。算法先确定 B=2，但之后通过 C 可以得到 1。因为算法不会回头修正已经“确定”的节点，所以答案会错误。",
        )
        conversation = store.create_ai_conversation(owner, "示例：怎样设计 RAG 的证据追溯表")
        store.append_ai_message(
            conversation["id"],
            owner,
            "user",
            "我要比较三篇 RAG 论文的方法和局限，证据矩阵应该包含哪些列？",
        )
        store.append_ai_message(
            conversation["id"],
            owner,
            "assistant",
            "建议至少包含：论文、研究问题、检索来源、生成模型、训练/推理方式、评价数据、主要结果、证据页码、局限。每条结论都保留原文页码，避免把综述性判断误写成论文原始结论。",
        )
    return result


def _seed_library(container: Any, owner: str) -> dict[str, Any]:
    service = container.library
    existing = {item["filename"]: item for item in service.list_documents(owner)}
    result: dict[str, Any] = {}

    pdf_name = "离散数学第三章讲义.pdf"
    if pdf_name not in existing:
        pages = [
            [
                "第三章 集合、关系与函数",
                "3.1 集合的基本运算：并、交、差与补集。",
                "例：A = {1,2,3}，B = {2,3,4}，则 A∩B = {2,3}。",
                "集合恒等式可以通过元素归属证明。",
            ],
            [
                "3.2 二元关系",
                "关系 R ⊆ A × A，可以用有序对集合或有向图表示。",
                "自反性：对每个 a∈A，(a,a)∈R。",
                "对称性：若 (a,b)∈R，则 (b,a)∈R。",
            ],
            [
                "3.3 等价关系与划分",
                "同时满足自反、对称和传递的关系称为等价关系。",
                "等价类构成集合的一个划分。",
                "例：模 3 同余关系把整数分成三个等价类。",
            ],
        ]
        buffer = io.BytesIO()
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.cidfonts import UnicodeCIDFont
        from reportlab.pdfgen import canvas

        pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
        document = canvas.Canvas(buffer)
        for page_lines in pages:
            title = page_lines[0]
            lines = page_lines[1:]
            document.setFont("STSong-Light", 18)
            document.drawString(58, 800, title)
            document.setFont("STSong-Light", 12)
            y = 756
            for line in lines:
                document.drawString(58, y, line)
                y -= 28
            document.showPage()
        document.save()
        existing[pdf_name] = service.ingest(
            owner,
            filename=pdf_name,
            kind="course",
            content_base64=base64.b64encode(buffer.getvalue()).decode("ascii"),
        )

    markdown_name = "数据结构课堂笔记.md"
    if markdown_name not in existing:
        markdown = (
            "# 数据结构第 8 周课堂笔记\n\n"
            "## 二叉树遍历\n\n"
            "前序：根 → 左 → 右；中序：左 → 根 → 右；后序：左 → 右 → 根。\n\n"
            "## 最短路径\n\n"
            "Dijkstra 适用于非负权图；Bellman-Ford 可以处理负权边并检测负环。\n\n"
            "## 复习提示\n\n"
            "优先掌握邻接表、优先队列和松弛操作。\n"
        )
        existing[markdown_name] = service.ingest(
            owner,
            filename=markdown_name,
            kind="note",
            content_base64=base64.b64encode(markdown.encode("utf-8")).decode("ascii"),
        )

    writing_name = "Academic-Writing-Checklist.txt"
    if writing_name not in existing:
        writing = (
            "Academic Writing Checklist\n\n"
            "1. State the research question in one sentence.\n"
            "2. Separate method, result, and interpretation.\n"
            "3. Keep every citation traceable to a source.\n"
            "4. Report limitations without hiding negative results.\n"
        )
        existing[writing_name] = service.ingest(
            owner,
            filename=writing_name,
            kind="article",
            content_base64=base64.b64encode(writing.encode("utf-8")).decode("ascii"),
        )

    pdf_document = existing[pdf_name]
    annotations = service.store.list_annotations(owner, pdf_document["document_id"])
    if not annotations:
        block = pdf_document["blocks"][1]
        quote = "关系 R ⊆ A × A"
        start = max(0, block["text"].find(quote))
        service.add_annotation(
            owner,
            pdf_document["document_id"],
            page=block.get("page") or 2,
            quote=quote,
            note="关系和有序对集合是一一对应的，复习时把关系图与矩阵表示联系起来。",
            style="note",
            block_index=block["index"],
            start_offset=start,
            end_offset=start + len(quote),
        )
        service.add_annotation(
            owner,
            pdf_document["document_id"],
            page=block.get("page") or 2,
            quote="对称性：若 (a,b)∈R，则 (b,a)∈R。",
            note="",
            style="highlight",
            color="#fbeaa8",
            block_index=block["index"],
            start_offset=max(0, block["text"].find("对称性")),
            end_offset=max(0, block["text"].find("对称性")) + len("对称性：若 (a,b)∈R，则 (b,a)∈R。"),
        )
    container.learning_store.record_reading_page(
        owner,
        pdf_document["document_id"],
        2,
        char_count=520,
    )
    result["documents"] = service.list_documents(owner)
    return result


def _seed_exambank(container: Any, owner: str) -> dict[str, Any]:
    store = container.exam_store
    image_root = container.settings.learning_images_path / owner
    image_root.mkdir(parents=True, exist_ok=True)
    question_specs = [
        (
            "分析集合 $A=\\{1,2,3\\}$ 上关系 $R$ 的自反性、对称性、传递性与反对称性。",
            ["自反且对称", "自反且传递", "反对称但不传递", "以上都不正确"],
            "需要逐项检查有序对是否满足四种关系性质。",
            ["集合关系", "关系性质"],
            "medium",
            "relations.png",
            ["关系 R={(1,1),(1,2),(2,1),(2,2),(3,3)}", "判断 R 是否自反、对称、传递。"],
        ),
        (
            "设 $P=\\{1,2,3,4\\}$，关系 $R$ 为模 2 同余，求商集 $P/R$。",
            ["{{1,2},{3,4}}", "{{1,3},{2,4}}", "{{1},{2,3,4}}", "{{1,2,3,4}}"],
            "模 2 同余把奇数和偶数分别划入同一个等价类。",
            ["等价关系", "商集"],
            "medium",
            "equivalence.png",
            ["模 2 同余关系", "求商集 P/R。"],
        ),
        (
            "在含 6 个顶点的完全图 $K_6$ 中，边数是多少？",
            ["12", "15", "18", "30"],
            "完全图 K_n 的边数为 n(n-1)/2，因此 K_6 有 15 条边。",
            ["图论", "完全图"],
            "easy",
            "complete-graph.png",
            ["完全图 K6", "求边数与每个顶点的度数。"],
        ),
        (
            "对关系 $R$ 求传递闭包时，Warshall 算法的时间复杂度是？",
            ["O(n)", "O(n log n)", "O(n²)", "O(n³)"],
            "Warshall 使用三重循环，时间复杂度为 O(n³)。",
            ["关系闭包", "算法复杂度"],
            "hard",
            "warshall.png",
            ["Warshall 传递闭包算法", "分析时间复杂度。"],
        ),
    ]

    existing_wrong = store.list_questions(owner, kind="wrong", limit=200)["items"]
    existing_texts = {item["question_text"] for item in existing_wrong}
    wrong_questions = list(existing_wrong)
    for text, options, answer, points, difficulty, image_name, image_lines in question_specs:
        if text in existing_texts:
            continue
        image_path = _ensure_question_image(
            image_root,
            image_name,
            "离散数学错题示例",
            image_lines,
        )
        wrong_questions.append(
            store.create_question(
                owner,
                "wrong",
                QuestionDraft(
                    question_text=text,
                    options=options,
                    reference_answer=answer,
                    analysis=answer,
                    knowledge_points=points,
                    error_types=["概念混淆"] if difficulty != "easy" else ["审题"],
                    difficulty=difficulty,
                    question_type="single_choice" if options else "short_answer",
                    source="第三章课堂练习",
                    source_page="p.2",
                    media=[
                        {
                            "kind": "image",
                            "path": str(image_path),
                            "role": "question",
                        }
                    ],
                ),
            )
        )

    collection = next(
        (
            item
            for item in store.list_bank_collections(owner)
            if item["name"] == "数据结构训练题库"
        ),
        None,
    ) or store.create_bank_collection(owner, "数据结构训练题库")
    bank_specs = [
        (
            "已知二叉树的前序遍历为 ABDECF，中序遍历为 DBEACF，求后序遍历。",
            "后序遍历为 DEBFCA。",
            "由前序确定根 A，中序区分左右子树，再递归还原。",
            ["二叉树", "遍历"],
            "medium",
        ),
        (
            "一个包含 n 个节点的平衡二叉搜索树，查找操作的最坏时间复杂度是多少？",
            "O(log n)。",
            "平衡树把高度控制在 O(log n)，因此查找路径长度也是 O(log n)。",
            ["二叉搜索树", "复杂度"],
            "easy",
        ),
        (
            "开放寻址哈希表在负载因子过高时为什么需要扩容？",
            "冲突概率和探测长度会快速增加，导致查找、插入和删除性能退化。",
            "负载因子接近 1 时，线性探测容易形成长簇，平均探测次数显著上升。",
            ["哈希表", "开放寻址"],
            "medium",
        ),
        (
            "Dijkstra 算法为什么不能直接处理负权边？",
            "算法基于“当前最小距离已最终确定”的贪心前提，负权边可能在之后提供更短路径。",
            "应使用 Bellman-Ford 等允许负权边的算法。",
            ["最短路径", "Dijkstra"],
            "hard",
        ),
        (
            "用两个栈实现队列时，入队和均摊出队的时间复杂度分别是多少？",
            "入队 O(1)，均摊出队 O(1)。",
            "每个元素最多在两个栈之间各移动一次。",
            ["栈", "队列", "均摊分析"],
            "medium",
        ),
        (
            "B+ 树为什么适合磁盘数据库索引？",
            "树高低、节点扇出大，数据集中在叶节点，适合按页读取和范围查询。",
            "B+ 树的非叶节点只存键和指针，能减少磁盘 I/O 并保持范围扫描连续。",
            ["B+树", "数据库索引"],
            "hard",
        ),
    ]
    existing_bank = store.list_questions(owner, kind="bank", limit=200)["items"]
    existing_bank_texts = {item["question_text"] for item in existing_bank}
    bank_questions = list(existing_bank)
    for text, answer, analysis, points, difficulty in bank_specs:
        if text in existing_bank_texts:
            continue
        bank_questions.append(
            store.create_question(
                owner,
                "bank",
                QuestionDraft(
                    question_text=text,
                    reference_answer=answer,
                    analysis=analysis,
                    knowledge_points=points,
                    error_types=[],
                    difficulty=difficulty,
                    question_type="short_answer",
                    source="数据结构期末复习",
                    tags=[f"题库:{collection['name']}"],
                ),
            )
        )

    for index, question in enumerate(wrong_questions[:3]):
        event_id = f"judge-demo-learning-attempt-{index}"
        if store.list_attempts(owner, question_id=question["id"], limit=10):
            continue
        correct = index == 0
        store.create_attempt(
            owner_id=owner,
            question_id=question["id"],
            answer_text="先检查有序对，再逐项判断关系性质。" if correct else "只检查了部分元素。",
            is_correct=correct,
            score=1.0 if correct else 0.35,
            error_type="" if correct else "漏判关系性质",
            source="judge-demo",
            event_id=event_id,
        )

    for index, question in enumerate(bank_questions[:4]):
        if store.list_attempts(owner, question_id=question["id"], limit=5):
            continue
        correct = index in {0, 2}
        store.create_attempt(
            owner_id=owner,
            question_id=question["id"],
            answer_text="完成推导并检查复杂度。" if correct else "思路方向不完整。",
            is_correct=correct,
            score=1.0 if correct else 0.4,
            error_type="" if correct else "过程不完整",
            source="judge-demo",
            event_id=f"judge-demo-bank-attempt-{index}",
        )

    with sqlite3.connect(container.settings.exams_db_path) as db:
        ids = [item["id"] for item in bank_questions[:2]]
        if ids:
            db.execute(
                "UPDATE exam_bank_questions SET next_review_at = ? "
                f"WHERE owner_id = ? AND id IN ({','.join('?' for _ in ids)})",
                ("2026-11-29T09:00:00+08:00", owner, *ids),
            )
    return {
        "wrong_questions": len(wrong_questions),
        "bank_questions": len(bank_questions),
        "collection": collection,
    }


def _seed_literature(container: Any, owner: str) -> dict[str, Any]:
    service = container.literature
    papers = [
        {
            "filename": "RAG-Knowledge-Intensive-NLP.pdf",
            "title": "Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks",
            "authors": ["Patrick Lewis", "Ethan Perez", "Aleksandra Piktus"],
            "year": 2020,
            "venue": "NeurIPS",
            "source_url": "https://arxiv.org/abs/2005.11401",
            "tags": ["RAG", "Retrieval", "Evidence"],
            "domain": "检索增强生成 · 知识密集任务",
            "abstract": "RAG combines a dense retriever with a sequence-to-sequence generator and conditions generation on retrieved documents.",
            "method": "Dense retrieval plus conditional generation with a shared knowledge index.",
            "evidence": "Grounds generation in retrieved passages and improves knowledge-intensive task performance.",
            "limitation": "Retrieval errors can propagate into the generated answer.",
            "quote": "Retrieval-Augmented Generation combines parametric and non-parametric memory.",
        },
        {
            "filename": "Self-RAG.pdf",
            "title": "Self-RAG: Learning to Retrieve, Generate, and Critique through Self-Reflection",
            "authors": ["Akari Asai", "Zeqiu Wu", "Yizhong Wang"],
            "year": 2023,
            "venue": "ICLR",
            "source_url": "https://arxiv.org/abs/2310.11511",
            "tags": ["Self-RAG", "Reflection", "Evidence"],
            "domain": "自适应检索 · 自我反思",
            "abstract": "Self-RAG trains a language model to decide when to retrieve and to critique relevance, support, and usefulness.",
            "method": "Reflection tokens coordinate retrieval and generation at inference time.",
            "evidence": "Improves factuality and citation support compared with unconditional retrieval.",
            "limitation": "Adds inference overhead and depends on reliable critique signals.",
            "quote": "Self-RAG learns to retrieve, generate, and critique through reflection tokens.",
        },
        {
            "filename": "Lost-in-the-Middle.pdf",
            "title": "Lost in the Middle: How Language Models Use Long Contexts",
            "authors": ["Nelson F. Liu", "Kevin Lin", "John Hewitt"],
            "year": 2023,
            "venue": "TACL",
            "source_url": "https://arxiv.org/abs/2307.03172",
            "tags": ["Long Context", "Evaluation", "RAG"],
            "domain": "长上下文 · 检索证据利用",
            "abstract": "Language models use information at the beginning and end of long contexts more reliably than information in the middle.",
            "method": "Controlled position experiments on multi-document question answering.",
            "evidence": "Relevant evidence in the middle of long contexts is often underused.",
            "limitation": "Results depend on model family, prompt format, and task.",
            "quote": "Performance is often highest when relevant information occurs at the beginning or end of the input context.",
        },
    ]
    existing_by_title: dict[str, dict[str, Any]] = {}
    for item in service.bootstrap(owner)["items"]:
        if not item.get("is_local"):
            continue
        title = str(item.get("title") or "").strip()
        if not title:
            continue
        if title in existing_by_title:
            try:
                service.delete_local_paper(owner, item["paper_id"])
            except Exception:
                pass
            continue
        existing_by_title[title] = item
    imported = []
    for paper in papers:
        existing = existing_by_title.get(paper["title"])
        if existing:
            paper_id = existing["paper_id"]
        else:
            text = (
                f"{paper['title']}\n\nAbstract\n{paper['abstract']}\n\n"
                f"Method\n{paper['method']}\n\nEvidence\n{paper['evidence']}\n\n"
                f"Limitations\n{paper['limitation']}\n\n{paper['quote']}\n"
            )
            pdf = _pdf_bytes(paper["title"], text.splitlines())
            result = service.import_local_paper(
                owner,
                filename=paper["filename"],
                content_base64=base64.b64encode(pdf).decode("ascii"),
                metadata={
                    "title": paper["title"],
                    "authors": paper["authors"],
                    "year": paper["year"],
                    "venue": paper["venue"],
                    "tags": paper["tags"],
                    "domain": paper["domain"],
                    "extension": "可用于比较检索质量、证据位置与生成忠实性。",
                    "source_url": paper["source_url"],
                },
            )
            paper_id = result["paper"]["paper_id"]
        imported.append({"paper_id": paper_id, **paper})
        if not service.notes(owner, paper_id=paper_id)["items"]:
            service.add_note(
                owner,
                paper_id=paper_id,
                section="evidence",
                content="这篇文献把检索证据与生成过程连接起来，可以用于比较“是否检索”和“如何使用证据”。",
            )
            service.add_highlight(
                owner,
                paper_id=paper_id,
                quote=paper["quote"],
                start_offset=None,
                end_offset=None,
                color="green",
                note="用于综述证据矩阵的核心观点。",
            )
            service.save_reading_progress(
                owner,
                paper_id=paper_id,
                position_percent=62.0,
                anchor_text=paper["quote"][:40],
            )
            service.set_screening(
                owner,
                paper_id=paper_id,
                status="included",
                reason="与 RAG 证据追溯主题直接相关。",
            )
    collection = next(
        (item for item in service.collections(owner)["items"] if item["name"] == "RAG 证据追溯"),
        None,
    ) or service.create_collection(
        owner,
        name="RAG 证据追溯",
        description="比较检索、反思与长上下文证据利用。",
    )
    for paper in imported:
        try:
            service.add_to_collection(owner, collection["collection_id"], paper["paper_id"])
        except Exception:
            pass
    return {
        "papers": [paper["paper_id"] for paper in imported],
        "collection_id": collection["collection_id"],
    }


def _seed_agent(container: Any, owner: str) -> dict[str, Any]:
    agent = container.agent
    learning_store = container.learning_store
    conversation_id = "judge-demo-cpp-session"
    conversation = learning_store.get_ai_conversation(conversation_id, owner)
    if conversation is None:
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with sqlite3.connect(container.settings.learning_db_path) as db:
            db.execute(
                """
                INSERT INTO learning_ai_conversations(
                    id, owner_id, title, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    conversation_id,
                    owner,
                    "生成 C++ 奇偶判断程序",
                    now,
                    now,
                ),
            )
    conversation = learning_store.get_ai_conversation(conversation_id, owner)
    if conversation is not None and not conversation["messages"]:
        learning_store.append_ai_message(
            conversation_id,
            owner,
            "user",
            "请用 C++ 写一个程序，读取一个整数并判断它是奇数还是偶数。"
            "请加入输入校验，并准备覆盖零、正数、负数和较大整数的测试用例。",
        )
        learning_store.append_ai_message(
            conversation_id,
            owner,
            "assistant",
            """已生成可运行的 C++17 程序，并保存到当前工作区。

```cpp
#include <iostream>

int main() {
    long long value;
    std::cout << "请输入一个整数：";
    if (!(std::cin >> value)) {
        std::cerr << "输入格式错误，请输入整数。\\n";
        return 1;
    }
    std::cout << value << (value % 2 == 0 ? " 是偶数" : " 是奇数") << '\\n';
    return 0;
}
```

程序使用 `value % 2 == 0` 判断奇偶，并用 `long long` 接受较大的整数。
工作区同时包含 `README.md`、`test_cases.txt` 和 `verify_source.py`，可在文件、Diff 与终端面板中查看完整过程。""",
        )
    workspace = next(
        (item for item in agent.list_workspaces(owner) if item["name"] == "C++ 奇偶判断实验"),
        None,
    )
    if workspace is None:
        workspace = agent.create_workspace(
            owner,
            name="C++ 奇偶判断实验",
            permission="approval",
        )
    full_workspace = agent.get_workspace(owner, workspace["id"])
    root_path = full_workspace["root_path"]
    cpp = """#include <iostream>
#include <limits>

int main() {
    long long value;
    std::cout << "请输入一个整数：";
    if (!(std::cin >> value)) {
        std::cerr << "输入格式错误，请输入整数。\\n";
        return 1;
    }
    std::cout << value << (value % 2 == 0 ? " 是偶数" : " 是奇数") << '\\n';
    return 0;
}
"""
    readme = """# C++ 奇偶判断实验

## 目标
输入一个整数，输出它是奇数还是偶数。

## 构建
```bash
g++ -std=c++17 main.cpp -o odd_even
```

## 运行
```bash
./odd_even
```
"""
    tests = "0\n1\n2\n-3\n42\n999999\n"
    verifier = """import shutil
import subprocess
from pathlib import Path

source = Path("main.cpp").read_text(encoding="utf-8")
checks = {
    "读取整数": "std::cin >> value" in source,
    "使用取模判断": "value % 2 == 0" in source,
    "输出奇数": "是奇数" in source,
    "输出偶数": "是偶数" in source,
}
failed = [name for name, passed in checks.items() if not passed]
for name, passed in checks.items():
    print(f"[{'PASS' if passed else 'FAIL'}] {name}")

if failed:
    raise SystemExit(1)

compiler = next((name for name in ("g++", "clang++") if shutil.which(name)), None)
if compiler is None:
    print("[SKIP] 当前运行环境未安装 C++ 编译器，已完成源码结构与分支检查。")
    raise SystemExit(0)

executable = "odd_even.exe" if shutil.which("cmd") else "odd_even"
compile_result = subprocess.run(
    [compiler, "-std=c++17", "main.cpp", "-o", executable],
    capture_output=True,
    text=True,
    encoding="utf-8",
    errors="replace",
)
if compile_result.returncode != 0:
    print("[FAIL] 编译")
    print(compile_result.stderr)
    raise SystemExit(compile_result.returncode)
print("[PASS] 编译")

cases = {
    "0": "0 是偶数",
    "1": "1 是奇数",
    "2": "2 是偶数",
    "-3": "-3 是奇数",
    "42": "42 是偶数",
    "999999": "999999 是奇数",
}
for value, expected in cases.items():
    result = subprocess.run(
        [str(Path.cwd() / executable)],
        input=value,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=5,
    )
    actual = result.stdout.strip().splitlines()[-1] if result.stdout.strip() else ""
    passed = result.returncode == 0 and actual == expected
    print(f"[{'PASS' if passed else 'FAIL'}] 输入 {value}: {actual or '(无输出)'}")
    if not passed:
        raise SystemExit(1)
"""
    files = {
        "main.cpp": cpp,
        "README.md": readme,
        "test_cases.txt": tests,
        "verify_source.py": verifier,
    }
    for name, content in files.items():
        agent.workspace.write_text(root_path, name, content)

    tasks = agent.store.list_tasks(owner, limit=100)
    task = next(
        (item for item in tasks if item["title"] == "生成 C++ 奇偶判断程序"),
        None,
    )
    task_created = task is None
    if task is None:
        task = agent.store.create_task(
            owner,
            conversation_id=conversation_id,
            workspace_id=workspace["id"],
            title="生成 C++ 奇偶判断程序",
            prompt="用 C++ 写一个程序，读取整数并判断奇偶，同时给出输入校验和测试用例。",
            plan=[
                {"title": "读取现有工作区", "status": "completed"},
                {"title": "生成 C++ 程序与说明", "status": "completed"},
                {"title": "检查输入分支与输出", "status": "completed"},
                {"title": "运行验证", "status": "completed"},
            ],
        )
    terminal_exit = 0
    if task_created:
        write_call = agent.store.create_tool_call(
            task["id"],
            owner,
            "write_file",
            {"path": "main.cpp", "language": "cpp"},
            status="running",
        )
        agent.store.finish_tool_call(
            write_call["id"],
            owner,
            status="succeeded",
            result={"path": "main.cpp", "bytes": len(cpp.encode("utf-8"))},
        )
        agent.store.record_change(
            owner,
            workspace["id"],
            task_id=task["id"],
            path="main.cpp",
            before_text="",
            after_text=cpp,
            diff="new file: main.cpp\n+ 读取整数\n+ 使用 value % 2 == 0 判断奇偶",
            tool_call_id=write_call["id"],
            source="file_tool",
            change_type="added",
        )
        terminal = agent.terminal.run(
            task_id=task["id"],
            root_path=root_path,
            command="python verify_source.py",
            cwd="",
            timeout_ms=15_000,
        )
        terminal_exit = terminal["exitCode"]
        agent.store.record_terminal(
            owner,
            workspace["id"],
            task_id=task["id"],
            command="python verify_source.py",
            cwd="",
            stdout=terminal["stdout"],
            stderr=terminal["stderr"],
            exit_code=terminal["exitCode"],
            duration_ms=terminal["durationMs"],
        )
        agent.store.add_event(
            task["id"],
            owner,
            "tool.succeeded",
            {
                "tool": "write_file",
                "path": "main.cpp",
                "message": "已生成 C++ 奇偶判断程序。",
            },
        )
        agent.store.add_event(
            task["id"],
            owner,
            "terminal.output",
            {
                "command": "python verify_source.py",
                "stdout": terminal["stdout"],
                "exitCode": terminal["exitCode"],
            },
        )
    agent.store.update_task(
        task["id"],
        owner,
        status="completed",
        finished_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )
    return {
        "workspace_id": workspace["id"],
        "task_id": task["id"],
        "conversation_id": conversation_id,
        "terminal_exit": terminal_exit,
    }


def _seed_growth(container: Any, owner: str) -> dict[str, Any]:
    growth = container.growth
    refresh = growth.refresh(owner)
    if not growth.goals(owner)["items"]:
        growth.create_goal(
            owner,
            {
                "title": "本周完成 8 项学习任务",
                "description": "覆盖课程复习、资料阅读、练习与项目验证。",
                "metric": "tasks_completed",
                "period_type": "weekly",
                "target_value": 8,
                "goal_kind": "metric",
            },
        )
    if not growth.store.list_self_assessments(owner, limit=1):
        growth.store.create_self_assessment(
            owner,
            subject="数据结构",
            knowledge_point="最短路径",
            assessment="developing",
            note="能解释 Dijkstra 的贪心前提，但负权边例子还需要再练。",
        )
    completed_tasks = container.learning_store.list_tasks(owner)
    task = next(
        (item for item in completed_tasks if item["status"] == "completed"),
        None,
    )
    if task:
        try:
            growth.add_to_portfolio(
                owner,
                source_module="learning",
                source_record_id=task["id"],
                display_title="本学期学习任务与复习记录",
                description="从任务完成、资料阅读、练习与复习记录形成的阶段成果。",
                related_task_id=task["id"],
            )
        except Exception:
            pass
    if not growth.reports(owner)["items"]:
        growth.generate_report(
            owner,
            report_type="last_7_days",
            title="本周学习与科研阶段报告",
        )
    return {
        "events": refresh,
        "goals": len(growth.goals(owner)["items"]),
        "reports": len(growth.reports(owner)["items"]),
    }


def seed_judge_demo(container: Any, owner_id: str = "admin123") -> dict[str, Any]:
    owner_id = str(owner_id or "").strip()
    if owner_id != "admin123":
        raise ValueError("judge demo seed is restricted to admin123")
    marker_path = container.settings.learning_db_path
    with _LOCK:
        marker_mode = _seed_marker(marker_path, owner_id)
        if marker_mode == "skip":
            return {"already_seeded": True, "owner_id": owner_id, "version": SEED_VERSION}
        try:
            learning = _seed_learning(container, owner_id)
            library = _seed_library(container, owner_id)
            exambank = _seed_exambank(container, owner_id)
            literature = _seed_literature(container, owner_id)
            agent = _seed_agent(container, owner_id)
            growth = _seed_growth(container, owner_id)
            _complete_marker(marker_path, owner_id)
            return {
                "already_seeded": False,
                "upgrade": marker_mode == "upgrade",
                "owner_id": owner_id,
                "version": SEED_VERSION,
                "learning": learning,
                "library": library,
                "exambank": exambank,
                "literature": literature,
                "agent": agent,
                "growth": growth,
            }
        except Exception:
            _clear_marker(marker_path, owner_id)
            raise
