"""Tests for BLAST service (run_blast_search, get_blast_results, parsing)."""

from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from app.schemas.blast import (
    HSP,
    BLASTHit,
    BLASTParams,
    BLASTResults,
    BLASTStatistics,
)
from app.services import blast_service

OWNER = {"sub": "dev-user", "email": "t@test.de", "roles": ["admin"]}


def test_query_to_fasta_plain_sequence() -> None:
    """_query_to_fasta turns plain sequence into FASTA bytes."""
    result = blast_service._query_to_fasta("ATCGATCG")
    assert result.startswith(b">query")
    assert b"ATCGATCG" in result


def test_query_to_fasta_already_fasta() -> None:
    """_query_to_fasta keeps FASTA-like input as-is."""
    raw = ">seq1\nATCG\n"
    result = blast_service._query_to_fasta(raw)
    # Implementation may normalize; ensure header and sequence present
    assert result.startswith(b">seq1")
    assert b"ATCG" in result


def test_query_to_fasta_empty_returns_query_header() -> None:
    """_query_to_fasta empty string returns minimal FASTA."""
    result = blast_service._query_to_fasta("")
    assert result == b">query\n"


def test_query_to_fasta_multiline() -> None:
    """_query_to_fasta multiline sequence."""
    result = blast_service._query_to_fasta("ATCG\nGCTA")
    assert result.startswith(b">query")
    assert b"ATCG" in result and b"GCTA" in result


BLAST_XML = b"""<?xml version="1.0"?>
<BlastOutput>
  <BlastOutput_program>blastn</BlastOutput_program>
  <BlastOutput_db>nt</BlastOutput_db>
  <BlastOutput_iterations>
    <Iteration>
      <Iteration_query-ID>query</Iteration_query-ID>
      <Iteration_hits>
        <Hit>
          <Hit_id>NP_123</Hit_id>
          <Hit_num>1</Hit_num>
          <Hit_hsps>
            <Hsp>
              <Hsp_num>1</Hsp_num>
              <Hsp_score>100</Hsp_score>
              <Hsp_evalue>1e-20</Hsp_evalue>
              <Hsp_query-from>1</Hsp_query-from>
              <Hsp_query-to>50</Hsp_query-to>
              <Hsp_hit-from>1</Hsp_hit-from>
              <Hsp_hit-to>50</Hsp_hit-to>
            </Hsp>
          </Hit_hsps>
        </Hit>
      </Iteration_hits>
    </Iteration>
  </BlastOutput_iterations>
</BlastOutput>
"""


class FakeFerrum:
    """Ferrum's WES as an httpx MockTransport: records requests, answers per run state."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.runs: dict[str, dict] = {}

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path
        if request.method == "POST" and path == "/ga4gh/wes/v1/runs":
            return httpx.Response(200, json={"run_id": "01FERRUMRUN"})
        if path.startswith("/ga4gh/wes/v1/runs/"):
            run_id = path.rsplit("/", 1)[-1]
            run = self.runs.get(run_id)
            if run is None:
                return httpx.Response(404, json={"msg": "run not found"})
            return httpx.Response(200, json=run)
        if path.startswith("/api/v1/wes/runs/") and "/outputs/files/" in path:
            return httpx.Response(200, content=BLAST_XML)
        return httpx.Response(404, json={"msg": "no such route"})


@pytest.fixture
def ferrum(monkeypatch):
    from app.core.config import get_settings
    from app.services import ferrum_backend

    fake = FakeFerrum()
    monkeypatch.setattr(get_settings(), "ferrum_wes_url", "http://ferrum:8080/ga4gh/wes/v1")
    monkeypatch.setattr(get_settings(), "service_registry_url", None)
    monkeypatch.setattr(ferrum_backend, "_transport", httpx.MockTransport(fake.handler))
    return fake


def _form(request: httpx.Request) -> bytes:
    return request.read()


@pytest.mark.asyncio
async def test_blast_search_submits_to_ferrum_wes(db_session, ferrum) -> None:
    """run_blast_search posts blast.nf to Ferrum's WES with the query as attachment."""
    run_id = await blast_service.run_blast_search(
        db_session,
        "ATCGATCG",
        "nt",
        BLASTParams(evalue=0.001, max_hits=10),
        current_user=OWNER,
        bearer="tok-a",
    )
    assert run_id == "01FERRUMRUN"
    req = ferrum.requests[0]
    assert req.url == "http://ferrum:8080/ga4gh/wes/v1/runs"
    assert req.headers["authorization"] == "Bearer tok-a"
    body = _form(req)
    assert b"file:///opt/bra/workflows/blast.nf" in body
    assert b'name="workflow_attachment"; filename="query.fasta"' in body
    assert b">query" in body and b"ATCGATCG" in body
    assert b'"program": "blastn"' in body and b'"database": "nt"' in body


@pytest.mark.asyncio
async def test_blast_search_protein_uses_blastp(db_session, ferrum) -> None:
    await blast_service.run_blast_search(
        db_session,
        ">p\nMKTAYIAKQRQISFVKSHFSRQ",
        "swissprot",
        BLASTParams(evalue=0.001, max_hits=5),
        current_user=OWNER,
        bearer=None,
    )
    body = _form(ferrum.requests[0])
    assert b'"program": "blastp"' in body
    assert "authorization" not in ferrum.requests[0].headers


@pytest.mark.asyncio
async def test_blast_search_refuses_database_path(db_session, ferrum) -> None:
    with pytest.raises(ValueError, match="allowlisted"):
        await blast_service.run_blast_search(
            db_session,
            "ACGT",
            "nt; rm -rf /",
            BLASTParams(),
            current_user=OWNER,
            bearer=None,
        )
    assert ferrum.requests == []


@pytest.mark.asyncio
async def test_blast_search_without_ferrum_wes(db_session, monkeypatch) -> None:
    from app.core.config import get_settings
    from app.services.ferrum_wes import FerrumWesError

    monkeypatch.setattr(get_settings(), "ferrum_wes_url", None)
    monkeypatch.setattr(get_settings(), "service_registry_url", None)
    with pytest.raises(FerrumWesError) as exc:
        await blast_service.run_blast_search(
            db_session, "ACGT", "nt", BLASTParams(), current_user=OWNER, bearer=None
        )
    assert exc.value.status_code == 503


@pytest.mark.asyncio
async def test_get_blast_results_not_found(db_session, ferrum) -> None:
    """A run Ferrum does not show this caller (other owner) is 'not found'."""
    with pytest.raises(ValueError, match="Run not found"):
        await blast_service.get_blast_results(
            db_session, "someone-elses", current_user=OWNER, bearer="tok-b"
        )


@pytest.mark.asyncio
async def test_get_blast_results_not_complete(db_session, ferrum) -> None:
    ferrum.runs["run-1"] = {"run_id": "run-1", "state": "RUNNING", "outputs": {}}
    with pytest.raises(ValueError, match="not complete"):
        await blast_service.get_blast_results(db_session, "run-1", current_user=OWNER, bearer="t")


@pytest.mark.asyncio
async def test_get_blast_results_xml_missing(db_session, ferrum) -> None:
    ferrum.runs["run-1"] = {"run_id": "run-1", "state": "COMPLETE", "outputs": {"output_files": []}}
    with pytest.raises(FileNotFoundError, match="BLAST results not found"):
        await blast_service.get_blast_results(db_session, "run-1", current_user=OWNER, bearer="t")


@pytest.mark.asyncio
async def test_get_blast_results_success(db_session, ferrum) -> None:
    """results.xml is downloaded from Ferrum's outputs endpoint and parsed."""
    ferrum.runs["run-1"] = {
        "run_id": "run-1",
        "state": "COMPLETE",
        "outputs": {
            "output_files": [
                {"name": "query.fasta", "file_id": "query.fasta"},
                {"name": "results.xml", "file_id": "results.xml"},
            ]
        },
    }
    result = await blast_service.get_blast_results(
        db_session, "run-1", current_user=OWNER, bearer="tok-a"
    )
    assert isinstance(result, BLASTResults)
    assert result.run_id == "run-1"
    assert result.hits[0].hit_id == "NP_123"
    download = ferrum.requests[-1]
    assert download.url.path == "/api/v1/wes/runs/run-1/outputs/files/results.xml"
    assert download.headers["authorization"] == "Bearer tok-a"


@pytest.mark.asyncio
async def test_find_papers_for_hits_empty(db_session) -> None:
    """find_papers_for_hits returns empty when no hits."""
    results = BLASTResults(run_id="r1", hits=[], statistics=BLASTStatistics())
    with patch("app.services.pubmed_service.PubMedService") as MockPubmed:
        inner = MagicMock(search_pubmed=AsyncMock(return_value=[]))
        MockPubmed.return_value.__aenter__ = AsyncMock(return_value=inner)
        MockPubmed.return_value.__aexit__ = AsyncMock(return_value=None)
        out = await blast_service.find_papers_for_hits(
            db_session, results, max_papers_per_hit=5, current_user=OWNER
        )
    assert out == []


@pytest.mark.asyncio
async def test_find_papers_for_hits_calls_pubmed(db_session) -> None:
    """find_papers_for_hits calls PubMed for each hit term."""
    hit = BLASTHit(
        hit_id="NP_123",
        hit_def="some protein",
        hit_len=100,
        hsps=[
            HSP(
                score=100.0,
                expect=1e-10,
                identities=None,
                align_length=None,
                query_start=1,
                query_end=50,
                hit_start=1,
                hit_end=50,
                query=None,
                match=None,
                hit=None,
            )
        ],
    )
    results = BLASTResults(run_id="r1", hits=[hit], statistics=BLASTStatistics())
    mock_article = MagicMock(pmid="11111")
    mock_pubmed_instance = MagicMock()
    mock_pubmed_instance.search_pubmed = AsyncMock(return_value=[mock_article])
    mock_result = MagicMock()
    mock_result.scalars.return_value.unique.return_value.all.return_value = []

    with patch("app.services.pubmed_service.PubMedService") as MockPubmed:
        MockPubmed.return_value.__aenter__ = AsyncMock(return_value=mock_pubmed_instance)
        MockPubmed.return_value.__aexit__ = AsyncMock(return_value=None)
        with patch.object(
            db_session,
            "execute",
            new_callable=AsyncMock,
            return_value=mock_result,
        ):
            await blast_service.find_papers_for_hits(
                db_session, results, max_papers_per_hit=2, current_user=OWNER
            )
    mock_pubmed_instance.search_pubmed.assert_called()


FIXTURE_XML = Path(__file__).parent / "fixtures" / "blast" / "blastn_tinydb.xml"


@pytest.mark.parametrize("use_biopython", [False, True])
def test_parse_real_blastn_xml(monkeypatch, use_biopython: bool) -> None:
    """Both parsers read real blastn -outfmt 5 output (as Ferrum's run publishes it)."""
    if use_biopython:
        ncbixml = pytest.importorskip("Bio.Blast.NCBIXML")
        monkeypatch.setattr(blast_service, "TESTING_MODE", False)
        monkeypatch.setitem(blast_service.__dict__, "NCBIXML", ncbixml)
    results = blast_service._parse_blast_xml(FIXTURE_XML)
    assert results.statistics.num_hits == 1
    hit = results.hits[0]
    assert "seq1" in f"{hit.hit_id} {hit.hit_def}"
    hsp = hit.hsps[0]
    assert hsp.hit_start is not None and hsp.hit_end is not None
    assert hsp.query_start == 1
