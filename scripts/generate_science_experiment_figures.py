from __future__ import annotations

import csv
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib import patches
from matplotlib.font_manager import FontProperties, fontManager
from scipy import stats


ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = ROOT / "static" / "science-assets"
FIGURE_DIR = OUTPUT_DIR / "figures"
DATA_PATH = OUTPUT_DIR / "planck_demo_measurements.csv"
SUMMARY_PATH = OUTPUT_DIR / "planck_measurement_summary.csv"
FIT_SUMMARY_PATH = OUTPUT_DIR / "planck_stopping_voltage_summary.json"
CONTRACT_PATH = OUTPUT_DIR / "planck_figure_contract.json"

INK = "#183538"
MUTED = "#5f706f"
TEAL = "#26766f"
TEAL_LIGHT = "#dcece8"
GOLD = "#bb8f46"
RED = "#a6544b"
GRID = "#d9e3e0"


def configure_font() -> None:
    candidates = [
        Path("C:/Windows/Fonts/msyh.ttc"),
        Path("C:/Windows/Fonts/simhei.ttf"),
        Path("C:/Windows/Fonts/simsun.ttc"),
    ]
    for path in candidates:
        if path.exists():
            fontManager.addfont(str(path))
            name = FontProperties(fname=str(path)).get_name()
            plt.rcParams["font.family"] = name
            break
    plt.rcParams.update(
        {
            "axes.unicode_minus": False,
            "figure.facecolor": "white",
            "axes.facecolor": "white",
            "axes.edgecolor": "#6f817e",
            "axes.labelcolor": INK,
            "xtick.color": MUTED,
            "ytick.color": MUTED,
            "text.color": INK,
            "svg.fonttype": "none",
            "pdf.fonttype": 42,
            "savefig.facecolor": "white",
        }
    )


def build_demo_data() -> dict[str, np.ndarray]:
    # Clearly labelled illustrative data: five commonly available spectral lines,
    # with five repeated stopping-voltage readings at each frequency.
    wavelength_nm = np.array([577.0, 546.1, 435.8, 404.7, 365.0])
    frequency = 299_792_458.0 / (wavelength_nm * 1e-9) / 1e14
    means = np.array([0.44, 0.57, 1.16, 1.30, 1.70])
    sd = np.array([0.018, 0.020, 0.024, 0.021, 0.026])
    # Symmetric standardized deviations give an exact target mean and sample SD
    # for n=5 while keeping the example deterministic and easy to audit.
    deviations = np.array(
        [-1.2649110640673518, -0.6324555320336759, 0.0, 0.6324555320336759, 1.2649110640673518]
    )
    raw = means[:, None] + sd[:, None] * deviations[None, :]
    measured_means = raw.mean(axis=1)
    measured_sd = raw.std(axis=1, ddof=1)
    slope, intercept = np.polyfit(frequency, measured_means, 1)
    fitted = slope * frequency + intercept
    residual = measured_means - fitted
    r2 = 1 - np.sum(residual**2) / np.sum((measured_means - measured_means.mean()) ** 2)
    return {
        "wavelength_nm": wavelength_nm,
        "frequency_1e14_hz": frequency,
        "raw_stopping_voltage_v": raw,
        "stopping_voltage_v": measured_means,
        "sd_v": measured_sd,
        "slope": np.array([slope]),
        "intercept": np.array([intercept]),
        "r_squared": np.array([r2]),
        "residual_v": residual,
    }


def write_data(data: dict[str, np.ndarray]) -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    with DATA_PATH.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "wavelength_nm",
                "frequency_1e14_hz",
                "replicate_id",
                "stopping_voltage_v",
            ]
        )
        for index, wavelength in enumerate(data["wavelength_nm"]):
            for replicate_index, value in enumerate(
                data["raw_stopping_voltage_v"][index], start=1
            ):
                writer.writerow(
                    [
                        f"{wavelength:.1f}",
                        f"{data['frequency_1e14_hz'][index]:.4f}",
                        replicate_index,
                        f"{value:.3f}",
                    ]
                )

    with SUMMARY_PATH.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "wavelength_nm",
                "frequency_1e14_hz",
                "mean_stopping_voltage_v",
                "sample_sd_v",
                "repeats",
            ]
        )
        for index, wavelength in enumerate(data["wavelength_nm"]):
            writer.writerow(
                [
                    f"{wavelength:.1f}",
                    f"{data['frequency_1e14_hz'][index]:.4f}",
                    f"{data['stopping_voltage_v'][index]:.3f}",
                    f"{data['sd_v'][index]:.3f}",
                    5,
                ]
            )


def draw_apparatus() -> None:
    fig, ax = plt.subplots(figsize=(10.2, 4.8), constrained_layout=True)
    ax.set_xlim(0, 12)
    ax.set_ylim(0, 5.2)
    ax.set_aspect("equal")
    ax.axis("off")

    ax.plot([0.55, 11.4], [0.7, 0.7], color="#9aa8a5", lw=5, solid_capstyle="round")
    ax.plot([0.55, 11.4], [0.55, 0.55], color="#d3dcda", lw=2, solid_capstyle="round")

    lamp = patches.FancyBboxPatch(
        (0.8, 1.35),
        1.65,
        2.1,
        boxstyle="round,pad=0.08,rounding_size=0.18",
        facecolor=TEAL_LIGHT,
        edgecolor=TEAL,
        linewidth=2,
    )
    ax.add_patch(lamp)
    ax.add_patch(patches.Circle((1.62, 2.4), 0.5, facecolor="white", edgecolor=INK, lw=1.7))
    ax.plot([1.25, 1.99], [2.4, 2.4], color=GOLD, lw=3)
    ax.plot([1.62, 1.62], [2.03, 2.77], color=GOLD, lw=3)
    ax.text(1.62, 1.05, "单色光源", ha="center", va="top", fontsize=11)

    ax.add_patch(
        patches.FancyBboxPatch(
            (2.95, 1.55),
            0.32,
            1.75,
            boxstyle="round,pad=0.04,rounding_size=0.04",
            facecolor="#fff2cf",
            edgecolor=GOLD,
            lw=1.4,
        )
    )
    ax.text(3.11, 1.05, "滤光片", ha="center", va="top", fontsize=10)
    ax.add_patch(patches.Ellipse((3.85, 2.42), 0.38, 1.28, facecolor="#f4faf7", edgecolor=TEAL, lw=1.8))
    ax.text(3.85, 1.05, "透镜", ha="center", va="top", fontsize=10)

    for y in (2.15, 2.65):
        ax.annotate(
            "",
            xy=(5.0, y),
            xytext=(2.5, y),
            arrowprops={"arrowstyle": "-", "color": GOLD, "lw": 1.8, "linestyle": (0, (5, 4))},
        )
    ax.text(4.00, 3.10, "频率 f 可调", color=MUTED, fontsize=10)
    ax.annotate("", xy=(4.95, 2.95), xytext=(3.95, 2.95), arrowprops={"arrowstyle": "->", "color": MUTED, "lw": 1.1})

    tube = patches.FancyBboxPatch(
        (5.05, 1.15),
        3.2,
        2.55,
        boxstyle="round,pad=0.08,rounding_size=0.32",
        facecolor="#fbfdfc",
        edgecolor=INK,
        lw=2,
    )
    ax.add_patch(tube)
    ax.add_patch(patches.Circle((5.92, 2.52), 0.42, facecolor=TEAL_LIGHT, edgecolor=TEAL, lw=1.8))
    ax.add_patch(patches.Circle((7.35, 2.52), 0.42, facecolor="#fff2d7", edgecolor=GOLD, lw=1.8))
    ax.text(5.92, 2.52, "K", ha="center", va="center", fontsize=15, fontweight="bold")
    ax.text(7.35, 2.52, "A", ha="center", va="center", fontsize=15, fontweight="bold")
    ax.text(6.63, 0.98, "光电管", ha="center", va="top", fontsize=11)
    ax.text(6.63, 1.55, "阴极 K    阳极 A", ha="center", va="center", fontsize=9, color=MUTED)

    ax.plot([5.92, 5.92, 7.35, 7.35], [2.94, 4.05, 4.05, 2.94], color=TEAL, lw=2)
    ax.plot([7.35, 9.95, 9.95], [4.05, 4.05, 3.2], color=TEAL, lw=2)
    ax.add_patch(patches.Circle((9.95, 2.64), 0.5, facecolor="white", edgecolor=INK, lw=1.8))
    ax.plot([9.95, 9.95], [2.48, 2.64], color=INK, lw=1.4)
    ax.plot([9.95, 10.14], [2.64, 2.82], color=RED, lw=1.4)
    ax.text(9.95, 1.90, "微电流计", ha="center", va="center", fontsize=10)

    ax.plot([7.35, 10.85], [3.35, 3.35], color=TEAL, lw=2)
    ax.plot([10.85, 10.85], [3.35, 2.0], color=TEAL, lw=2)
    ax.add_patch(patches.Rectangle((10.72, 1.62), 0.26, 0.38, facecolor="white", edgecolor=RED, lw=1.6))
    ax.plot([10.85, 10.85], [1.62, 1.18], color=RED, lw=2)
    ax.text(10.85, 0.98, "反向电压 U", ha="center", va="top", fontsize=10, color=RED)

    ax.text(0.7, 4.65, "光电效应测量装置", fontsize=15, fontweight="bold", ha="left")
    ax.text(
        0.7,
        4.38,
        "单色光经滤光片与透镜照射阴极 K；调节反向电压使光电流归零。",
        fontsize=9,
        color=MUTED,
    )
    FIGURE_DIR.mkdir(parents=True, exist_ok=True)
    fig.savefig(FIGURE_DIR / "planck_apparatus.svg", bbox_inches="tight")
    fig.savefig(FIGURE_DIR / "planck_apparatus.png", dpi=300, bbox_inches="tight")
    plt.close(fig)


def draw_stopping_voltage(data: dict[str, np.ndarray]) -> None:
    x = data["frequency_1e14_hz"]
    y = data["stopping_voltage_v"]
    sd = data["sd_v"]
    slope = float(data["slope"][0])
    intercept = float(data["intercept"][0])
    r2 = float(data["r_squared"][0])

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
        elinewidth=1.05,
        capsize=3.5,
        capthick=1.05,
        zorder=3,
        label="实验均值 ± 样本标准差（$n=5$）",
    )
    line_x = np.linspace(x.min() - 0.08, x.max() + 0.08, 200)
    fitted_at_points = slope * x + intercept
    residual_sd = float(
        np.sqrt(np.sum((y - fitted_at_points) ** 2) / (len(x) - 2))
    )
    x_center = float(np.mean(x))
    sxx = float(np.sum((x - x_center) ** 2))
    critical_t = float(stats.t.ppf(0.975, df=len(x) - 2))
    fit_ci = critical_t * residual_sd * np.sqrt(
        1 / len(x) + (line_x - x_center) ** 2 / sxx
    )
    ax.plot(
        line_x,
        slope * line_x + intercept,
        color=fit_color,
        lw=1.65,
        label="线性拟合 · 95% 置信带",
        zorder=2,
    )
    ax.fill_between(
        line_x,
        slope * line_x + intercept - fit_ci,
        slope * line_x + intercept + fit_ci,
        color=fit_color,
        alpha=0.13,
        linewidth=0,
    )

    slope_x1, slope_x2 = 6.28, 7.90
    slope_y1 = slope * slope_x1 + intercept
    slope_y2 = slope * slope_x2 + intercept
    ax.plot(
        [slope_x1, slope_x2],
        [slope_y1, slope_y1],
        color=guide_color,
        ls=(0, (3, 4)),
        lw=0.9,
        alpha=0.8,
    )
    ax.plot(
        [slope_x2, slope_x2],
        [slope_y1, slope_y2],
        color=guide_color,
        ls=(0, (3, 4)),
        lw=0.9,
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

    ax.set_ylabel("截止电压  $U_0$ / V", labelpad=8)
    ax.set_ylim(0.32, 1.84)
    ax.set_xlim(x.min() - 0.16, x.max() + 0.20)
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

    residual_mv = data["residual_v"] * 1000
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
    residual_ax.set_ylim(-65, 42)
    residual_ax.set_yticks([-60, -30, 0, 30])
    residual_ax.tick_params(axis="both", labelsize=7.5, length=2.8, width=0.7, pad=3)
    residual_ax.grid(axis="y", color=grid_color, lw=0.7)
    residual_ax.set_axisbelow(True)
    for spine in ("top", "right"):
        residual_ax.spines[spine].set_visible(False)
    for spine in ("left", "bottom"):
        residual_ax.spines[spine].set_color("#9AA9AC")
        residual_ax.spines[spine].set_linewidth(0.75)

    elementary_charge = 1.602176634e-19
    planck_estimate = slope * 1e-14 * elementary_charge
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
        color=TEAL,
        fontsize=7,
        fontweight="bold",
        va="top",
        transform=stats_ax.transAxes,
    )
    stat_rows = [
        ("斜率  K", f"{slope:.4f}", r"V / $10^{14}$ Hz"),
        ("拟合优度", f"R² = {r2:.4f}", "决定系数"),
        ("普朗克常数", f"{planck_estimate / 1e-34:.2f}", r"× 10$^{-34}$ J·s"),
        ("观测规模", "5 × 5", "频率点 × 重复次数"),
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
        "截止电压与入射光频率呈线性关系",
        fontsize=14.5,
        fontweight="bold",
        color=text_color,
        ha="left",
        va="top",
    )
    fig.text(
        0.086,
        0.875,
        "光电效应测量  ·  5 个频率点  ·  每组 5 次重复  ·  误差棒为样本标准差",
        fontsize=7.6,
        color=muted_color,
        ha="left",
        va="top",
    )
    fig.text(
        0.086,
        0.022,
        "示意数据，仅演示测量、拟合与作图方法；正式报告请替换为你的原始记录。",
        fontsize=6.8,
        color="#7B898B",
        ha="left",
        va="bottom",
    )

    FIGURE_DIR.mkdir(parents=True, exist_ok=True)
    fig.savefig(FIGURE_DIR / "planck_stopping_voltage.svg", bbox_inches="tight")
    fig.savefig(FIGURE_DIR / "planck_stopping_voltage.png", dpi=300, bbox_inches="tight")
    plt.close(fig)

    summary = {
        "slope_v_per_1e14_hz": round(slope, 6),
        "intercept_v": round(intercept, 6),
        "r_squared": round(r2, 6),
        "slope_standard_error_v_per_1e14_hz": round(
            residual_sd / np.sqrt(sxx), 6
        ),
        "planck_constant_j_s": float(f"{planck_estimate:.9e}"),
        "frequency_points": int(len(x)),
        "repeats_per_point": 5,
        "total_measurements": int(len(x) * 5),
        "display_note": "示意数据，仅用于说明截止电压—频率作图方法，不替代用户真实实验记录。",
    }
    FIT_SUMMARY_PATH.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def main() -> None:
    configure_font()
    OUTDIR = OUTPUT_DIR
    OUTDIR.mkdir(parents=True, exist_ok=True)
    FIGURE_DIR.mkdir(parents=True, exist_ok=True)
    data = build_demo_data()
    write_data(data)
    draw_apparatus()
    draw_stopping_voltage(data)
    CONTRACT_PATH.write_text(
        json.dumps(
            {
                "figure_id": "fig-planck-stopping-voltage",
                "core_conclusion": "截止电压随入射光频率线性增大，其斜率用于计算普朗克常数。",
                "evidence_chain": [
                    "5 个频率点",
                    "每个频率 5 次独立重复",
                    "均值与样本标准差",
                    "普通最小二乘拟合",
                    "95% 拟合置信带",
                    "残差检查",
                ],
                "layout": "quantitative-grid",
                "backend": "Python / Matplotlib",
                "panels": {
                    "main": "frequency-response scatter with error bars and linear fit",
                    "residual": "fit residual diagnostic",
                },
                "error_bars": "mean ± sample standard deviation; n=5 per frequency",
                "confidence_band": "95% confidence interval for the fitted mean response",
                "exports": ["SVG", "PNG @ 300 dpi"],
                "source_data": "planck_demo_measurements.csv",
                "summary_data": "planck_measurement_summary.csv",
                "data_status": "illustrative",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "outputs": [
                    str(FIGURE_DIR / "planck_apparatus.svg"),
                    str(FIGURE_DIR / "planck_apparatus.png"),
                    str(FIGURE_DIR / "planck_stopping_voltage.svg"),
                    str(FIGURE_DIR / "planck_stopping_voltage.png"),
                    str(DATA_PATH),
                    str(SUMMARY_PATH),
                    str(FIT_SUMMARY_PATH),
                    str(CONTRACT_PATH),
                ]
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
