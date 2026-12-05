"""Deterministic stand-in for the assistant model (LLM_PROVIDER=mock).

Routes the request to a tool by keywords, then answers with the tools' own summaries. Crude next to
a real model, but it exercises the same loop, permission checks, confirmation flow and audit trail.
Like the real model is told to, it treats tool results as data: it only copies their summaries."""
import re

from app.ai.providers import GenerationRequest, mock_handler
from app.assistant.tools import PR_NUMBER

_NAME = re.compile(r"\b(?:about|from|supplier|with|for)\s+([A-Z][\w&.'-]*(?:\s+[A-Z][\w&.'-]*)*)")


def _request(prompt: str) -> str:
    m = re.search(r"Current request:\s*(.+)\Z", prompt, re.S)
    return m.group(1).strip() if m else ""


def _supplier_name(text: str) -> str | None:
    quoted = re.search(r"[\"“']([^\"”']{3,})[\"”']", text)
    if quoted:
        return quoted.group(1)
    for m in _NAME.finditer(text):
        name = m.group(1)
        if not PR_NUMBER.fullmatch(name) and name.split()[0] not in {"PR", "I", "The"}:
            return name
    return None


def route(text: str) -> dict | None:
    low = text.lower()
    pr = PR_NUMBER.search(text)
    pr_ref = pr.group(0).upper() if pr else None
    if re.search(r"\b(draft|prepare|raise|create|make)\b.*\b(po|purchase order)\b", low):
        name = _supplier_name(text.replace(pr_ref or "\0", ""))
        return {"tool": "prepare_draft_po", "purchase_request": pr_ref, "quotation": name}
    if pr_ref and re.search(r"compar|quot|best|cheapest|rank|recommend|which supplier", low):
        return {"tool": "compare_quotations", "purchase_request": pr_ref}
    if re.search(r"polic|allowed|rule|require|threshold|approval|warranty|advance|limit", low):
        return {"tool": "search_policies", "query": text}
    name = _supplier_name(text)
    if name:
        return {"tool": "get_supplier_info", "supplier": name}
    return None


@mock_handler("assistant_step")
def mock_assistant_step(req: GenerationRequest) -> dict:
    summaries = re.findall(r"^summary: (.+)$", req.prompt, re.M)
    if summaries:
        return {"action": "answer", "answer": " ".join(summaries)}
    call = route(_request(req.prompt))
    if call is None:
        return {"action": "answer", "answer": "I can look up suppliers, search your policies, "
                "compare the quotations on a request, or draft a purchase order. What do you need?"}
    return {"action": "call_tool", "tool_call": call}
