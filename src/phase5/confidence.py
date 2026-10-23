"""
Phase 5 - overall confidence indicator for one candidate.

Transparent points, not a probability. The components are stored next to the
label so the interface can show why a candidate got its level.

  disease tier (Phase 3 validation)   A +2, B +1, C 0
  claim support                       >= 80% weighted support +2, >= 50% +1
  direct literature on drug+disease   a verified quote supports the hypothesis +1
  review warnings                     -1 if few known uses or a possible duplicate form
  any contradicted claim              -1

  High >= 4, Medium 2-3, Low <= 1
  Cap: if less than half of the claims are supported (weighted), the level is Low
  whatever the other points say, so a strong disease tier cannot carry an
  explanation that mostly failed validation.
"""

from __future__ import annotations

from .verify import PARTIAL, SUPPORTED

TIER_POINTS = {"A": 2, "B": 1, "C": 0}


def confidence(pack: dict, claims: list[dict]) -> dict:
    weights = {SUPPORTED: 1.0, PARTIAL: 0.5}
    support = (sum(weights.get(c["status"], 0.0) for c in claims) / len(claims)) if claims else 0.0
    direct_lit = any(
        c.get("type") == "hypothesis" and c["literature_check"].get("verdict") == "supports"
        for c in claims
    )
    contradicted = any("contradicted" in c.get("reason", "") for c in claims)

    components = {
        "tier": TIER_POINTS.get(pack.get("confidence_tier"), 0),
        "claim_support": 2 if support >= 0.8 else 1 if support >= 0.5 else 0,
        "direct_literature": 1 if direct_lit else 0,
        "warnings": -1 if pack.get("warnings") else 0,
        "contradiction": -1 if contradicted else 0,
    }
    score = sum(components.values())
    level = "High" if score >= 4 else "Medium" if score >= 2 else "Low"
    if support < 0.5:
        level = "Low"
    return {"level": level, "points": score, "support_ratio": round(support, 3), "components": components}
