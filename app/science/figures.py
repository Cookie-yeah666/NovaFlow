from __future__ import annotations

import io
import json
from typing import Any


CHART_TYPES = {
    "line": "折线图",
    "scatter": "散点图",
    "bar": "柱状图",
    "histogram": "直方图",
    "box": "箱线图",
    "pie": "饼图",
    "heatmap": "热力图",
    "correlation": "相关矩阵图",
    "fit": "拟合曲线图",
    "residual": "残差图",
    "errorbar": "误差棒图",
    "calibration": "标准曲线图",
    "comparison": "多组数据对比图",
}


def _column(frame: Any, name: str) -> Any:
    import pandas as pd

    if not name or name not in frame.columns:
        raise ValueError(f"列不存在：{name or '未选择'}")
    numeric = pd.to_numeric(frame[name], errors="coerce")
    if numeric.notna().sum() == 0:
        raise ValueError(f"列 {name} 没有可绘图数值")
    return numeric


def _numeric_values(frame: Any, name: str) -> list[float | None]:
    import pandas as pd

    return [
        float(value) if pd.notna(value) else None
        for value in pd.to_numeric(frame[name], errors="coerce")
    ]


def _error_values(
    frame: Any,
    config: dict[str, Any],
) -> tuple[list[float | None] | None, str]:
    error_type = str(config.get("error_type") or "").strip()
    if not error_type:
        raise ValueError("误差棒必须明确表示标准差、标准误或标准不确定度")
    error_column = str(config.get("error_column") or "")
    fixed = config.get("error_values")
    if error_column:
        values = _numeric_values(frame, error_column)
    elif isinstance(fixed, list) and fixed:
        values = [float(value) for value in fixed]
        if len(values) != len(frame.index):
            raise ValueError("误差值数量必须与数据行数一致")
    else:
        raise ValueError("误差棒需要误差列或误差值数组")
    return values, error_type


def _add_traces(
    fig: Any,
    frame: Any,
    chart_type: str,
    config: dict[str, Any],
    run_results: dict[str, Any] | None,
) -> None:
    import pandas as pd
    import plotly.graph_objects as go

    x_name = str(config.get("x") or "")
    y_name = str(config.get("y") or "")
    color = str(config.get("color") or "#2f6f78")
    marker = str(config.get("marker") or "circle")
    line_style = str(config.get("line_style") or "solid")
    group_name = str(config.get("group") or "")
    legend = config.get("legend", True)
    if chart_type in {"correlation", "heatmap"}:
        names = config.get("columns") or [
            str(column)
            for column in frame.columns
            if pd.to_numeric(frame[column], errors="coerce").notna().sum() >= 2
        ]
        names = [str(name) for name in names][:30]
        if len(names) < 2:
            raise ValueError("热力图至少需要两个数值列")
        matrix = frame[names].apply(pd.to_numeric, errors="coerce").corr()
        fig.add_trace(
            go.Heatmap(
                z=matrix.to_numpy(),
                x=names,
                y=names,
                colorscale="RdBu",
                zmin=-1,
                zmax=1,
                colorbar={"title": "相关系数"},
                hovertemplate="%{x} × %{y}<br>r=%{z:.4f}<extra></extra>",
            )
        )
        return
    if chart_type == "histogram":
        column = y_name or x_name
        values = _column(frame, column).dropna()
        fig.add_trace(
            go.Histogram(
                x=values,
                nbinsx=int(config.get("bins") or 20),
                marker_color=color,
                name=column,
            )
        )
        fig.update_xaxes(title_text=str(config.get("x_label") or column))
        fig.update_yaxes(title_text=str(config.get("y_label") or "频数"))
        return
    if chart_type == "box":
        columns = config.get("y_columns") or [y_name or x_name]
        for index, column in enumerate([str(value) for value in columns if value]):
            values = _column(frame, column).dropna()
            fig.add_trace(
                go.Box(
                    y=values,
                    name=column,
                    marker_color=color if index == 0 else None,
                    boxpoints="outliers",
                )
            )
        fig.update_yaxes(title_text=str(config.get("y_label") or "数值"))
        return
    if chart_type == "pie":
        labels = frame[x_name].astype(str)
        values = _column(frame, y_name)
        grouped = pd.DataFrame({"label": labels, "value": values}).dropna()
        grouped = grouped.groupby("label", sort=False)["value"].sum()
        fig.add_trace(
            go.Pie(
                labels=grouped.index,
                values=grouped.values,
                hole=float(config.get("donut") or 0),
            )
        )
        return
    if chart_type in {"fit", "residual", "calibration"}:
        points = list((run_results or {}).get("points") or [])
        if not points and chart_type == "calibration":
            points = list((run_results or {}).get("residuals") or [])
            for point in points:
                point.setdefault("x", point.get("concentration"))
                point.setdefault("y", point.get("response"))
                point.setdefault("fitted", point.get("fitted"))
        if not points and run_results:
            points = list(run_results.get("predictions") or [])
            for point in points:
                point.setdefault("x", point.get("row"))
                point.setdefault("y", point.get("observed"))
        if not points:
            raise ValueError("拟合/残差图必须关联一次成功且包含点位结果的 Analysis Run")
        x_values = [point.get("x") for point in points]
        y_values = [
            point.get("residual") if chart_type == "residual" else point.get("y")
            for point in points
        ]
        fig.add_trace(
            go.Scatter(
                x=x_values,
                y=y_values,
                mode="markers",
                name="残差" if chart_type == "residual" else "观测值",
                marker={"symbol": marker, "color": color},
            )
        )
        if chart_type != "residual":
            fig.add_trace(
                go.Scatter(
                    x=x_values,
                    y=[point.get("fitted") for point in points],
                    mode="lines",
                    name="拟合值",
                    line={"dash": line_style, "color": "#d58a52"},
                )
            )
        else:
            fig.add_hline(y=0, line_dash="dash", line_color="#59636b")
        return
    x_values = frame[x_name] if x_name else list(range(1, len(frame.index) + 1))
    y_columns = config.get("y_columns") or [y_name]
    y_columns = [str(name) for name in y_columns if name]
    if not y_columns:
        raise ValueError("必须选择 Y 轴列")
    errors = None
    error_type = ""
    if chart_type == "errorbar":
        errors, error_type = _error_values(frame, config)
    groups = (
        frame[group_name].astype(str)
        if group_name and group_name in frame.columns
        else pd.Series(["全部数据"] * len(frame.index), index=frame.index)
    )
    for y_index, y_column in enumerate(y_columns):
        numeric_y = _column(frame, y_column)
        for group_index, group in enumerate(dict.fromkeys(groups.tolist())):
            mask = groups == group if group_name else pd.Series(True, index=frame.index)
            if chart_type == "bar":
                temp = pd.DataFrame({"x": x_values, "y": numeric_y}).loc[mask].dropna()
                grouped = temp.groupby("x", sort=False)["y"].mean()
                x_data, y_data = grouped.index.tolist(), grouped.values.tolist()
            else:
                x_data = x_values.loc[mask].tolist()
                y_data = numeric_y.loc[mask].tolist()
            mode = "lines+markers" if chart_type in {"line", "errorbar"} else "markers"
            if chart_type == "comparison":
                mode = "lines+markers"
            trace_kwargs: dict[str, Any] = {
                "x": x_data,
                "y": y_data,
                "mode": mode,
                "name": f"{y_column} · {group}" if group_name else y_column,
                "marker": {
                    "symbol": marker,
                    "color": color if len(y_columns) == 1 else None,
                },
                "line": {"dash": line_style},
                "showlegend": bool(legend),
            }
            if chart_type == "errorbar":
                error_data = [
                    errors[index] for index, keep in enumerate(mask.tolist()) if keep
                ]
                trace_kwargs["error_y"] = {
                    "type": "data",
                    "array": error_data,
                    "visible": True,
                }
                trace_kwargs["name"] = f"{y_column} · ±{error_type}"
            fig.add_trace(go.Scatter(**trace_kwargs))


def build_plotly(
    frame: Any,
    config: dict[str, Any],
    *,
    run_results: dict[str, Any] | None = None,
) -> dict[str, Any]:
    import plotly.graph_objects as go

    chart_type = str(config.get("chart_type") or "scatter")
    if chart_type not in CHART_TYPES:
        raise ValueError(f"不支持的图表类型：{chart_type}")
    fig = go.Figure()
    _add_traces(fig, frame, chart_type, config, run_results)
    title = str(config.get("title") or CHART_TYPES[chart_type])
    plot_bgcolor = "#ffffff"
    paper_bgcolor = "#ffffff"
    fig.update_layout(
        title={"text": title, "x": 0.02},
        template="simple_white",
        width=max(480, min(1800, int(config.get("width") or 900))),
        height=max(320, min(1200, int(config.get("height") or 520))),
        font={
            "family": str(config.get("font") or "Microsoft YaHei, Noto Sans CJK SC, sans-serif"),
            "size": max(9, min(28, int(config.get("font_size") or 13))),
        },
        plot_bgcolor=plot_bgcolor,
        paper_bgcolor=paper_bgcolor,
        legend={
            "orientation": "h" if config.get("legend_position") in {"bottom", "top"} else "v",
            "x": 0.02 if config.get("legend_position") in {"top", "bottom", "left"} else 0.98,
            "y": 1.02 if config.get("legend_position") in {"top", "right"} else 0.02,
            "xanchor": "left" if config.get("legend_position") in {"top", "bottom", "left"} else "right",
            "yanchor": "bottom" if config.get("legend_position") == "top" else "auto",
        }
        if config.get("legend", True) else {},
        showlegend=bool(config.get("legend", True)),
        margin={"l": 72, "r": 28, "t": 64, "b": 72},
    )
    if chart_type not in {"pie", "heatmap", "correlation"}:
        fig.update_xaxes(
            title_text=str(config.get("x_label") or config.get("x") or ""),
            showgrid=bool(config.get("grid", True)),
            gridcolor="#e6ecec",
            zeroline=False,
        )
        fig.update_yaxes(
            title_text=str(config.get("y_label") or config.get("y") or ""),
            showgrid=bool(config.get("grid", True)),
            gridcolor="#e6ecec",
            zeroline=False,
        )
    return json.loads(fig.to_json())


def _font_family() -> list[str]:
    return ["Microsoft YaHei", "SimHei", "Noto Sans CJK SC", "DejaVu Sans"]


def build_matplotlib(
    frame: Any,
    config: dict[str, Any],
    *,
    run_results: dict[str, Any] | None = None,
) -> dict[str, bytes]:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    import pandas as pd

    plt.rcParams["font.sans-serif"] = _font_family()
    plt.rcParams["axes.unicode_minus"] = False
    plt.rcParams["font.size"] = max(9, min(28, int(config.get("font_size") or 13)))
    chart_type = str(config.get("chart_type") or "scatter")
    width = max(4.8, min(18, float(config.get("width") or 900) / 100))
    height = max(3.2, min(12, float(config.get("height") or 520) / 100))
    fig, ax = plt.subplots(figsize=(width, height), dpi=int(config.get("dpi") or 200))
    color = str(config.get("color") or "#2f6f78")
    marker = {
        "circle": "o",
        "square": "s",
        "diamond": "D",
        "triangle-up": "^",
        "o": "o",
        "s": "s",
        "D": "D",
        "^": "^",
    }.get(str(config.get("marker") or "circle"), "o")
    line_style = {
        "solid": "-",
        "dash": "--",
        "dot": ":",
        "-": "-",
        "--": "--",
        ":": ":",
    }.get(str(config.get("line_style") or "solid"), "-")
    x_name = str(config.get("x") or "")
    y_name = str(config.get("y") or "")
    if chart_type == "histogram":
        column = y_name or x_name
        ax.hist(_column(frame, column).dropna(), bins=int(config.get("bins") or 20), color=color)
        ax.set_xlabel(str(config.get("x_label") or column))
        ax.set_ylabel(str(config.get("y_label") or "频数"))
    elif chart_type == "box":
        columns = config.get("y_columns") or [y_name or x_name]
        ax.boxplot([_column(frame, column).dropna() for column in columns], tick_labels=columns)
        ax.set_ylabel(str(config.get("y_label") or "数值"))
    elif chart_type == "pie":
        values = _column(frame, y_name)
        grouped = pd.DataFrame({"label": frame[x_name].astype(str), "value": values}).dropna()
        grouped = grouped.groupby("label", sort=False)["value"].sum()
        ax.pie(grouped.values, labels=grouped.index, autopct="%1.1f%%")
        ax.axis("equal")
    elif chart_type in {"heatmap", "correlation"}:
        names = config.get("columns") or [
            str(column) for column in frame.columns
            if pd.to_numeric(frame[column], errors="coerce").notna().sum() >= 2
        ][:30]
        matrix = frame[names].apply(pd.to_numeric, errors="coerce").corr().to_numpy()
        image = ax.imshow(matrix, vmin=-1, vmax=1, cmap="RdBu_r")
        ax.set_xticks(range(len(names)), names, rotation=45, ha="right")
        ax.set_yticks(range(len(names)), names)
        fig.colorbar(image, ax=ax, shrink=0.82, label="相关系数")
    elif chart_type in {"fit", "residual", "calibration"}:
        points = list((run_results or {}).get("points") or [])
        if not points and chart_type == "calibration":
            points = list((run_results or {}).get("residuals") or [])
            for point in points:
                point.setdefault("x", point.get("concentration"))
                point.setdefault("y", point.get("response"))
        if not points:
            raise ValueError("拟合/残差图必须关联包含点位结果的 Analysis Run")
        xs = [point.get("x") for point in points]
        ys = [point.get("y") for point in points]
        if chart_type == "residual":
            ax.scatter(xs, [point.get("residual") for point in points], color=color, marker=marker)
            ax.axhline(0, color="#59636b", linestyle="--")
            ax.set_ylabel("残差")
        else:
            ax.scatter(xs, ys, color=color, marker=marker, label="观测值")
            ax.plot(xs, [point.get("fitted") for point in points], color="#d58a52", linestyle=line_style, label="拟合值")
            ax.legend()
            ax.set_ylabel(y_name or "响应")
        ax.set_xlabel(x_name or "自变量")
    else:
        x_values = frame[x_name] if x_name else np.arange(1, len(frame.index) + 1)
        columns = config.get("y_columns") or [y_name]
        errors = None
        if chart_type == "errorbar":
            errors, error_type = _error_values(frame, config)
            y_label = f"{y_name} (±{error_type})"
        else:
            y_label = y_name
        for column in columns:
            values = _column(frame, column)
            if chart_type == "bar":
                temp = pd.DataFrame({"x": x_values, "y": values}).dropna()
                grouped = temp.groupby("x", sort=False)["y"].mean()
                ax.bar(grouped.index.astype(str), grouped.values, color=color, label=column)
            elif chart_type == "line":
                ax.plot(x_values, values, marker=marker, linestyle=line_style, color=color, label=column)
            elif chart_type == "errorbar":
                ax.errorbar(x_values, values, yerr=errors, fmt=marker + line_style, color=color, capsize=4, label=column)
            else:
                ax.scatter(x_values, values, marker=marker, color=color, label=column)
        ax.set_xlabel(str(config.get("x_label") or x_name or "序号"))
        ax.set_ylabel(str(config.get("y_label") or y_label or "数值"))
        if config.get("legend", True):
            ax.legend()
    ax.set_title(str(config.get("title") or CHART_TYPES[chart_type]))
    ax.grid(bool(config.get("grid", True)), color="#e3e9e9", linewidth=0.7, alpha=0.8)
    fig.tight_layout()
    output: dict[str, bytes] = {}
    for extension in ("png", "svg", "pdf"):
        buffer = io.BytesIO()
        fig.savefig(buffer, format=extension, dpi=int(config.get("dpi") or 200), bbox_inches="tight")
        output[extension] = buffer.getvalue()
    plt.close(fig)
    return output


def generate_figure(
    frame: Any,
    config: dict[str, Any],
    *,
    run_results: dict[str, Any] | None = None,
    static: bool = True,
) -> tuple[dict[str, Any], dict[str, bytes]]:
    plotly = build_plotly(frame, config, run_results=run_results)
    files = build_matplotlib(frame, config, run_results=run_results) if static else {}
    return plotly, files
