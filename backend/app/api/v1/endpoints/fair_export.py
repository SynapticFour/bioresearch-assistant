"""FAIR Data Export API endpoints."""

import logging
from io import BytesIO
from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user
from app.core.config import get_settings
from app.core.database import get_db
from app.core.isolation import apply_scope, get_scope_filter
from app.core.limiter import limiter
from app.models.notebook import Notebook
from app.models.paper import Paper
from app.models.patient_record import PatientRecordModel
from app.schemas.fair_export import FAIRComplianceReport, FAIRExportOptions
from app.services.auth_service import extract_roles
from app.services.fair_export_service import FAIRExportService
from app.services.ferrum_drs import FerrumDrsError
from app.services.ferrum_passport import ferrum_bearer

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/fair-export", tags=["fair-export"])

# SSRF protection: only these hosts are used for Zenodo (no user-controlled URLs)
ALLOWED_ZENODO_HOSTS = frozenset({"zenodo.org", "sandbox.zenodo.org"})


class ZenodoUploadRequest(BaseModel):
    """Body for POST /fair-export/zenodo.

    The caller's own Zenodo token goes in the ``X-Zenodo-Token`` header (``zenodo_token``
    in the body is still read). ``ZENODO_TOKEN`` from the environment is the operator's
    account and is used only for admins.
    """

    zenodo_token: str | None = Field(
        default=None, description="Deprecated: send the X-Zenodo-Token header instead"
    )
    options: FAIRExportOptions


def _zenodo_token_for(
    current_user: dict, header_token: str | None, body_token: str | None
) -> str | None:
    """The caller's own token, or the operator token for admins only."""
    own = (header_token or body_token or "").strip()
    if own:
        return own
    if "admin" in extract_roles(current_user):
        return (get_settings().zenodo_token or "").strip() or None
    return None


@router.post("/preview", status_code=status.HTTP_200_OK)
@limiter.limit("30/minute")
async def fair_export_preview(
    request: Request,
    body: FAIRExportOptions,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
) -> dict:
    """Preview what would be included in the export."""
    scope = get_scope_filter(current_user)
    papers_stmt = select(func.count()).select_from(Paper)
    papers_stmt = apply_scope(papers_stmt, Paper, scope)
    papers_count = await db.scalar(papers_stmt) or 0
    pp_stmt = select(func.count()).select_from(PatientRecordModel)
    pp_stmt = apply_scope(pp_stmt, PatientRecordModel, scope)
    pheno_count = await db.scalar(pp_stmt) or 0
    nb_stmt = select(func.count()).select_from(Notebook)
    nb_stmt = apply_scope(nb_stmt, Notebook, scope)
    notebooks_count = await db.scalar(nb_stmt) or 0
    return {
        "papers_count": papers_count,
        "phenopackets_count": pheno_count,
        "notebooks_count": notebooks_count,
        "include_papers": body.include_papers,
        "include_phenopackets": body.include_phenopackets,
        "include_notebooks": body.include_notebooks,
        "include_drs": body.include_drs,
    }


@router.post("/compliance-check", status_code=status.HTTP_200_OK)
@limiter.limit("30/minute")
async def fair_compliance_check(
    request: Request,
    body: FAIRExportOptions,
    current_user: dict = Depends(get_current_user),
) -> FAIRComplianceReport:
    """Compute FAIR compliance score for the given options."""
    service = FAIRExportService()
    package = {
        "title": body.title,
        "license": body.license,
        "funding": body.funding,
    }
    return await service.check_fair_compliance(package)


@router.post("/download", status_code=status.HTTP_200_OK)
@limiter.limit("5/minute")
async def fair_export_download(
    request: Request,
    body: FAIRExportOptions,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
) -> StreamingResponse:
    """Generate and download FAIR export as ZIP."""
    service = FAIRExportService()
    try:
        zip_bytes = await service.create_export_package(
            db, current_user, body, bearer=ferrum_bearer(request)
        )
    except FerrumDrsError as exc:
        # include_drs reads the manifest from Ferrum, BRA's DRS.
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    logger.info(
        "FAIR export download by user=%s title=%s",
        current_user.get("sub", "dev"),
        body.title[:80] if body.title else "",
    )
    filename = "".join(c for c in body.title if c.isalnum() or c in " ._-").strip() or "fair_export"
    filename = f"{filename}.zip"
    return StreamingResponse(
        BytesIO(zip_bytes),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/zenodo", status_code=status.HTTP_200_OK)
@limiter.limit("3/minute")
async def fair_export_zenodo(
    request: Request,
    body: ZenodoUploadRequest,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
    x_zenodo_token: str | None = Header(default=None),
) -> dict:
    """Upload a FAIR package to Zenodo with the caller's own token."""
    token = _zenodo_token_for(current_user, x_zenodo_token, body.zenodo_token)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Zenodo-Token fehlt: eigenen Token im Header X-Zenodo-Token mitsenden.",
        )
    auth = {"Authorization": f"Bearer {token}"}
    logger.info(
        "Zenodo upload started for user=%s",
        current_user.get("sub", "dev"),
    )
    service = FAIRExportService()
    try:
        zip_bytes = await service.create_export_package(
            db, current_user, body.options, bearer=ferrum_bearer(request)
        )
    except FerrumDrsError as exc:
        # include_drs reads the manifest from Ferrum, BRA's DRS.
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    def _zenodo_host_allowed(url: str) -> bool:
        host = (urlparse(url).hostname or "").lower()
        return host in ALLOWED_ZENODO_HOSTS

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            r = await client.post(
                "https://zenodo.org/api/deposit/depositions",
                headers=auth,
                json={},
            )
            r.raise_for_status()
            dep = r.json()
            dep_id = dep.get("id")
            if not dep_id:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Zenodo: no deposition ID",
                )
            upload_url = dep.get("links", {}).get("bucket")
            if not upload_url or not _zenodo_host_allowed(str(upload_url)):
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Zenodo: bucket URL missing or not on an allowlisted host",
                )
            safe_title = (
                "".join(c for c in body.options.title if c.isalnum() or c in " ._-").strip()
                or "fair_export"
            )
            filename = f"{safe_title}.zip"
            up = await client.put(
                f"{upload_url}/{filename}",
                headers=auth,
                content=zip_bytes,
            )
            up.raise_for_status()
            metadata = await service.generate_datacite_metadata(body.options)
            patch = await client.patch(
                f"https://zenodo.org/api/deposit/depositions/{dep_id}",
                headers=auth,
                json={"metadata": metadata},
            )
            patch.raise_for_status()
            return {
                "deposition_id": dep_id,
                "doi": dep.get("doi"),
                "record_url": dep.get("links", {}).get("record"),
                "message": "Upload successful. Publish from Zenodo dashboard to get DOI.",
            }
    except httpx.HTTPStatusError as e:
        code = e.response.status_code
        logger.warning("Zenodo API error: %s %s", code, e.response.text[:500])
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Zenodo API error: HTTP {code}",
        ) from e
    except httpx.RequestError as e:
        logger.warning("Zenodo request failed: %s", type(e).__name__)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Zenodo request failed",
        ) from e
