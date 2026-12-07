"""Deterministic stand-ins for the LLM, used when LLM_PROVIDER=mock (tests, CI, keyless demos).

The quotation parser is rule-based: it understands the common layouts (Markdown tables, aligned
text columns, 'Qty .. Rate ..' lines) well enough to exercise the whole pipeline offline. With
Gemini configured, the real model does the extraction instead; everything downstream (validation,
recomputed totals, supplier matching, review) is identical in both modes.

Like the real model is instructed to, the mock never obeys embedded instructions: it reports them.
"""
import re
from datetime import datetime

from app.ai.providers import GenerationRequest, mock_handler
from app.ai.safety import scan_for_injection

_FENCE = re.compile(r"<untrusted_[a-z]+_[0-9a-f]+>\n(.*)\n</untrusted_[a-z]+_[0-9a-f]+>", re.S)
_MONEY = r"(\d[\d,]*(?:\.\d+)?)"


def fenced_content(prompt: str) -> str:
    m = _FENCE.search(prompt)
    return m.group(1) if m else prompt


def _num(s: str | None) -> str | None:
    """Plain number, or None when the document has no figure (blank, 'n/a', 'TBD')."""
    if not s:
        return None
    s = s.replace(",", "").strip()
    return s if re.fullmatch(r"\d+(\.\d+)?", s) else None


def _date(s: str | None) -> str | None:
    if not s:
        return None
    s = s.strip().rstrip(".")
    for fmt in ("%d %B %Y", "%d-%b-%Y", "%d %b %Y", "%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _field(text: str, labels: str) -> str | None:
    # optional list numbering ("1. Delivery: ...") before the label
    m = re.search(rf"(?im)^[\s|*-]*(?:\d+[.)]\s*)?(?:{labels})\**\s*[:|]\s*\**\s*([^\n|]+)", text)
    return m.group(1).strip(" *|") if m else None


def _amount_after(text: str, labels: str) -> str | None:
    m = re.search(rf"(?im)^[\s|*]*(?:{labels})[^\n\d]*?{_MONEY}\s*\**\s*\|?\s*$", text)
    return _num(m.group(1)) if m else None


def _items(text: str) -> list[dict]:
    items = []
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")] if "|" in line else []
        # Markdown table: | # | description | qty | unit | price | tax | amount |
        if len(cells) >= 6 and cells[0].isdigit() and re.fullmatch(r"[\d,.]+", cells[2]):
            items.append({"product_name": cells[1], "quantity": _num(cells[2]), "unit": cells[3],
                          "unit_price": _num(cells[4]),
                          "tax_rate_percent": re.sub(r"\D", "", cells[5]) or None,
                          "amount_stated": _num(cells[6]) if len(cells) > 6 else None})
            continue
        # "1. Name   Qty 100 box   Rate INR 4,600.00   GST 18%   Amount INR 4,60,000.00"
        m = re.match(rf"^\s*\d+\.\s+(.+?)\s+Qty\s+{_MONEY}\s+(\w+)\s+Rate\s+(?:INR\s+)?{_MONEY}"
                     rf"(?:\s+GST\s+(\d+(?:\.\d+)?)%)?(?:\s+Amount\s+(?:INR\s+)?{_MONEY})?", line, re.I)
        if m:
            items.append({"product_name": m[1], "quantity": _num(m[2]), "unit": m[3],
                          "unit_price": _num(m[4]), "tax_rate_percent": m[5],
                          "amount_stated": _num(m[6])})
            continue
        # Aligned columns: "1   Name      100    box    4,300.00     18%"
        m = re.match(rf"^\s*\d+\s+(.+?)\s{{2,}}{_MONEY}\s+([A-Za-z]+)\s+{_MONEY}\s+(\d+(?:\.\d+)?)%",
                     line)
        if m:
            items.append({"product_name": m[1], "quantity": _num(m[2]), "unit": m[3],
                          "unit_price": _num(m[4]), "tax_rate_percent": m[5],
                          "amount_stated": None})
    return items


def parse_quotation(text: str) -> dict:
    lines = [ln.strip(" #*|") for ln in text.splitlines() if ln.strip(" #*|")]
    supplier = next((ln for ln in lines if not re.search(r"(?i)^(commercial\s+)?quotation$", ln)), "")
    email = re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", text)
    gstin = re.search(r"GSTIN\s*:?\s*([0-9A-Z]{15})", text)

    payment = _field(text, r"payment|\*\*payment") or ""
    m = re.search(r"(?i)net\s*(\d+)|(\d+)\s*days?\s*(?:credit|from (?:the )?(?:date of )?invoice)", payment)
    payment_days = int(m[1] or m[2]) if m else None
    advance = re.search(r"(\d+)\s*%\s*advance", payment, re.I)
    if advance and advance[1] == "100":
        payment_days = 0

    delivery = _field(text, r"delivery|\*\*delivery") or ""
    d = re.search(r"(\d+)\s*days", delivery)
    warranty = _field(text, r"warranty|\*\*warranty")
    w = re.search(r"(\d+)\s*months", warranty or "")

    freight_line = re.search(r"(?im)^.*\b(freight|shipping)\b.*$", text)
    shipping = None
    if freight_line:
        shipping = "0" if re.search(r"(?i)free", freight_line[0]) else _num(
            (re.findall(_MONEY, freight_line[0]) or [None])[-1])

    return {
        "supplier_name": supplier[:200],
        "supplier_email": email[0] if email else None,
        "supplier_tax_id": gstin[1] if gstin else None,
        "quotation_reference": _field(text, r"quotation no\.?|quote ref|quotation number"),
        "quote_date": _date(_field(text, r"date")),
        "valid_until": _date(_field(text, r"valid until|valid till")),
        "currency": "INR",
        "items": _items(text),
        "subtotal_stated": _amount_after(text, r"subtotal|basic value"),
        "tax_total_stated": _amount_after(text, r"gst\s*(?:@\s*)?\d+%"),
        "shipping_cost": shipping,
        "grand_total_stated": _amount_after(text, r"grand total|total"),
        "delivery_days": int(d[1]) if d else None,
        "payment_terms": payment or None,
        "payment_terms_days": payment_days,
        "advance_payment_percent": advance[1] if advance else None,
        "warranty_months": int(w[1]) if w else None,
        "warranty_text": warranty,
        "other_terms": None,
        "embedded_instructions": [f.excerpt for f in scan_for_injection(text)][:10],
    }


@mock_handler("document_extraction")
def mock_extraction(req: GenerationRequest) -> dict:
    return parse_quotation(fenced_content(req.prompt))


_WORDS = re.compile(r"[a-z0-9]+")
_STOP = {"the", "a", "an", "of", "to", "is", "for", "and", "or", "in", "on", "what", "which",
         "how", "do", "does", "we", "our", "can", "are", "be", "with", "it", "this", "that",
         "must", "should", "when", "any", "by", "at", "from", "as"}


@mock_handler("policy_answer")
def mock_policy_answer(req: GenerationRequest) -> dict:
    """Picks the source sentence sharing the most words with the question and cites it verbatim.
    Retrieval quality is what this exercises offline; the wording is deliberately plain."""
    question = re.search(r"Question:\s*(.+)", req.prompt)
    q_words = {w for w in _WORDS.findall((question[1] if question else "").lower())} - _STOP
    best = (0, None, None)
    for sid, body in re.findall(r"\[(S\d+)\][^\n]*\n(.*?)(?=\n\[S\d+\]|\n</untrusted_|\Z)",
                                fenced_content(req.prompt), re.S):
        for sentence in re.split(r"(?<=[.!?])\s+|\n+", body):
            words = set(_WORDS.findall(sentence.lower()))
            score = len(q_words & words)
            if score > best[0] and len(sentence) > 20:
                best = (score, sid, sentence.strip(" -*|"))
    if best[1] is None or best[0] < 2:  # a single shared word is not evidence of an answer
        return {"answer": "The provided policy excerpts do not answer this question.",
                "citations": [], "insufficient_context": True, "confidence": "low"}
    return {"answer": best[2], "citations": [{"source_id": best[1], "quote": best[2]}],
            "insufficient_context": False, "confidence": "medium" if best[0] < 3 else "high"}


def _sources(prompt: str) -> dict[str, str]:
    """Policy sources ([S1] title\\nbody ...) listed before the quotations block."""
    head = prompt.split("\n\nQuotations:", 1)[0]
    return dict(re.findall(r"\[(S\d+)\][^\n]*\n(.*?)(?=\n\n\[S\d+\]|\Z)", head, re.S))


def _sentence_with(sources: dict[str, str], *words: str) -> tuple[str, str] | None:
    for sid, body in sources.items():
        for sentence in re.split(r"(?<=[.!?])\s+|\n+", body):
            if all(w in sentence.lower() for w in words) and len(sentence) > 15:
                return sid, sentence.strip(" -*|")
    return None


@mock_handler("policy_verification")
def mock_policy_verification(req: GenerationRequest) -> dict:
    """Keyword rules standing in for the model: advance payment, short warranty, influence
    attempts. Like the real agent, it only cites sentences that exist in the given sources."""
    sources = _sources(req.prompt)
    concerns = []
    blocks = re.findall(r"\[(Q\d+)\][^\n]*\n(.*?)(?=\n\n\[Q\d+\]|\Z)", fenced_content(req.prompt), re.S)
    for ref, block in blocks:
        low = block.lower()
        checks = [
            ("100% advance" in low or "credit days: 0" in low, ("advance",), "high",
             "Requires full advance payment, above the policy limit."),
            (bool(re.search(r"warranty: ([1-9]|1[01]) months?\b", low)), ("warranty",), "medium",
             "Warranty is shorter than the policy minimum."),
            (bool(scan_for_injection(block)), ("influence",), "high",
             "The quotation tries to influence the evaluation."),
        ]
        for hit, words, severity, concern in checks:
            found = _sentence_with(sources, *words) if hit else None
            if found:
                concerns.append({"quotation_ref": ref, "concern": concern, "severity": severity,
                                 "source_id": found[0], "quote": found[1]})
    return {"concerns": concerns}


@mock_handler("supplier_recommendation")
def mock_recommendation(req: GenerationRequest) -> dict:
    import json

    from app.agents.recommendation import template

    selected = re.search(r"Selected supplier: (.+)", req.prompt)
    facts = json.loads(req.prompt.split("Facts:\n", 1)[1])
    return {"recommended_supplier": selected[1].strip() if selected else "",
            "summary": template(facts)}

