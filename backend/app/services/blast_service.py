"""BLAST search as a run on Ferrum's WES (Ferrum ADR-043 profile ``compute``).

BRA submits ``pipelines/blast/blast.nf`` (in the compute image at
``/opt/bra/workflows/blast.nf``) with the query as a ``workflow_attachment`` and reads
``results.xml`` back through Ferrum's WES API. BRA runs no BLAST binary itself.
"""

import logging
import os
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.isolation import apply_scope, get_scope_filter
from app.core.profile import is_demo_profile
from app.models.paper import Paper
from app.schemas.blast import HSP, BLASTHit, BLASTParams, BLASTResults, BLASTStatistics
from app.services import ferrum_wes

logger = logging.getLogger(__name__)

TESTING_MODE = os.environ.get("TESTING") == "1"

if not TESTING_MODE and not is_demo_profile():
    # Biopython is the local-install parser. The demo image does not ship it.
    from Bio.Blast import NCBIXML

ALLOWED_BLAST_PROGRAMS = frozenset({"blastn", "blastp", "blastx", "tblastn", "tblastx"})
ALLOWED_BLAST_DATABASES = frozenset(
    {
        "nt",
        "nr",
        "swissprot",
        "pdbaa",
        "pdbnt",
        "refseq_rna",
        "refseq_protein",
        "env_nt",
        "env_nr",
        "tsa_nt",
        "16S_ribosomal_RNA",  # offered by setup-blast-db.sh
    }
)


def allowed_blast_databases() -> frozenset[str]:
    """Built-in names plus BLAST_EXTRA_DATABASES (comma-separated, e.g. a local custom DB)."""
    extra = {
        name.strip()
        for name in (get_settings().blast_extra_databases or "").split(",")
        if name.strip()
    }
    return ALLOWED_BLAST_DATABASES | frozenset(extra)


def resolve_blast_database(name_or_path: str) -> str:
    """Return an allowlisted BLAST database name (never a user-controlled path)."""
    raw = (name_or_path or "nt").strip()
    base = Path(raw).name
    allowed = allowed_blast_databases()
    if not base or base not in allowed:
        raise ValueError(f"BLAST database {base!r} is not allowlisted. Allowed: {sorted(allowed)}")
    return base


def _query_to_fasta(query: str) -> bytes:
    """Turn query string into FASTA bytes (single sequence). If already FASTA-like, use as-is."""
    raw = query.strip()
    if raw.startswith(">"):
        return raw.encode("utf-8")
    # Single line or multi-line sequence
    lines = raw.splitlines()
    if not lines:
        return b">query\n"
    header = ">query"
    if len(lines) == 1 and len(lines[0]) < 80:
        return f"{header}\n{lines[0]}\n".encode()
    return (header + "\n" + "\n".join(lines) + "\n").encode("utf-8")


def _program_for(params: BLASTParams, fasta: bytes) -> str:
    """blastn for nucleotides, blastp for proteins (sequence_type, or auto from the letters)."""
    kind = (params.sequence_type or "auto").lower()
    if kind == "protein":
        return "blastp"
    if kind == "nucleotide":
        return "blastn"
    seq = "".join(
        line.strip()
        for line in fasta.decode("utf-8", "replace").splitlines()
        if not line.startswith(">")
    )[:5000]
    return "blastp" if any(c not in "ACGTUNacgtun-" for c in seq) else "blastn"


async def run_blast_search(
    db: AsyncSession,
    query: str,
    database: str,
    params: BLASTParams,
    *,
    current_user: dict[str, Any],
    bearer: str | None,
) -> str:
    """Submit BLAST to Ferrum's WES as the caller. Returns Ferrum's run id.

    Poll GET /api/v1/blast/results/{run_id}; results load once the run is COMPLETE.
    The BLAST database must be on the BLAST volume Ferrum mounts (docs/TOOLS-SETUP.md).
    """
    del db, current_user  # the run belongs to the caller on Ferrum (token forwarded)
    fasta_bytes = _query_to_fasta(query)
    db_name = resolve_blast_database(database)
    program = _program_for(params, fasta_bytes)
    if program not in ALLOWED_BLAST_PROGRAMS:
        raise ValueError(f"Unsupported BLAST program: {program!r}")
    return await ferrum_wes.submit_run(
        bearer=bearer,
        workflow_url=get_settings().blast_workflow_url,
        workflow_type="NFL",
        workflow_type_version="24.10",
        workflow_params={
            "query": "query.fasta",
            "database": db_name,
            "program": program,
            "evalue": params.evalue,
            "max_hits": params.max_hits,
        },
        tags={"bra_feature": "blast"},
        attachments=[("query.fasta", fasta_bytes)],
    )


def _parse_blast_xml(xml_path: Path) -> BLASTResults:
    """Parse BLAST results.xml into BLASTResults (run_id set by caller).

    In sandboxed TESTING mode we avoid Biopython's BLAST parser (it imports native
    extensions that segfault in this environment) and use a tiny ElementTree
    parser that covers the subset of XML used in unit tests.
    """
    if TESTING_MODE:
        hits: list[BLASTHit] = []
        statistics = BLASTStatistics(num_hits=0, top_hit_ids=[])

        tree = ET.parse(xml_path)
        root = tree.getroot()

        program = root.findtext(".//BlastOutput_program") or ""
        db = root.findtext(".//BlastOutput_db") or ""
        if program:
            statistics.program = program.strip()
        if db:
            statistics.database = db.strip()

        # Iterate over <Hit> elements.
        for hit_el in root.findall(".//Hit"):
            hit_id = hit_el.findtext("Hit_id") or ""
            hit_def = hit_el.findtext("Hit_def") or None
            hit_len_text = hit_el.findtext("Hit_len")
            hit_len = int(hit_len_text) if hit_len_text and hit_len_text.isdigit() else None

            hsps_list: list[HSP] = []
            for hsp_el in hit_el.findall(".//Hsp"):
                score_text = hsp_el.findtext("Hsp_score")
                evalue_text = hsp_el.findtext("Hsp_evalue")
                q_from = hsp_el.findtext("Hsp_query-from")
                q_to = hsp_el.findtext("Hsp_query-to")
                h_from = hsp_el.findtext("Hsp_hit-from")
                h_to = hsp_el.findtext("Hsp_hit-to")

                score = float(score_text) if score_text else 0.0
                expect = float(evalue_text) if evalue_text else None

                hsps_list.append(
                    HSP(
                        score=score,
                        expect=expect,
                        identities=None,
                        align_length=None,
                        query_start=int(q_from) if q_from and q_from.isdigit() else None,
                        query_end=int(q_to) if q_to and q_to.isdigit() else None,
                        hit_start=int(h_from) if h_from and h_from.isdigit() else None,
                        hit_end=int(h_to) if h_to and h_to.isdigit() else None,
                        query=None,
                        match=None,
                        hit=None,
                    )
                )

            hits.append(
                BLASTHit(
                    hit_id=hit_id,
                    hit_def=hit_def,
                    hit_len=hit_len,
                    hsps=hsps_list,
                )
            )

        statistics.num_hits = len(hits)
        statistics.top_hit_ids = [h.hit_id for h in hits[:20]]
        return BLASTResults(run_id="", hits=hits, statistics=statistics)

    # Local install path: Biopython NCBIXML. The demo image has no Biopython.
    if "NCBIXML" not in globals():
        raise RuntimeError(
            "BLAST XML parsing needs Biopython. "
            "That package is in the local install, not this demo image."
        )
    hits: list[BLASTHit] = []
    statistics = BLASTStatistics(num_hits=0, top_hit_ids=[])

    with xml_path.open("rb") as f:
        for record in NCBIXML.parse(f):
            if record.application and record.application.strip():
                statistics.program = record.application.strip()
            if record.database and record.database.strip():
                statistics.database = record.database.strip()
            if record.num_sequences is not None:
                statistics.num_sequences = record.num_sequences

            for alignment in record.alignments:
                hsps_list: list[HSP] = []
                for hsp in alignment.hsps:
                    hsps_list.append(
                        HSP(
                            score=float(hsp.score),
                            expect=float(hsp.expect) if hsp.expect is not None else None,
                            identities=getattr(hsp, "identities", None),
                            align_length=getattr(hsp, "align_length", None),
                            query_start=hsp.query_start,
                            query_end=hsp.query_end,
                            hit_start=getattr(hsp, "sbjct_start", None),
                            hit_end=getattr(hsp, "sbjct_end", None),
                            query=getattr(hsp, "query", None),
                            match=getattr(hsp, "match", None),
                            hit=getattr(hsp, "sbjct", None),
                        )
                    )
                hit_id = getattr(alignment, "hit_id", alignment.accession) or alignment.accession
                hit_def = getattr(alignment, "hit_def", None) or getattr(alignment, "title", None)
                hit_len = getattr(alignment, "length", None)
                hits.append(
                    BLASTHit(
                        hit_id=hit_id,
                        hit_def=hit_def,
                        hit_len=hit_len,
                        hsps=hsps_list,
                    )
                )

    statistics.num_hits = len(hits)
    statistics.top_hit_ids = [h.hit_id for h in hits[:20]]
    return BLASTResults(run_id="", hits=hits, statistics=statistics)


async def get_blast_results(
    db: AsyncSession, run_id: str, *, current_user: dict[str, Any], bearer: str | None
) -> BLASTResults:
    """Load BLAST results of a Ferrum WES run: results.xml from the run's outputs.

    Raises:
        ValueError: If the run is not found or not COMPLETE.
        FileNotFoundError: If the run has no results.xml.
    """
    del db, current_user
    try:
        run = await ferrum_wes.get_run(bearer=bearer, run_id=run_id)
    except ferrum_wes.FerrumWesError as exc:
        if exc.status_code in (403, 404):
            raise ValueError(f"Run not found: {run_id}") from exc
        raise
    state = run.get("state")
    if state != "COMPLETE":
        raise ValueError(f"Run not complete (state={state}); poll status first.")
    entry = ferrum_wes.find_output(run, "results.xml")
    if not entry or not entry.get("file_id"):
        raise FileNotFoundError(f"BLAST results not found in run {run_id}")
    xml = await ferrum_wes.download_output(
        bearer=bearer, run_id=run_id, file_id=str(entry["file_id"])
    )
    with tempfile.TemporaryDirectory(prefix="bra-blast-") as tmp:
        xml_path = Path(tmp) / "results.xml"
        xml_path.write_bytes(xml)
        results = _parse_blast_xml(xml_path)
    results.run_id = run_id
    if run.get("outputs"):
        results.raw_outputs = run["outputs"]
    return results


async def find_papers_for_hits(
    db: AsyncSession,
    blast_results: BLASTResults,
    max_papers_per_hit: int = 5,
    *,
    current_user: dict[str, Any],
) -> list[Paper]:
    """Find PubMed papers relevant to BLAST hits (Literature Mining ↔ BLAST).

    For each hit, searches PubMed with hit_id and (if present) hit_def terms,
    then returns papers from the local DB that match the resulting PMIDs.

    Returns:
        List of Paper (from DB) deduplicated by pmid.
    """
    from app.services.pubmed_service import PubMedService

    pmids: set[str] = set()
    async with PubMedService() as pubmed:
        for hit in blast_results.hits:
            terms = [hit.hit_id]
            if hit.hit_def:
                # Use first part of definition (e.g. gene name) and accession
                terms.append(hit.hit_def.split()[0] if hit.hit_def.split() else hit.hit_id)
            for term in terms[:2]:  # at most 2 queries per hit
                if not term or len(term) < 2:
                    continue
                try:
                    articles = await pubmed.search_pubmed(term, max_results=max_papers_per_hit)
                    for a in articles:
                        pmids.add(a.pmid)
                except Exception as e:  # noqa: BLE001
                    logger.warning("PubMed search failed for term %r: %s", term, e)

    if not pmids:
        return []

    stmt = select(Paper).where(Paper.pmid.in_(pmids))
    stmt = apply_scope(stmt, Paper, get_scope_filter(current_user))
    r = await db.execute(stmt)
    return list(r.scalars().unique().all())
