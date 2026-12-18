"""Tests for BLAST API endpoints: db-status, search, results."""

from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient

from app.schemas.blast import BLASTResults, BLASTStatistics


@pytest.mark.asyncio
async def test_blast_db_status_without_ferrum_wes(async_client: AsyncClient) -> None:
    """GET /blast/db-status: BLAST runs on Ferrum's WES; without it, not available."""
    with patch("app.api.v1.endpoints.blast.ferrum_wes.ferrum_wes_configured", return_value=False):
        resp = await async_client.get("/api/v1/blast/db-status")
    assert resp.status_code == 200
    data = resp.json()
    assert data["available"] is False
    assert "Ferrum" in data.get("reason", "")


@pytest.mark.asyncio
async def test_blast_db_status_lists_databases_on_the_volume(
    async_client: AsyncClient, tmp_path, monkeypatch
) -> None:
    """GET /blast/db-status lists the databases on the BLAST volume BRA shares with Ferrum."""
    from app.core.config import get_settings

    for name in ("nt.nal", "nt.00.nin", "swissprot.pin", "notes.txt"):
        (tmp_path / name).write_text("x")
    monkeypatch.setattr(get_settings(), "blast_db_dir", str(tmp_path))
    with patch("app.api.v1.endpoints.blast.ferrum_wes.ferrum_wes_configured", return_value=True):
        resp = await async_client.get("/api/v1/blast/db-status")
    data = resp.json()
    assert data["available"] is True
    assert data["databases"] == ["nt", "nt.00", "swissprot"]


@pytest.mark.asyncio
async def test_blast_db_status_empty_volume(
    async_client: AsyncClient, tmp_path, monkeypatch
) -> None:
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "blast_db_dir", str(tmp_path))
    with patch("app.api.v1.endpoints.blast.ferrum_wes.ferrum_wes_configured", return_value=True):
        resp = await async_client.get("/api/v1/blast/db-status")
    assert resp.json()["available"] is False


@pytest.mark.asyncio
async def test_blast_search_success(async_client: AsyncClient) -> None:
    """POST /blast/search returns 202 and run_id."""
    with patch(
        "app.api.v1.endpoints.blast.run_blast_search",
        new_callable=AsyncMock,
        return_value="run-abc-123",
    ):
        resp = await async_client.post(
            "/api/v1/blast/search",
            json={"query": "ATCGATCG", "database": "nt", "max_results": 10},
        )
    assert resp.status_code == 202
    data = resp.json()
    assert data["run_id"] == "run-abc-123"


@pytest.mark.asyncio
async def test_blast_search_ferrum_unavailable_503(async_client: AsyncClient) -> None:
    """POST /blast/search returns Ferrum's status when WES is not configured or refuses."""
    from app.services.ferrum_wes import FerrumWesError

    with patch(
        "app.api.v1.endpoints.blast.run_blast_search",
        new_callable=AsyncMock,
        side_effect=FerrumWesError("Workflows run on Ferrum's WES", status_code=503),
    ):
        resp = await async_client.post(
            "/api/v1/blast/search",
            json={"query": "ATCG", "database": "nt"},
        )
    assert resp.status_code == 503
    assert "Ferrum" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_blast_results_not_found_404(async_client: AsyncClient) -> None:
    """GET /blast/results/{run_id} returns 404 when run not found."""
    with patch(
        "app.api.v1.endpoints.blast.get_blast_results",
        new_callable=AsyncMock,
        side_effect=ValueError("Run not found: xyz"),
    ):
        resp = await async_client.get("/api/v1/blast/results/xyz")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_blast_results_file_not_found_404(async_client: AsyncClient) -> None:
    """GET /blast/results/{run_id} returns 404 when results file missing."""
    with patch(
        "app.api.v1.endpoints.blast.get_blast_results",
        new_callable=AsyncMock,
        side_effect=FileNotFoundError("results.xml not found"),
    ):
        resp = await async_client.get("/api/v1/blast/results/run-1")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_blast_results_success_without_papers(async_client: AsyncClient) -> None:
    """GET /blast/results/{run_id} returns 200 with results, papers null when papers=false."""
    mock_results = BLASTResults(run_id="run-1", hits=[], statistics=BLASTStatistics())
    with patch(
        "app.api.v1.endpoints.blast.get_blast_results",
        new_callable=AsyncMock,
        return_value=mock_results,
    ):
        resp = await async_client.get("/api/v1/blast/results/run-1")
    assert resp.status_code == 200
    data = resp.json()
    assert "results" in data
    assert data["results"]["run_id"] == "run-1"
    assert data.get("papers") is None


@pytest.mark.asyncio
async def test_blast_results_value_error_400(async_client: AsyncClient) -> None:
    """GET /blast/results/{run_id} returns 400 for ValueError without 'not found'."""
    with patch(
        "app.api.v1.endpoints.blast.get_blast_results",
        new_callable=AsyncMock,
        side_effect=ValueError("Run not complete"),
    ):
        resp = await async_client.get("/api/v1/blast/results/run-1")
    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_blast_results_with_papers_true(async_client: AsyncClient) -> None:
    """GET /blast/results/{run_id}?papers=true includes papers from find_papers_for_hits."""
    from app.models.paper import Paper

    mock_results = BLASTResults(run_id="run-1", hits=[], statistics=BLASTStatistics())
    mock_paper = Paper(
        pmid="123",
        title="T",
        abstract="A",
        authors=[],
        year="2024",
        journal="J",
        doi=None,
    )
    with patch(
        "app.api.v1.endpoints.blast.get_blast_results",
        new_callable=AsyncMock,
        return_value=mock_results,
    ):
        with patch(
            "app.api.v1.endpoints.blast.find_papers_for_hits",
            new_callable=AsyncMock,
            return_value=[mock_paper],
        ):
            resp = await async_client.get("/api/v1/blast/results/run-1?papers=true")
    assert resp.status_code == 200
    data = resp.json()
    assert data.get("papers") is not None
    assert len(data["papers"]) == 1
    assert data["papers"][0]["pmid"] == "123"
