"""Creating an extraction for a quotation document. Shared by the "Extract with AI" endpoint and the
workflow's extraction stage, so both behave identically."""
from sqlalchemy.orm import Session

from app.agents.extraction import match_supplier, review_extraction, run_extraction
from app.ai.client import AICallContext
from app.ai.errors import AIError
from app.db.tenant import TenantContext
from app.models.document import Document, Extraction
from app.models.enums import EntityType, ExtractionStatus
from app.services.common import record_event


def extract_document(db: Session, ctx: TenantContext, doc: Document,
                     ai_ctx: AICallContext) -> Extraction:
    """Runs the extraction agent plus deterministic checks and stores the result for human review.
    AI failures are recorded on the extraction (status 'failed') rather than raised."""
    extraction = Extraction(org_id=ctx.org_id, document_id=doc.id,
                            status=ExtractionStatus.NEEDS_REVIEW)
    try:
        outcome = run_extraction(doc.text, ai_ctx)
    except AIError as e:
        extraction.status, extraction.error = ExtractionStatus.FAILED, e.public_message
        db.add(extraction)
        db.commit()
        return extraction
    supplier = match_supplier(db, ctx.org_id, outcome.data)
    computed, issues = review_extraction(outcome.data, supplier, doc.injection_findings)
    data = outcome.data.model_dump()
    extraction.original_data = extraction.data = data
    extraction.computed, extraction.issues = computed, issues
    extraction.supplier_id = supplier.id if supplier else None
    extraction.model = outcome.result.model
    extraction.ai_request_id = outcome.result.request_id
    if supplier and not doc.supplier_id:
        doc.supplier_id = supplier.id
    db.add(extraction)
    db.flush()
    record_event(db, ctx, entity_type=EntityType.EXTRACTION, entity_id=extraction.id,
                 action="extracted", to_status=extraction.status,
                 comment=f"{len(issues)} check(s) raised by validation")
    db.commit()
    return extraction
