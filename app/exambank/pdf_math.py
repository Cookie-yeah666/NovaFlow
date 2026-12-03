"""A small, dependency-free LaTeX-to-ReportLab converter.

PDF export should look typeset, not print raw ``$...$``.  This is not a
full TeX engine; it covers the symbols and scripts that appear in the
campus question bank and falls back to Unicode text for anything unknown.
"""

from __future__ import annotations

import re
from xml.sax.saxutils import escape

_SYMBOLS = {
    "oplus": "⊕", "ominus": "⊖", "otimes": "⊗", "cup": "∪", "cap": "∩",
    "times": "×", "div": "÷", "pm": "±", "mp": "∓", "cdot": "·", "cdots": "⋯",
    "ldots": "…", "dots": "…", "le": "≤", "leq": "≤", "ge": "≥", "geq": "≥",
    "ne": "≠", "neq": "≠", "approx": "≈", "equiv": "≡", "infty": "∞",
    "sum": "∑", "prod": "∏", "int": "∫", "partial": "∂", "nabla": "∇",
    "rightarrow": "→", "to": "→", "leftarrow": "←", "leftrightarrow": "↔",
    "forall": "∀", "exists": "∃", "notin": "∉", "in": "∈", "ni": "∋",
    "subset": "⊂", "subseteq": "⊆", "supset": "⊃", "supseteq": "⊇",
    "nsubseteq": "⊈", "nsupseteq": "⊉", "setminus": "∖", "emptyset": "∅",
    "varnothing": "∅", "langle": "⟨", "rangle": "⟩", "mid": "∣", "vert": "|",
    "Vert": "‖", "sqrt": "√", "alpha": "α", "beta": "β", "gamma": "γ",
    "delta": "δ", "epsilon": "ε", "theta": "θ", "lambda": "λ", "mu": "μ",
    "pi": "π", "rho": "ρ", "sigma": "σ", "tau": "τ", "phi": "φ", "omega": "ω",
    "Delta": "Δ", "Sigma": "Σ", "Omega": "Ω", "Phi": "Φ", "Pi": "Π",
}
_KNOWN = set(_SYMBOLS) | {
    "frac", "text", "mathrm", "mathbf", "mathbb", "mathcal", "mathfrak",
    "operatorname", "left", "right", "bigl", "bigr", "Bigl", "Bigr",
}
_MATH_RE = re.compile(r"\$\$(.+?)\$\$|\$(.+?)\$", re.S)
_SUPER_RE = re.compile(r"\^\{([^{}]*)\}|\^([A-Za-z0-9+\-])")
_SUB_RE = re.compile(r"_\{([^{}]*)\}|_([A-Za-z0-9+\-])")
_FRAC_RE = re.compile(r"\\frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}")
_SQRT_RE = re.compile(r"\\sqrt\s*\{([^{}]*)\}")
_CMD_RE = re.compile(r"\\([A-Za-z]+)")


def _escape_math(text: str) -> str:
    value = escape(text)
    value = _FRAC_RE.sub(lambda m: f"({m.group(1)})/({m.group(2)})", value)
    value = _SQRT_RE.sub(lambda m: f"√({m.group(1)})", value)
    value = _SUPER_RE.sub(lambda m: f"<super>{m.group(1) or m.group(2)}</super>", value)
    value = _SUB_RE.sub(lambda m: f"<sub>{m.group(1) or m.group(2)}</sub>", value)
    value = _CMD_RE.sub(lambda m: _SYMBOLS.get(m.group(1), m.group(1)), value)
    value = value.replace("\\left", "").replace("\\right", "")
    value = value.replace("\\,", " ").replace("\\;", " ").replace("\\!", "")
    value = value.replace("\\{", "{").replace("\\}", "}")
    value = value.replace("{", "").replace("}", "")
    return value


def to_reportlab(text: str, math_font: str | None = None) -> str:
    """Convert mixed Chinese/LaTeX text to safe ReportLab Paragraph markup."""
    value = str(text or "")
    out: list[str] = []
    pos = 0
    for match in _MATH_RE.finditer(value):
        out.append(escape(value[pos:match.start()]))
        body = match.group(1) or match.group(2) or ""
        markup = _escape_math(body)
        if math_font:
            markup = f'<font name="{math_font}">{markup}</font>'
        out.append(markup)
        pos = match.end()
    out.append(escape(value[pos:]))
    return "".join(out).replace("\n", "<br/>")
