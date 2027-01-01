"""BRA's own DRS endpoints: the two Ferrum has no equivalent for.

BRA's DRS is Ferrum. Every other ``/ga4gh/drs/v1`` and ``/api/v1/drs`` request is
proxied to it (``app.services.ferrum_backend.maybe_proxy_ferrum``), so clients see
Ferrum's DRS API (ADR-042 layout) through BRA. BRA serves only:

- ``POST /api/v1/drs/objects/extract-metadata``: FASTA/VCF header metadata of an upload
  (nothing is stored). The old place ``/ga4gh/drs/v1/objects/extract-metadata`` answers
  until the sunset date with deprecation headers (``app.core.deprecation``).
- ``POST /api/v1/drs/ingest/path``: uploads a file that is already on the server, under
  ``DRS_STORAGE_PATH``, to Ferrum as the caller. For administrators.
"""

import logging
from collections.abc import AsyncIterator
from pathlib import Path

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Request,
    UploadFile,
    status,
)
from starlette.responses import Response

from app.core.auth import get_current_user, require_admin
from app.core.config import get_settings
from app.schemas.drs import DrsObject
from app.services.ferrum_backend import ingest_file_to_ferrum
from app.services.metadata_service import MetadataService

logger = logging.getLogger(__name__)

ext_router = APIRouter(tags=["DRS (BRA API)"])
legacy_router = APIRouter(tags=["DRS (deprecated paths)"])

MAX_EXTRACT_METADATA_SIZE = 50 * 1024 * 1024  # 50 MB


async def _upload_chunks(file: UploadFile, size: int = 1 << 20) -> AsyncIterator[bytes]:
    while chunk := await file.read(size):
        yield chunk


async def _read_capped(file: UploadFile, cap: int) -> bytes | None:
    """Read an upload in pieces; None as soon as it passes ``cap`` (rest not read)."""
    parts: list[bytes] = []
    total = 0
    async for chunk in _upload_chunks(file):
        total += len(chunk)
        if total > cap:
            return None
        parts.append(chunk)
    return b"".join(parts)


@legacy_router.post(
    "/objects/extract-metadata",
    status_code=status.HTTP_200_OK,
    summary="Datei-Metadaten extrahieren",
    description="Extrahiert Metadaten aus FASTA- oder VCF-Dateiinhalt (Header-Parsing).",
)
async def extract_file_metadata(
    file: UploadFile = File(...),
    current_user: dict = Depends(get_current_user),
) -> dict:
    """Extract metadata from file content (FASTA, VCF). Max 50 MB.

    Registered before ``/objects/{object_id:path}`` so ``extract-metadata`` is not
    interpreted as an object id (GA4GH clients may use path-style object ids).
    """
    content = await _read_capped(file, MAX_EXTRACT_METADATA_SIZE)
    if content is None:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="Datei zu groß (max. 50 MB für Metadaten-Extraktion)",
        )
    try:
        content_str = content.decode("utf-8", errors="ignore")
    except Exception:
        content_str = ""
    service = MetadataService()
    filename = file.filename or ""
    if filename.endswith((".fasta", ".fa", ".fna")):
        metadata = await service.extract_from_fasta(content_str)
    elif filename.endswith(".vcf"):
        metadata = await service.extract_from_vcf_header(content_str)
    else:
        metadata = {
            "name": filename,
            "size": len(content),
            "format": "unknown",
        }
    return metadata


@ext_router.post(
    "/ingest/path",
    response_model=DrsObject,
    response_model_exclude_none=True,
    summary="Upload a server-side file under DRS_STORAGE_PATH to Ferrum (BRA only)",
)
async def ingest_path_v1(
    request: Request,
    name: str = Form("registered"),
    path: str | None = Form(default=None),
    server_path: str | None = Form(default=None),
    current_user: dict = Depends(require_admin),
) -> DrsObject | Response:
    """For administrators: the folder holds files of everyone, and the copy is the caller's."""
    if not (path or server_path):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="path oder server_path angeben"
        )
    # Ferrum is the DRS: the file is uploaded to it as the caller.
    source = _file_under_drs_storage(path=path, server_path=server_path)
    return await ingest_file_to_ferrum(request, source, (name or source.name).strip())


def _file_under_drs_storage(*, path: str | None, server_path: str | None) -> Path:
    """The file ``path`` (relative) or ``server_path`` (absolute) names under DRS storage."""
    base_root = Path(get_settings().drs_storage_path).resolve()
    raw = (server_path or "").strip()
    resolved = Path(raw).resolve() if raw else (base_root / (path or "").strip()).resolve()
    try:
        rel = resolved.relative_to(base_root)
    except ValueError as err:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Pfad nicht erlaubt (muss unter DRS-Speicher liegen)",
        ) from err
    if ".." in rel.parts:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Pfad nicht erlaubt")
    if not resolved.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Datei nicht gefunden: {server_path or path}",
        )
    return resolved


ext_router.add_api_route(
    "/objects/extract-metadata",
    extract_file_metadata,
    methods=["POST"],
    summary="Extract FASTA/VCF header metadata (BRA only)",
)
