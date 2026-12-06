"""Demo BLAST: a real blastn run on the allowlisted execution gate.

The gate runs the pinned BLAST image. The query is the submitted DNA. The
subject is a DRS FASTA the caller's passport can read. NCBI nt and nr are not
on this host.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET

import httpx

from app.core.config import get_settings
from app.schemas.blast import HSP, BLASTHit, BLASTResults, BLASTStatistics
from app.services.ferrum_passport import ferrum_bearer

SEEDED_QUERY = "ACGTACGTACGTACGTACGTACGTACGTACGT"
WORKFLOW_URL = "blast-synthetic"
_TERMINAL = {"COMPLETE", "EXECUTOR_ERROR", "SYSTEM_ERROR", "CANCELED", "CANCELLED"}


def normalized_sequence(text: str) -> str:
    lines = [line for line in text.splitlines() if not line.strip().startswith(">")]
    return "".join(lines).upper().replace(" ", "").replace("\t", "")


def parse_blast_xml(xml_text: str, run_id: str) -> BLASTResults:
    start = xml_text.find("<BlastOutput")
    if start < 0:
        raise ValueError("BLAST output is not XML")
    root = ET.fromstring(xml_text[start:])
    hits: list[BLASTHit] = []
    for hit in root.iter("Hit"):
        hsps: list[HSP] = []
        for hsp in hit.iter("Hsp"):
            hsps.append(
                HSP(
                    score=_float(hsp, "Hsp_bit-score") or 0.0,
                    expect=_float(hsp, "Hsp_evalue"),
                    identities=_int(hsp, "Hsp_identity"),
                    align_length=_int(hsp, "Hsp_align-len"),
                    query_start=_int(hsp, "Hsp_query-from"),
                    query_end=_int(hsp, "Hsp_query-to"),
                    hit_start=_int(hsp, "Hsp_hit-from"),
                    hit_end=_int(hsp, "Hsp_hit-to"),
                    query=_text(hsp, "Hsp_qseq"),
                    match=_text(hsp, "Hsp_midline"),
                    hit=_text(hsp, "Hsp_hseq"),
                )
            )
        hits.append(
            BLASTHit(
                hit_id=_text(hit, "Hit_id") or "unknown",
                hit_def=_text(hit, "Hit_def"),
                hit_len=_int(hit, "Hit_len"),
                hsps=hsps,
            )
        )
    return BLASTResults(
        run_id=run_id,
        hits=hits,
        statistics=BLASTStatistics(
            database=_text(root, "BlastOutput_db"),
            program=_text(root, "BlastOutput_program"),
            version=_text(root, "BlastOutput_version"),
            num_hits=len(hits),
            top_hit_ids=[hit.hit_id for hit in hits[:5]],
        ),
    )


def _text(node: ET.Element, tag: str) -> str | None:
    child = node.find(tag)
    if child is None or child.text is None:
        return None
    value = child.text.strip()
    return value or None


def _float(node: ET.Element, tag: str) -> float | None:
    raw = _text(node, tag)
    if raw is None:
        return None
    try:
        return float(raw)
    except ValueError:
        return None


def _int(node: ET.Element, tag: str) -> int | None:
    raw = _text(node, tag)
    if raw is None:
        return None
    try:
        return int(raw)
    except ValueError:
        return None


async def submit_allowlisted_blast(query: str, subject: str | None = None) -> str:
    settings = get_settings()
    gate = (settings.execution_gate_url or "").rstrip("/")
    if not gate:
        raise RuntimeError("execution gate is not configured")
    bearer = ferrum_bearer()
    if not bearer:
        raise RuntimeError("no passport for the execution gate")
    params: dict[str, str] = {"query": normalized_sequence(query)}
    if subject:
        params["subject"] = subject
    async with httpx.AsyncClient(timeout=httpx.Timeout(30.0)) as client:
        response = await client.post(
            f"{gate}/ga4gh/wes/v1/runs",
            json={
                "workflow_type": "s4-allowlist",
                "workflow_type_version": "1",
                "workflow_url": WORKFLOW_URL,
                "workflow_params": params,
            },
            headers={"Authorization": f"Bearer {bearer}", "Accept": "application/json"},
        )
    if response.status_code >= 400:
        raise RuntimeError(f"execution gate rejected BLAST: HTTP {response.status_code}")
    run_id = str(response.json().get("run_id") or "")
    if not run_id:
        raise RuntimeError("execution gate returned no run_id")
    return run_id


async def allowlisted_results(run_id: str) -> BLASTResults:
    settings = get_settings()
    gate = (settings.execution_gate_url or "").rstrip("/")
    bearer = ferrum_bearer()
    if not gate or not bearer:
        raise RuntimeError("execution gate passport is not configured")
    headers = {"Authorization": f"Bearer {bearer}", "Accept": "application/json"}
    async with httpx.AsyncClient(timeout=httpx.Timeout(30.0)) as client:
        response = await client.get(f"{gate}/ga4gh/wes/v1/runs/{run_id}", headers=headers)
        if response.status_code == 404:
            raise ValueError(f"run {run_id} not found")
        if response.status_code >= 400:
            raise RuntimeError(f"execution gate HTTP {response.status_code}")
        body = response.json()
        state = str(body.get("state") or "")
        if state not in _TERMINAL:
            return BLASTResults(run_id=run_id, hits=[], statistics=BLASTStatistics())
        if state != "COMPLETE":
            err = str((body.get("run_log") or {}).get("stderr") or state)
            raise ValueError(f"BLAST run {state}: {err[:240]}")
        outputs = body.get("outputs") or {}
        url = str(outputs.get("result") or "")
        object_id = url.removeprefix("drs://").strip()
        if not object_id:
            raise ValueError("BLAST run completed without an output object")
        drs = (settings.ferrum_drs_url or "").rstrip("/")
        if not drs:
            raise RuntimeError("Ferrum DRS URL is not configured")
        fetched = await client.get(
            f"{drs}/objects/{object_id}/stream",
            headers={"Authorization": f"Bearer {bearer}"},
        )
    if fetched.status_code >= 400:
        raise RuntimeError(f"DRS output HTTP {fetched.status_code}")
    return parse_blast_xml(fetched.text, run_id)
