"""Synthetic documents for the demo.

- Policy documents: templates in seed_data/policies, rendered per organization with that org's
  thresholds, so each tenant's knowledge base differs (useful to prove retrieval isolation).
- Quotation documents: seed_data/documents, answering the demo request PR-2026-0007 at Vantora.
  The Zentrix PDF is generated from seed_data/sources and contains a prompt-injection attempt.

    python -m app.seed.documents    # regenerate the PDF
"""
from pathlib import Path

from app.seed.pdf import write_text_pdf

SEED_DATA = Path(__file__).resolve().parents[2] / "seed_data"
POLICY_DIR = SEED_DATA / "policies"
DOCUMENT_DIR = SEED_DATA / "documents"
SOURCE_DIR = SEED_DATA / "sources"


def inr(amount: int) -> str:
    """Indian digit grouping: 500000 -> 'INR 5,00,000'."""
    s = str(int(amount))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        s = ",".join(groups) + "," + tail
    return f"INR {s}"


def policy_values(spec: dict) -> dict[str, str]:
    p = spec["settings"]["policy"]
    w = spec["settings"]["recommendation_weights"]
    first_supplier, cats = spec["suppliers"][0]
    return {
        "org_name": spec["name"],
        "industry": spec["industry"],
        "min_quotes": str(p["min_quotes"]),
        "min_quotes_above_inr": inr(p["min_quotes_above"]),
        "director_approval_above_inr": inr(p["director_approval_above"]),
        "min_payment_days": str(p["min_payment_days"]),
        "max_advance_pct": str(p["max_advance_pct"]),
        "min_warranty_months": str(p["min_warranty_months"]),
        "max_delivery_days_urgent": str(p["max_delivery_days_urgent"]),
        **{f"weight_{k}": f"{round(v * 100)}%" for k, v in w.items()},
        "contract_supplier": first_supplier,
        "contract_categories": ", ".join(cats),
    }


def render_policies(spec: dict) -> list[tuple[str, str, str]]:
    """Returns (filename, title, markdown) for every policy template, filled for this org."""
    values = policy_values(spec)
    docs = []
    for path in sorted(POLICY_DIR.glob("*.md")):
        content = path.read_text(encoding="utf-8").format(**values)
        title = content.splitlines()[0].lstrip("# ").strip()
        docs.append((path.name, title, content))
    return docs


def demo_quotation_files() -> list[Path]:
    return sorted(p for p in DOCUMENT_DIR.iterdir() if p.is_file())


def build_pdfs() -> list[Path]:
    built = []
    for src in sorted(SOURCE_DIR.glob("*.txt")):
        out = DOCUMENT_DIR / f"{src.stem}.pdf"
        write_text_pdf(src.read_text(encoding="utf-8"), out)
        built.append(out)
    return built


if __name__ == "__main__":
    for path in build_pdfs():
        print("wrote", path.relative_to(SEED_DATA.parent))
