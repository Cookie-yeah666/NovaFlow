from __future__ import annotations

import io
import json
import re
from typing import Any, Callable


def _json(value: Any, limit: int = 12_000) -> str:
    text = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)
    return text if len(text) <= limit else text[:limit] + "\n…（报告附录已截断，完整数据见 Analysis Run）"


def _run_summary(run: dict[str, Any]) -> str:
    results = run.get("results") or {}
    lines = [
        f"### {results.get('method', {}).get('name') or run.get('method_id')}",
        "",
        f"- Analysis Run：`{run.get('id')}`",
        f"- 方法版本：{run.get('method_version')}",
        f"- 执行状态：{run.get('status')}",
        f"- 数据版本：`{run.get('dataset_version_id')}`",
        f"- 参数：`{_json(run.get('parameters') or {}, 3000)}`",
        f"- 单位设置：`{_json(run.get('units') or {}, 3000)}`",
        f"- Python 依赖版本：`{_json(run.get('dependencies') or {}, 2000)}`",
        "",
        "#### 计算依据",
        "",
        f"- 公式：`{results.get('method', {}).get('formula') or results.get('formula') or '见方法说明'}`",
        f"- 限制：{results.get('method', {}).get('limitations') or results.get('limitations') or '未登记'}",
    ]
    warnings = results.get("warnings") or results.get("validation_warnings") or []
    if warnings:
        lines.append(f"- 风险提示：{'；'.join(str(item) for item in warnings)}")
    lines.extend(
        [
            "",
            "#### 真实计算结果",
            "",
            "```json",
            _json(results),
            "```",
            "",
        ]
    )
    explanation = str(run.get("explanation") or "").strip()
    if explanation:
        lines.extend(["#### 结果解释", "", explanation, ""])
    return "\n".join(lines)


def build_report_markdown(
    *,
    project: dict[str, Any],
    report_type: str,
    runs: list[dict[str, Any]],
    datasets: list[dict[str, Any]],
    versions: list[dict[str, Any]],
    assets: list[dict[str, Any]],
    figures: list[dict[str, Any]],
    completeness: list[dict[str, Any]],
    protocol: dict[str, Any] | None,
) -> str:
    type_titles = {
        "full": "实验分析完整报告",
        "quality": "数据质量报告",
        "run": "计算结果报告",
        "calibration": "化学标准曲线报告",
        "uncertainty": "不确定度报告",
        "fit": "拟合结果报告",
    }
    title = type_titles.get(report_type, "科研分析报告")
    lines = [
        f"# {title}",
        "",
        "> 本报告由 NovaFlow 根据已保存的数据版本与 Analysis Run 生成。"
        "文中数值来自注册式 Python 计算方法，不由语言模型补写。",
        "",
        "## 一、项目基本信息",
        "",
        f"- 项目名称：{project.get('name')}",
        f"- 实验类型：{project.get('experiment_type')}",
        f"- 学科：{project.get('subject') or '未填写'}",
        f"- 实验日期：{project.get('experiment_date') or '未填写'}",
        f"- 研究目的：{project.get('objective') or project.get('description') or '未填写'}",
        "",
        "## 二、数据来源与版本",
        "",
    ]
    if datasets:
        for dataset in datasets:
            lines.extend(
                [
                    f"### {dataset.get('name')}",
                    "",
                    f"- 原始文件：{dataset.get('original_filename')}",
                    f"- 格式：{dataset.get('format')}",
                    f"- 工作表：{dataset.get('sheet_name') or '不适用'}",
                    f"- 当前行数 × 列数：{dataset.get('row_count')} × {dataset.get('column_count')}",
                    f"- 当前版本：`{dataset.get('current_version_id')}`（第 {dataset.get('version_no')} 版）",
                    f"- 来源说明：{dataset.get('source') or '未填写'}",
                    "",
                ]
            )
    else:
        lines.extend(["尚未保存数据集。", ""])

    if report_type in {"full", "quality"}:
        lines.extend(["## 三、数据质量与预处理", ""])
        for dataset in datasets:
            quality = dataset.get("quality") or {}
            lines.extend(
                [
                    f"### {dataset.get('name')} 质量检查",
                    "",
                    f"- 缺失单元格：{quality.get('missing_cells', 0)}",
                    f"- 完全重复行：{quality.get('duplicate_rows', 0)}",
                    f"- 异常值策略：{quality.get('outlier_policy', '未记录')}",
                    "",
                ]
            )
            issues = quality.get("issues") or []
            if issues:
                lines.append("明确问题与提示：")
                lines.append("")
                for issue in issues:
                    column = f" `{issue['column']}`" if issue.get("column") else ""
                    lines.append(
                        f"- [{issue.get('severity')}] {issue.get('type')}{column}："
                        f"{issue.get('message')}"
                    )
                lines.append("")
            else:
                lines.extend(["本次检查未发现需要提示的质量问题。", ""])
        if versions:
            lines.extend(["### 预处理历史", ""])
            for version in sorted(versions, key=lambda item: item.get("version_no", 0)):
                lines.append(
                    f"- 第 {version.get('version_no')} 版 · {version.get('operation')} · "
                    f"{version.get('row_count')} 行 × {version.get('column_count')} 列 · "
                    f"参数 `{_json(version.get('parameters') or {}, 1000)}`"
                )
            lines.append("")

    if protocol:
        lines.extend(
            [
                "## 分析方案与用户确认",
                "",
                f"- 方案版本：{protocol.get('version')}",
                f"- 方案名称：{protocol.get('name')}",
                f"- 用户确认：{'是' if protocol.get('confirmed') else '否'}",
                f"- 决策记录：`{_json(protocol.get('decisions') or {}, 5000)}`",
                "",
            ]
        )

    if report_type != "quality":
        lines.extend(["## 方法与计算结果", ""])
        if not runs:
            lines.extend(["尚未有可写入报告的成功 Analysis Run。", ""])
        for run in runs:
            lines.append(_run_summary(run))

    if figures:
        lines.extend(["## 科学图表", ""])
        for figure in figures:
            lines.extend(
                [
                    f"### {figure.get('name')}",
                    "",
                    f"- 图表类型：{figure.get('chart_type')}",
                    f"- 关联数据版本：`{figure.get('dataset_version_id')}`",
                    f"- 关联 Analysis Run：`{figure.get('run_id') or '无'}`",
                    f"- 图表配置：`{_json(figure.get('config') or {}, 4000)}`",
                    "",
                    f"![{figure.get('name')}](science-figure:{figure.get('id')})",
                    "",
                ]
            )
    if assets:
        lines.extend(["## 研究资料与证据", ""])
        for asset in assets:
            excerpt = re.sub(r"\s+", " ", str(asset.get("extracted_text") or ""))[:500]
            lines.append(
                f"- {asset.get('original_name')}（{asset.get('size_bytes', 0)} bytes）"
                + (f"：{excerpt}" if excerpt else "")
            )
        lines.append("")

    lines.extend(["## 研究完整性清单", ""])
    labels = {
        "complete": "已完成",
        "todo": "待补充",
        "not_applicable": "不适用",
        "risk": "存在风险",
    }
    for item in completeness:
        lines.append(
            f"- [{labels.get(item.get('status'), item.get('status'))}] "
            f"{item.get('title')}：{item.get('basis')}"
        )
    lines.extend(
        [
            "",
            "## 分析限制与误差说明",
            "",
            "- 拟合、相关与统计显著不能单独证明因果关系。",
            "- 外推结果、小样本估计和未校正多重比较需要谨慎解释。",
            "- 不确定度口径由用户确认；缺少仪器信息、重复单位或相关性依据时应补充。",
            "- AI 只负责识别、建议和解释，不能生成或改写真实计算结果。",
            "",
        ]
    )
    return "\n".join(lines)


def _markdown_lines(markdown: str) -> list[tuple[str, str]]:
    items: list[tuple[str, str]] = []
    in_code = False
    for raw in markdown.splitlines():
        line = raw.rstrip()
        if line.startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            items.append(("code", raw))
        elif not line:
            items.append(("blank", ""))
        elif line.startswith("#### "):
            items.append(("heading4", line[5:]))
        elif line.startswith("### "):
            items.append(("heading3", line[4:]))
        elif line.startswith("## "):
            items.append(("heading2", line[3:]))
        elif line.startswith("# "):
            items.append(("heading1", line[2:]))
        elif re.match(r"^[-*] ", line):
            items.append(("bullet", line[2:]))
        else:
            items.append(("paragraph", re.sub(r"[*_`]", "", line)))
    return items


def markdown_to_docx(
    markdown: str,
    title: str,
    *,
    image_resolver: Callable[[str], bytes | None] | None = None,
) -> bytes:
    from docx import Document
    from docx.shared import Inches

    document = Document()
    document.add_heading(title, level=0)
    for kind, value in _markdown_lines(markdown):
        image_match = re.fullmatch(r"!\[[^\]]*\]\(science-figure:([^)]+)\)", value)
        if image_match:
            data = image_resolver(image_match.group(1)) if image_resolver else None
            if data:
                document.add_picture(io.BytesIO(data), width=Inches(6.2))
            else:
                document.add_paragraph("[图表文件不可用，请回工作台重新生成]")
            continue
        if kind == "blank":
            continue
        if kind == "heading1":
            document.add_heading(value, level=1)
        elif kind == "heading2":
            document.add_heading(value, level=2)
        elif kind == "heading3":
            document.add_heading(value, level=3)
        elif kind == "heading4":
            document.add_heading(value, level=4)
        elif kind == "bullet":
            document.add_paragraph(value, style="List Bullet")
        elif kind == "code":
            paragraph = document.add_paragraph()
            run = paragraph.add_run(value)
            run.font.name = "Consolas"
            run.font.size = 8
        else:
            document.add_paragraph(re.sub(r"^>\s*", "", value))
    output = io.BytesIO()
    document.save(output)
    return output.getvalue()


def markdown_to_pdf(
    markdown: str,
    title: str,
    *,
    image_resolver: Callable[[str], bytes | None] | None = None,
) -> bytes:
    from xml.sax.saxutils import escape

    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer

    output = io.BytesIO()
    styles = getSampleStyleSheet()
    font_name = "STSong-Light"
    try:
        pdfmetrics.registerFont(UnicodeCIDFont(font_name))
        for style in styles.byName.values():
            style.fontName = font_name
    except Exception:  # noqa: BLE001
        font_name = "Helvetica"
    story = [Paragraph(escape(title), styles["Title"]), Spacer(1, 8 * mm)]
    for kind, value in _markdown_lines(markdown):
        image_match = re.fullmatch(r"!\[[^\]]*\]\(science-figure:([^)]+)\)", value)
        if image_match:
            data = image_resolver(image_match.group(1)) if image_resolver else None
            if data:
                story.append(Image(io.BytesIO(data), width=165 * mm, height=95 * mm))
                story.append(Spacer(1, 4 * mm))
            else:
                story.append(Paragraph("[图表文件不可用]", styles["BodyText"]))
            continue
        if kind == "blank":
            story.append(Spacer(1, 2 * mm))
        elif kind.startswith("heading"):
            level = min(4, int(kind[-1]))
            style_key = f"Heading{min(3, level)}"
            story.append(Paragraph(escape(value), styles[style_key]))
        elif kind == "code":
            story.append(Paragraph(escape(value), styles["Code"]))
        else:
            prefix = "• " if kind == "bullet" else ""
            story.append(Paragraph(prefix + escape(value), styles["BodyText"]))
    document = SimpleDocTemplate(
        output,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
    )
    document.build(story)
    return output.getvalue()
