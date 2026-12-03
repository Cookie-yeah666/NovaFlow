from __future__ import annotations

import io
import math
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterable

import numpy as np


SPEED_OF_LIGHT = 299_792_458.0
ELEMENTARY_CHARGE = 1.602176634e-19
REFERENCE_PLANCK = 6.62607015e-34


def _as_finite_number(
    value: Any,
    *,
    row_number: int,
    field_name: str,
    minimum: float | None = None,
    maximum: float | None = None,
) -> float:
    if value is None or (isinstance(value, str) and not value.strip()):
        raise ValueError(f"第 {row_number} 行的{field_name}不能为空")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"第 {row_number} 行的{field_name}不是有效数字") from exc
    if not math.isfinite(number):
        raise ValueError(f"第 {row_number} 行的{field_name}无效")
    if minimum is not None and number <= minimum:
        raise ValueError(f"第 {row_number} 行的{field_name}必须大于 {minimum}")
    if maximum is not None and number > maximum:
        raise ValueError(f"第 {row_number} 行的{field_name}不能超过 {maximum}")
    return number


def analyze_planck_measurements(rows: Iterable[dict[str, Any]]) -> dict[str, Any]:
    raw_rows = list(rows)
    if len(raw_rows) < 2:
        raise ValueError("至少需要 2 行原始测量记录")
    if len(raw_rows) > 500:
        raise ValueError("一次最多计算 500 行原始测量记录")

    grouped: defaultdict[float, list[float]] = defaultdict(list)
    for index, row in enumerate(raw_rows, start=1):
        if not isinstance(row, dict):
            raise ValueError(f"第 {index} 行必须是测量记录")
        wavelength = _as_finite_number(
            row.get("wavelength_nm"),
            row_number=index,
            field_name="波长",
            minimum=0,
            maximum=2000,
        )
        voltage = _as_finite_number(
            row.get("stopping_voltage_v"),
            row_number=index,
            field_name="截止电压",
            minimum=-20,
            maximum=20,
        )
        grouped[round(wavelength, 4)].append(voltage)

    if len(grouped) < 2:
        raise ValueError("至少需要两个不同的波长才能进行线性拟合")

    groups: list[dict[str, Any]] = []
    for wavelength in sorted(grouped, reverse=True):
        values = grouped[wavelength]
        frequency = SPEED_OF_LIGHT / (wavelength * 1e-9) / 1e14
        groups.append(
            {
                "wavelength_nm": wavelength,
                "frequency_1e14_hz": frequency,
                "mean_stopping_voltage_v": float(np.mean(values)),
                "sample_sd_v": float(np.std(values, ddof=1))
                if len(values) >= 2
                else 0.0,
                "repeats": len(values),
                "values_v": values,
            }
        )

    x = np.array([group["frequency_1e14_hz"] for group in groups], dtype=float)
    y = np.array(
        [group["mean_stopping_voltage_v"] for group in groups], dtype=float
    )
    sd = np.array([group["sample_sd_v"] for group in groups], dtype=float)
    slope, intercept = np.polyfit(x, y, 1)
    fitted = slope * x + intercept
    residual = y - fitted
    sse = float(np.sum(residual**2))
    sst = float(np.sum((y - np.mean(y)) ** 2))
    r_squared = 1.0 - sse / sst if sst > 0 else 1.0
    dof = len(groups) - 2
    residual_sd = math.sqrt(sse / dof) if dof > 0 else 0.0
    x_center = float(np.mean(x))
    sxx = float(np.sum((x - x_center) ** 2))
    slope_se = residual_sd / math.sqrt(sxx) if sxx > 0 else 0.0
    critical_t = 0.0
    if dof > 0:
        from scipy import stats

        critical_t = float(stats.t.ppf(0.975, df=dof))
        fitted_ci = critical_t * residual_sd * np.sqrt(
            1 / len(groups) + (x - x_center) ** 2 / sxx
        )
    else:
        fitted_ci = np.zeros_like(x)

    planck_constant = float(slope * 1e-14 * ELEMENTARY_CHARGE)
    planck_uncertainty = float(slope_se * 1e-14 * ELEMENTARY_CHARGE)
    warnings: list[str] = []
    for group in groups:
        if group["repeats"] == 1:
            warnings.append(
                f"{group['wavelength_nm']:.1f} nm 只有 1 次测量，无法估计样本标准差。"
            )
    if r_squared < 0.98:
        warnings.append("R² 低于 0.98，请检查离群点、波长分组或截止电压读数。")
    if np.any(fitted_ci > 0.15):
        warnings.append("部分频率点的不确定区间较宽，建议增加重复测量。")

    return {
        "measurement_count": len(raw_rows),
        "group_count": len(groups),
        "groups": [
            {
                **{key: value for key, value in group.items() if key != "values_v"},
                "values_v": [float(value) for value in group["values_v"]],
            }
            for group in groups
        ],
        "fit": {
            "slope_v_per_1e14_hz": float(slope),
            "intercept_v": float(intercept),
            "r_squared": float(r_squared),
            "slope_standard_error_v_per_1e14_hz": slope_se,
            "residual_standard_deviation_v": residual_sd,
            "confidence_t_critical": critical_t,
            "x_center_1e14_hz": x_center,
            "x_sum_of_squares": sxx,
            "planck_constant_j_s": planck_constant,
            "planck_constant_uncertainty_j_s": planck_uncertainty,
            "planck_relative_error_percent": abs(
                planck_constant - REFERENCE_PLANCK
            )
            / REFERENCE_PLANCK
            * 100,
        },
        "diagnostics": {
            "x_values": x.tolist(),
            "means_v": y.tolist(),
            "sample_sd_v": sd.tolist(),
            "fitted_v": fitted.tolist(),
            "residual_v": residual.tolist(),
            "fitted_95ci_v": fitted_ci.tolist(),
        },
        "warnings": warnings,
    }


def _configure_font() -> None:
    import matplotlib.pyplot as plt
    from matplotlib.font_manager import FontProperties, fontManager

    for path in (
        Path("C:/Windows/Fonts/msyh.ttc"),
        Path("C:/Windows/Fonts/simhei.ttf"),
        Path("C:/Windows/Fonts/simsun.ttc"),
    ):
        if path.exists():
            fontManager.addfont(str(path))
            plt.rcParams["font.family"] = FontProperties(fname=str(path)).get_name()
            break
    plt.rcParams.update(
        {
            "axes.unicode_minus": False,
            "svg.fonttype": "none",
            "pdf.fonttype": 42,
            "figure.facecolor": "white",
            "axes.facecolor": "white",
        }
    )


def render_planck_plot(
    analysis: dict[str, Any],
    *,
    title: str,
    data_status: str,
) -> dict[str, bytes]:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import patches

    _configure_font()
    groups = analysis["groups"]
    diagnostics = analysis["diagnostics"]
    fit = analysis["fit"]
    x = np.asarray(diagnostics["x_values"], dtype=float)
    y = np.asarray(diagnostics["means_v"], dtype=float)
    sd = np.asarray(diagnostics["sample_sd_v"], dtype=float)
    fitted = np.asarray(diagnostics["fitted_v"], dtype=float)
    residual = np.asarray(diagnostics["residual_v"], dtype=float)
    slope = float(fit["slope_v_per_1e14_hz"])
    intercept = float(fit["intercept_v"])
    r_squared = float(fit["r_squared"])

    fig = plt.figure(figsize=(7.2, 4.8))
    grid = fig.add_gridspec(
        2,
        2,
        width_ratios=(4.9, 1.45),
        height_ratios=(4.25, 1.05),
        left=0.085,
        right=0.965,
        bottom=0.18,
        top=0.79,
        wspace=0.16,
        hspace=0.10,
    )
    ax = fig.add_subplot(grid[0, 0])
    residual_ax = fig.add_subplot(grid[1, 0], sharex=ax)
    stats_ax = fig.add_subplot(grid[:, 1])

    point_color = "#0072B2"
    fit_color = "#D55E00"
    residual_color = "#009E73"
    guide_color = "#8A6A61"
    text_color = "#183538"
    muted_color = "#6C7B7D"
    grid_color = "#E8EDEF"

    ax.errorbar(
        x,
        y,
        yerr=sd,
        fmt="o",
        ms=7,
        color=point_color,
        markeredgecolor="white",
        markeredgewidth=1.1,
        ecolor="#52666A",
        elinewidth=0.9,
        capsize=3.5,
        capthick=0.9,
        zorder=3,
        label="实验均值 ± 样本标准差",
    )
    line_x = np.linspace(float(x.min()) - 0.08, float(x.max()) + 0.08, 200)
    line_y = slope * line_x + intercept
    ax.plot(
        line_x,
        line_y,
        color=fit_color,
        lw=1.65,
        label="线性拟合 · 95% 置信带",
        zorder=2,
    )
    residual_sd = float(fit.get("residual_standard_deviation_v") or 0)
    critical_t = float(fit.get("confidence_t_critical") or 0)
    x_center = float(fit.get("x_center_1e14_hz") or np.mean(x))
    sxx = float(fit.get("x_sum_of_squares") or 0)
    if critical_t > 0 and residual_sd > 0 and sxx > 0:
        line_ci = critical_t * residual_sd * np.sqrt(
            1 / len(x) + (line_x - x_center) ** 2 / sxx
        )
    else:
        line_ci = np.zeros_like(line_x)
    ax.fill_between(
        line_x,
        line_y - line_ci,
        line_y + line_ci,
        color=fit_color,
        alpha=0.13,
        linewidth=0,
    )

    if len(x) >= 2:
        slope_x1 = float(np.quantile(x, 0.46))
        slope_x2 = float(np.quantile(x, 0.92))
        slope_y1 = slope * slope_x1 + intercept
        slope_y2 = slope * slope_x2 + intercept
        ax.plot(
            [slope_x1, slope_x2],
            [slope_y1, slope_y1],
            color=guide_color,
            ls=(0, (3, 4)),
            lw=0.85,
            alpha=0.8,
        )
        ax.plot(
            [slope_x2, slope_x2],
            [slope_y1, slope_y2],
            color=guide_color,
            ls=(0, (3, 4)),
            lw=0.85,
            alpha=0.8,
        )
        ax.text(
            (slope_x1 + slope_x2) / 2,
            slope_y1 + 0.036,
            r"$\Delta f$",
            color=guide_color,
            ha="center",
            va="bottom",
            fontsize=8.5,
        )
        ax.text(
            slope_x2 + 0.055,
            (slope_y1 + slope_y2) / 2,
            r"$\Delta U_0$",
            color=guide_color,
            ha="left",
            va="center",
            fontsize=8.5,
        )

    x_padding = max(0.18, float(np.ptp(x)) * 0.05)
    y_padding = max(0.05, float(np.ptp(y)) * 0.12)
    ax.set_xlim(float(x.min()) - x_padding, float(x.max()) + x_padding)
    ax.set_ylim(float(y.min()) - y_padding, float(y.max()) + y_padding)
    ax.set_ylabel("截止电压  $U_0$ / V", labelpad=8)
    ax.tick_params(axis="both", labelsize=8, length=3, width=0.7, pad=3)
    ax.tick_params(labelbottom=False)
    ax.grid(axis="both", color=grid_color, lw=0.75)
    ax.set_axisbelow(True)
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    for spine in ("left", "bottom"):
        ax.spines[spine].set_color("#9AA9AC")
        ax.spines[spine].set_linewidth(0.75)
    ax.legend(
        loc="upper left",
        bbox_to_anchor=(0.0, 1.01),
        ncol=2,
        frameon=False,
        fontsize=7.5,
        handlelength=2.2,
        columnspacing=1.4,
        handletextpad=0.5,
        borderaxespad=0,
    )

    residual_mv = residual * 1000
    residual_ax.axhline(0, color="#AAB6B7", lw=0.8)
    residual_ax.vlines(x, 0, residual_mv, color=residual_color, lw=1.1, alpha=0.9)
    residual_ax.scatter(
        x,
        residual_mv,
        color=residual_color,
        s=30,
        edgecolor="white",
        linewidth=0.7,
        zorder=3,
    )
    residual_ax.set_ylabel("拟合残差 / mV", fontsize=7.5)
    residual_ax.set_xlabel(r"频率 $f$ / $10^{14}\,\mathrm{Hz}$")
    residual_limit = max(20.0, float(np.max(np.abs(residual_mv))) * 1.5)
    residual_ax.set_ylim(-residual_limit, residual_limit)
    residual_ax.tick_params(axis="both", labelsize=7.5, length=2.8, width=0.7, pad=3)
    residual_ax.grid(axis="y", color=grid_color, lw=0.7)
    residual_ax.set_axisbelow(True)
    for spine in ("top", "right"):
        residual_ax.spines[spine].set_visible(False)
    for spine in ("left", "bottom"):
        residual_ax.spines[spine].set_color("#9AA9AC")
        residual_ax.spines[spine].set_linewidth(0.75)

    stats_ax.set_xlim(0, 1)
    stats_ax.set_ylim(0, 1)
    stats_ax.axis("off")
    stats_ax.add_patch(
        patches.FancyBboxPatch(
            (0.015, 0.01),
            0.97,
            0.98,
            boxstyle="round,pad=0.018,rounding_size=0.035",
            transform=stats_ax.transAxes,
            facecolor="#F5F8F8",
            edgecolor="#DDE6E7",
            linewidth=0.9,
        )
    )
    stats_ax.text(
        0.10,
        0.93,
        "拟合结果",
        color="#26766F",
        fontsize=7.5,
        fontweight="bold",
        va="top",
        transform=stats_ax.transAxes,
    )
    stat_rows = [
        ("斜率  K", f"{slope:.4f}", r"V / $10^{14}$ Hz"),
        ("拟合优度", f"R² = {r_squared:.4f}", "决定系数"),
        (
            "普朗克常数",
            f"{fit['planck_constant_j_s'] / 1e-34:.2f}",
            r"× 10$^{-34}$ J·s",
        ),
        (
            "观测规模",
            f"{analysis['group_count']} × {analysis['measurement_count']}",
            "波长组 × 原始记录",
        ),
    ]
    row_positions = (0.775, 0.585, 0.395, 0.205)
    for (label, value, unit), row_y in zip(stat_rows, row_positions):
        stats_ax.text(
            0.10,
            row_y,
            label,
            color=muted_color,
            fontsize=6.7,
            va="top",
            transform=stats_ax.transAxes,
        )
        stats_ax.text(
            0.10,
            row_y - 0.060,
            value,
            color=text_color,
            fontsize=12.5,
            fontweight="bold",
            va="top",
            transform=stats_ax.transAxes,
        )
        stats_ax.text(
            0.10,
            row_y - 0.120,
            unit,
            color=muted_color,
            fontsize=6.3,
            va="top",
            transform=stats_ax.transAxes,
        )
        if row_y > 0.22:
            stats_ax.plot(
                [0.10, 0.90],
                [row_y - 0.145, row_y - 0.145],
                color="#E2E9EA",
                lw=0.7,
                transform=stats_ax.transAxes,
            )

    fig.text(
        0.085,
        0.945,
        title[:80],
        fontsize=14.5,
        fontweight="bold",
        color=text_color,
        ha="left",
        va="top",
    )
    fig.text(
        0.086,
        0.875,
        f"{data_status[:30]}  ·  {analysis['group_count']} 个波长组  ·  "
        f"{analysis['measurement_count']} 条原始记录  ·  误差棒为样本标准差",
        fontsize=7.6,
        color=muted_color,
        ha="left",
        va="top",
    )
    fig.text(
        0.086,
        0.022,
        "计算结果由当前工作表中的原始记录实时生成；修改数据后请重新计算。",
        fontsize=6.8,
        color="#7B898B",
        ha="left",
        va="bottom",
    )

    output: dict[str, bytes] = {}
    for extension in ("svg", "png"):
        buffer = io.BytesIO()
        fig.savefig(
            buffer,
            format=extension,
            dpi=300 if extension == "png" else None,
            bbox_inches="tight",
            facecolor="white",
        )
        output[extension] = buffer.getvalue()
    plt.close(fig)
    return output
