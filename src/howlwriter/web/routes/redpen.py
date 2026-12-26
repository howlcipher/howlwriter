"""Red Pen rhetorical critique endpoint."""

from __future__ import annotations

from fastapi import APIRouter

from howlwriter.domain.document import Document
from howlwriter.facts.extraction import HeuristicClaimExtractor
from howlwriter.redpen.critic import RedPenEngine
from howlwriter.web.models import RedPenRequest, RedPenResponse

router = APIRouter(prefix="/api/redpen", tags=["redpen"])


@router.post("", response_model=RedPenResponse)
def run_redpen(req: RedPenRequest) -> RedPenResponse:
    document = Document.parse(req.text, title=req.title or "Untitled")
    findings = RedPenEngine().critique(document, claims=HeuristicClaimExtractor().extract(document))
    return RedPenResponse(findings=findings, total_count=len(findings))
