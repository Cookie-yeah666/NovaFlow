from __future__ import annotations

import hashlib
import json
import re
from difflib import SequenceMatcher
from typing import Any

from app.science.store import ScienceStore, now_iso


_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,118}$")
_ACTIVE_MARKUP_RE = re.compile(
    r"<\s*(script|iframe|object|embed|form|foreignObject|style|image|use)\b|"
    r"javascript\s*:|on[a-z]+\s*=|@import\b|url\s*\(",
    re.IGNORECASE,
)


def _plain(value: Any, limit: int) -> str:
    return str(value or "").strip()[:limit]


def _string_list(value: Any, *, limit: int, item_limit: int) -> list[str]:
    if not isinstance(value, list):
        return []
    return [_plain(item, item_limit) for item in value if _plain(item, item_limit)][:limit]


def _normalize(value: str) -> str:
    return re.sub(
        r"[\s，。！？、,.!?;；:：()（）\[\]【】《》<>\"'`~·—_/\\-]+",
        "",
        str(value or "").casefold(),
    )


def _svg(label: str, body: str) -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 760 360" '
        'role="img" aria-label="'
        + label
        + '">'
        '<rect width="760" height="360" rx="20" fill="#f8faf7"/>'
        + body
        + "</svg>"
    )


def _planck_pack() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "slug": "planck-constant",
        "title": "普朗克常数测量",
        "aliases": [
            "普朗克常数",
            "普朗克常量",
            "测量普朗克常量",
            "光电效应测普朗克常数",
        ],
        "category": "近代物理实验",
        "discipline": "大学物理",
        "summary": "利用光电效应的截止电压—频率关系测量普朗克常数，并讨论逸出功与实验误差。",
        "principles_markdown": r"""
## 光电效应

频率为 \(f\) 的单色光照射阴极时，电子吸收光子能量 \(hf\)。只有能量超过阴极逸出功 \(W_0\) 的电子才能逸出；即使阻止电压增大到刚好使光电流为零，也仍有

\[
hf = W_0 + eU_0.
\]

因此停止电压满足

\[
eU_0 = hf - W_0.
\]

## 如何得到普朗克常数

改变入射光频率并测量对应的停止电压。以 \(U_0\) 为纵轴、\(f\) 为横轴作图，理想关系应为直线：

\[
U_0=\frac{h}{e}f-\frac{W_0}{e}.
\]

直线斜率等于 \(h/e\)。已知电子电荷 \(e\) 后，可得

\[
K=\frac{\Delta U_0}{\Delta f},\qquad h=eK.
\]

其中 \(K\) 是 \(U_0-f\) 图的斜率。截距用于估计阴极材料的逸出功 \(W_0=-e b\)。光强只影响饱和光电流，不应改变同频率光对应的停止电压。

## 测量要点

暗电流、反向漏电和接触电势会产生系统偏差。应在同一仪器状态下测量多条频率，记录仪器型号、滤波片标称波长、环境条件和重复次数。拟合时优先检查直线性、残差和离群点，不要只报告单个斜率。
""".strip(),
        "formulas": [
            {
                "label": "光电效应能量关系",
                "latex": "hf=W_0+eU_0",
                "variables": {"h": "普朗克常数", "f": "光频率", "W₀": "逸出功", "U₀": "截止电压"},
            },
            {
                "label": "线性关系",
                "latex": "eU_0=hf-W_0",
                "variables": {"e": "电子电荷量", "U₀": "截止电压"},
            },
            {
                "label": "斜率定义",
                "latex": "K=\\frac{\\Delta U_0}{\\Delta f}",
                "variables": {"K": "截止电压—频率图斜率", "ΔU₀": "截止电压变化", "Δf": "频率变化"},
            },
            {
                "label": "普朗克常数",
                "latex": "h=eK",
                "variables": {"e": "电子电荷量", "K": "直线斜率", "h": "普朗克常数"},
            },
        ],
        "diagrams": [
            {
                "kind": "apparatus",
                "title": "光电效应测量装置",
                "caption": "单色光照射光电管阴极 K，微电流计与可调电压用于寻找光电流归零点。",
                "image_url": "/static/science-assets/figures/planck_apparatus.svg",
                "source_note": "由 scripts/generate_science_experiment_figures.py 使用 Matplotlib 生成。",
            },
            {
                "kind": "stopping-voltage-plot",
                "title": "截止电压—频率直线",
                "caption": "5 个频率点，每个频率重复测量 5 次；误差棒为样本标准差，阴影为线性拟合的 95% 置信带，下方面板检查残差，右侧汇总拟合斜率、R² 与普朗克常数估算。",
                "image_url": "/static/science-assets/figures/planck_stopping_voltage.svg",
                "data_url": "/static/science-assets/planck_demo_measurements.csv",
                "source_note": "示意数据，由 Python/Matplotlib 程序生成，仅说明作图方法；R²=0.9967，斜率 K=0.4094 V/(10¹⁴ Hz)。",
                "data_table": {
                    "headers": ["波长 / nm", "频率 / 10¹⁴ Hz", "截止电压 / V", "标准差 / V", "重复次数"],
                    "rows": [
                        ["577.0", "5.1957", "0.440", "0.018", "5"],
                        ["546.1", "5.4897", "0.570", "0.020", "5"],
                        ["435.8", "6.8791", "1.160", "0.024", "5"],
                        ["404.7", "7.4078", "1.300", "0.021", "5"],
                        ["365.0", "8.2135", "1.700", "0.026", "5"],
                    ],
                },
            },
        ],
        "discussion": [
            {
                "question": "为什么用截止电压而不是饱和光电流求普朗克常数？",
                "answer": "截止电压直接对应逸出电子的最大动能，与频率有线性关系；饱和电流主要反映光强和量子效率，不能给出 h/e。",
            },
            {
                "question": "改变光强时，截止电压为什么应基本不变？",
                "answer": "光强增加主要增加单位时间入射光子数，单个光子的能量 hf 不变，因此同一频率下最大初动能和截止电压不应显著改变。",
            },
            {
                "question": "直线的截距是否就是阴极逸出功？",
                "answer": "不是。横轴为频率时，纵轴截距为 -W0/e，因此需要乘以电子电荷并取负号才是逸出功。",
            },
            {
                "question": "为什么实验中的 U0-f 图可能不通过理想零点？",
                "answer": "阴极与阳极材料不同会产生接触电势差，暗电流和仪器零点也可能引入偏移，使测量曲线整体平移。",
            },
            {
                "question": "如何降低普朗克常数测量结果的随机误差？",
                "answer": "使用多个滤光片并重复寻找停止点，拟合全部数据而不是只用两组；同时固定光路、稳定光源并记录暗电流与仪器零点。",
            },
        ],
        "keywords": [
            "普朗克",
            "普朗克常数",
            "普朗克常量",
            "光电效应",
            "截止电压",
            "微观物理",
        ],
        "data_requirements": [
            "至少 4 个已知频率或波长",
            "每个频率对应的截止电压",
            "光电流归零判据",
            "电子电荷常数与仪器零点",
        ],
        "safety_notes": [
            "避免紫外光源直射皮肤和眼睛。",
            "更换滤光片前关闭光源并等待光电管稳定。",
        ],
        "source_meta": {
            "kind": "builtin_curriculum",
            "school": "苏州大学",
            "course": "大学物理实验",
            "code": "0102003",
            "verified": True,
        },
    }


def _canonical_hash(payload: dict[str, Any]) -> str:
    canonical = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def validate_experiment_pack(payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("实验包必须是 JSON 对象")
    if int(payload.get("schema_version") or 0) != 1:
        raise ValueError("实验包 schema_version 必须为 1")
    slug = _plain(payload.get("slug"), 120)
    if not _SLUG_RE.fullmatch(slug):
        raise ValueError("实验 slug 只能包含小写字母、数字和连字符")
    title = _plain(payload.get("title"), 180)
    if not title:
        raise ValueError("实验标题不能为空")
    summary = _plain(payload.get("summary"), 5001)
    if len(summary) > 5000:
        raise ValueError("实验摘要不能超过 5000 字")
    principles = str(payload.get("principles_markdown") or "").strip()
    if len(principles) > 80_000:
        raise ValueError("实验原理不能超过 80000 字")
    active_text = " ".join(
        [
            principles,
            summary,
            json.dumps(payload.get("diagrams") or [], ensure_ascii=False),
        ]
    )
    if _ACTIVE_MARKUP_RE.search(active_text):
        raise ValueError("实验包不能包含脚本或交互式 HTML")
    formulas = []
    for formula in (payload.get("formulas") or [])[:30]:
        if not isinstance(formula, dict):
            raise ValueError("公式条目必须是对象")
        latex = _plain(formula.get("latex"), 2000)
        if not latex:
            raise ValueError("公式 latex 不能为空")
        formulas.append(
            {
                "label": _plain(formula.get("label"), 120),
                "latex": latex,
                "variables": {
                    _plain(key, 80): _plain(value, 240)
                    for key, value in dict(formula.get("variables") or {}).items()
                },
            }
        )
    diagrams = []
    for diagram in (payload.get("diagrams") or [])[:12]:
        if not isinstance(diagram, dict):
            raise ValueError("图示条目必须是对象")
        svg = str(diagram.get("svg") or "").strip()
        if svg and not svg.startswith("<svg"):
            raise ValueError("图示必须是 SVG")
        if _ACTIVE_MARKUP_RE.search(svg):
            raise ValueError("SVG 不能包含脚本或事件处理器")
        image_url = _plain(diagram.get("image_url"), 300)
        data_url = _plain(diagram.get("data_url"), 300)
        for url in (image_url, data_url):
            if url and not url.startswith("/static/"):
                raise ValueError("实验图示和数据只能引用 /static/ 下的固定资源")
        table = diagram.get("data_table") or {}
        headers = _string_list(
            table.get("headers") if isinstance(table, dict) else [],
            limit=12,
            item_limit=80,
        )
        rows = []
        if isinstance(table, dict):
            for row in (table.get("rows") or [])[:30]:
                if isinstance(row, list):
                    rows.append(
                        [_plain(value, 80) for value in row[:len(headers)]]
                    )
        diagrams.append(
            {
                "kind": _plain(diagram.get("kind"), 80),
                "title": _plain(diagram.get("title"), 160),
                "caption": _plain(diagram.get("caption"), 600),
                "svg": svg[:120_000],
                "image_url": image_url,
                "data_url": data_url,
                "source_note": _plain(diagram.get("source_note"), 600),
                "data_table": {"headers": headers, "rows": rows},
            }
        )
    discussions = []
    for item in (payload.get("discussion") or [])[:30]:
        if not isinstance(item, dict):
            raise ValueError("讨论题必须是对象")
        question = _plain(item.get("question"), 500)
        answer = _plain(item.get("answer"), 2000)
        if question and answer:
            discussions.append({"question": question, "answer": answer})
    normalized = {
        "schema_version": 1,
        "slug": slug,
        "title": title,
        "aliases": _string_list(payload.get("aliases"), limit=30, item_limit=120),
        "category": _plain(payload.get("category"), 80),
        "discipline": _plain(payload.get("discipline"), 80),
        "summary": summary,
        "principles_markdown": principles[:80_000],
        "formulas": formulas,
        "diagrams": diagrams,
        "discussion": discussions,
        "keywords": _string_list(payload.get("keywords"), limit=50, item_limit=80),
        "data_requirements": _string_list(
            payload.get("data_requirements"),
            limit=30,
            item_limit=500,
        ),
        "safety_notes": _string_list(
            payload.get("safety_notes"),
            limit=30,
            item_limit=500,
        ),
        "source_meta": {
            _plain(key, 80): _plain(value, 500)
            for key, value in dict(payload.get("source_meta") or {}).items()
        },
    }
    normalized["source_hash"] = _canonical_hash(normalized)
    return normalized


class CatalogService:
    def __init__(self, store: ScienceStore) -> None:
        self.store = store
        seed = validate_experiment_pack(_planck_pack())
        self.store.upsert_experiment("", seed, is_builtin=True)

    def search(
        self,
        owner_id: str,
        query: str,
        *,
        category: str = "",
        discipline: str = "",
        limit: int = 20,
        offset: int = 0,
    ) -> dict[str, Any]:
        items = self.store.list_experiments(owner_id)
        category_key = _normalize(category)
        discipline_key = _normalize(discipline)
        if category_key:
            items = [
                item
                for item in items
                if category_key in _normalize(item.get("category", ""))
            ]
        if discipline_key:
            items = [
                item
                for item in items
                if discipline_key in _normalize(item.get("discipline", ""))
            ]
        query_key = _normalize(query)
        ranked: list[tuple[float, str, dict[str, Any]]] = []
        for item in items:
            if not query_key:
                ranked.append(
                    (
                        1.0 if item.get("is_builtin") else 0.8,
                        "目录展示",
                        item,
                    )
                )
                continue
            candidates = [
                ("标题精确匹配", item.get("title", ""), 1.0),
                ("标题匹配", item.get("title", ""), 0.93),
                *[
                    ("别名匹配", alias, 0.9)
                    for alias in item.get("aliases") or []
                ],
                *[
                    ("关键词匹配", keyword, 0.82)
                    for keyword in item.get("keywords") or []
                ],
                ("分类匹配", item.get("category", ""), 0.72),
                ("摘要匹配", item.get("summary", ""), 0.62),
            ]
            best: tuple[float, str, str] | None = None
            for label, value, base in candidates:
                target = _normalize(value)
                if not target:
                    continue
                if query_key == target:
                    score = base + 0.05
                elif query_key in target or target in query_key:
                    score = base + 0.02 * min(len(query_key), len(target)) / max(
                        len(query_key),
                        len(target),
                        1,
                    )
                else:
                    ratio = SequenceMatcher(None, query_key, target).ratio()
                    score = ratio * 0.78
                if score >= 0.42 and (best is None or score > best[0]):
                    best = (score, label, str(value))
            if best:
                reason = f"{best[1]}：{best[2]}"
                ranked.append((best[0], reason, item))
        ranked.sort(
            key=lambda row: (
                -row[0],
                0 if row[2].get("is_builtin") else 1,
                row[2].get("title", ""),
            )
        )
        total = len(ranked)
        page = ranked[max(0, offset) : max(0, offset) + max(1, min(limit, 50))]
        return {
            "items": [
                {
                    **item,
                    "score": round(score, 4),
                    "match_reason": reason,
                }
                for score, reason, item in page
            ],
            "total": total,
            "limit": max(1, min(limit, 50)),
            "offset": max(0, offset),
            "query": query,
        }

    def get(self, owner_id: str, slug: str) -> dict[str, Any] | None:
        return self.store.get_experiment(owner_id, slug)

    def import_pack(self, owner_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        normalized = validate_experiment_pack(payload)
        builtin = self.store.get_experiment(
            owner_id,
            normalized["slug"],
            include_private=False,
        )
        if builtin and builtin.get("is_builtin"):
            raise ValueError("该 slug 已属于系统内置实验")
        experiment = self.store.upsert_experiment(owner_id, normalized)
        self.store.record_experiment_pack(owner_id, experiment, normalized)
        return experiment

    def submit_public(self, owner_id: str, slug: str) -> dict[str, Any]:
        experiment = self.store.get_experiment(owner_id, slug)
        if experiment is None or experiment.get("owner_id") != owner_id:
            raise LookupError("私人实验不存在")
        with self.store._connect() as db:
            db.execute(
                """
                UPDATE science_experiments
                SET visibility = 'public', moderation_status = 'pending',
                    reviewed_by = '', review_note = '等待审核',
                    reviewed_at = NULL, updated_at = ?
                WHERE id = ? AND owner_id = ? AND is_builtin = 0
                """,
                (
                    now_iso(),
                    experiment["id"],
                    owner_id,
                ),
            )
        return self.store.get_experiment_by_id(owner_id, experiment["id"]) or experiment

    def moderation_queue(self) -> dict[str, Any]:
        return self.store.list_pending_experiments()

    def moderation_stats(self) -> dict[str, Any]:
        queue = self.store.list_pending_experiments()
        counts = queue["status_counts"]
        return {
            "pending": counts.get("pending", 0),
            "approved": counts.get("approved", 0),
            "rejected": counts.get("rejected", 0),
            "private": counts.get("private", 0),
            "total": sum(counts.values()),
        }

    def review(
        self,
        reviewer_id: str,
        experiment_id: str,
        *,
        approved: bool,
        note: str,
    ) -> dict[str, Any]:
        experiment = self.store.update_experiment_moderation(
            experiment_id,
            approved=approved,
            reviewer_id=reviewer_id,
            note=note,
        )
        if experiment is None:
            raise LookupError("实验包不存在")
        return experiment
