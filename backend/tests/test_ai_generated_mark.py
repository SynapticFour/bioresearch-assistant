"""Every API answer with text from a language model says so (AI Act Art. 50)."""

from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.api.v1.endpoints.notebook import _notebook_to_dict
from app.schemas.locus import LocusRAGResponse
from app.schemas.pubmed import PubMedSearchResponse
from app.schemas.rag import RAGResponse


def test_answers_carry_the_mark() -> None:
    rag = RAGResponse(answer="a", question="q", model_used="mistral", context_papers=1)
    locus = LocusRAGResponse(answer="a", question="q", model_used="mistral", context_chunks=1)
    assert rag.model_dump()["ai_generated"] is True
    assert locus.model_dump()["ai_generated"] is True


def test_the_mark_cannot_be_switched_off() -> None:
    with pytest.raises(ValidationError):
        RAGResponse(
            answer="a",
            question="q",
            model_used="mistral",
            context_papers=1,
            ai_generated=False,  # type: ignore[arg-type]
        )


@pytest.mark.parametrize(("summary", "marked"), [("Text", True), (None, False), (" ", False)])
def test_paper_is_marked_only_with_a_summary(summary: str | None, marked: bool) -> None:
    paper = PubMedSearchResponse(pmid="1", abstract="from PubMed", summary=summary)
    assert paper.model_dump()["summary_ai_generated"] is marked


def _notebook(**fields: object) -> SimpleNamespace:
    base: dict[str, object] = dict.fromkeys(
        (
            "title",
            "content",
            "tags",
            "user_id",
            "team_id",
            "linked_pmids",
            "linked_drs_ids",
            "linked_phenopacket_ids",
            "ai_summary",
            "ai_next_steps",
            "content_format",
            "created_at",
            "updated_at",
        )
    )
    return SimpleNamespace(**{**base, "id": "n1", **fields})


def test_notebook_names_the_ai_fields() -> None:
    assert _notebook_to_dict(_notebook())["ai_generated_fields"] == []
    assert _notebook_to_dict(_notebook(ai_summary="s"))["ai_generated_fields"] == ["ai_summary"]
