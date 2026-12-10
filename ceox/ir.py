"""Mark posts that look like earnings, product, or investor-relations content."""

from __future__ import annotations

import re

# Tight on purpose: generic words like "results" alone are not enough.
_IR_RE = re.compile(
    r"("
    r"\bearnings\b|"
    r"\bguidance\b|"
    r"\binvestor\s+day\b|"
    r"\b10-[kq]\b|"
    r"\bearnings\s+call\b|"
    r"\bproduct\s+launch\b|"
    r"\bunveils?\b|"
    r"\bquarterly\s+results\b|"
    r"\bq[1-4]\s+(results|earnings|revenue|fy\d{2,4})\b|"
    r"\bfy\d{2,4}\s+(results|earnings|revenue)\b|"
    r"\brevenue\s+(grew|growth|of|rose|up)\b|"
    r"\bfiscal\s+(q[1-4]|year|quarter)\b|"
    r"\bwe(?:'re| are)\s+(launching|announcing|reporting)\b"
    r")",
    re.IGNORECASE,
)


def ir_reasons(text: str, ticker: str | None = None) -> list[str]:
    """Return short reason codes. Empty list means not IR-flagged."""
    if not text:
        return []
    reasons: list[str] = []
    if _IR_RE.search(text):
        reasons.append("ir_keywords")
    if ticker:
        sym = ticker.split(".")[0].strip().upper()
        if sym and re.search(rf"\${re.escape(sym)}\b", text):
            # A cashtag alone is not IR. Require it alongside a finance word.
            if re.search(r"\b(earnings|revenue|guidance|quarter|results)\b", text, re.I):
                reasons.append("cashtag_finance")
    # de-dupe, stable
    out: list[str] = []
    for r in reasons:
        if r not in out:
            out.append(r)
    return out


def is_ir_post(text: str, ticker: str | None = None) -> bool:
    return bool(ir_reasons(text, ticker))
