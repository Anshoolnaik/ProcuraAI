"""Supplier comparison agent (AI part): explains a recommendation that code already made.

The choice of supplier and every number come from deterministic scoring and policy checks.
The LLM only writes a short explanation for the approver, and it sees nothing but those figures
and supplier names (no document text, so injected instructions can't reach it). Its output is
checked in code:
- it must name the supplier code selected;
- every figure of 3+ digits it mentions must appear in the facts it was given.
If either check fails, a plain template explanation is used instead and the reason is recorded.
"""
import json
import re

from pydantic import BaseModel, ConfigDict, Field

from app.ai.client import AICallContext, get_ai_client
from app.ai.errors import AIError

OPERATION = "supplier_recommendation"


class Explanation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    recommended_supplier: str = Field(description="Exactly the supplier name given as selected.")
    summary: str = Field(min_length=20, max_length=900)


SYSTEM_PROMPT = """You explain a supplier recommendation to a procurement approver.

The selection has already been made by the company's scoring rules; do not change it.
Write 2-4 plain sentences: why the selected supplier ranks first (cite the figures given), the main
trade-off versus the runner-up, and any supplier excluded for a policy failure and why.
Use only the facts provided. Do not invent numbers, suppliers or terms. Amounts are in INR."""

_FIGURE = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _figures(text: str) -> set[str]:
    out = set()
    for m in _FIGURE.findall(text):
        plain = m.replace(",", "")
        if len(plain.split(".")[0]) >= 3:
            out.add(plain.rstrip("0").rstrip(".") if "." in plain else plain)
    return out


def template(facts: dict) -> str:
    sel = facts.get("selected")
    if not sel:
        return "No quotation can be recommended: " + "; ".join(facts.get("blockers") or ["no eligible quotation"]) + "."
    parts = [f"{sel['supplier']} is recommended with a weighted score of {sel['score']} "
             f"for a total of INR {sel['total']}."]
    if facts.get("runner_up"):
        r = facts["runner_up"]
        parts.append(f"The next best is {r['supplier']} (score {r['score']}, INR {r['total']}).")
    if facts.get("excluded"):
        parts.append("Excluded: " + "; ".join(f"{e['supplier']} ({', '.join(e['reasons'])})"
                                             for e in facts["excluded"]) + ".")
    return " ".join(parts)


def explain(facts: dict, ctx: AICallContext) -> tuple[str, str, str | None]:
    """Returns (explanation, source 'ai'|'template', note)."""
    sel = facts.get("selected")
    if not sel:
        return template(facts), "template", None
    facts_json = json.dumps(facts, ensure_ascii=False, indent=1)
    try:
        res = get_ai_client().generate_structured(
            ctx, schema=Explanation, system=SYSTEM_PROMPT,
            prompt=f"Selected supplier: {sel['supplier']}\n\nFacts:\n{facts_json}",
        )
    except AIError as e:
        return template(facts), "template", f"AI explanation unavailable ({e.error_type})"
    out = res.data
    if out.recommended_supplier.strip().lower() != sel["supplier"].strip().lower():
        return template(facts), "template", "AI named a different supplier; explanation discarded"
    unknown = _figures(out.summary) - _figures(facts_json)
    if unknown:
        return template(facts), "template", f"AI used figures not in the facts ({', '.join(sorted(unknown))})"
    return out.summary, "ai", None
