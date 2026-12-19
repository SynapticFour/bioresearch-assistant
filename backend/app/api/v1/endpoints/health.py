"""Health check endpoints for monitoring and load balancers."""

import logging
import os
import shutil
import time
from typing import Any

import httpx
from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_db
from app.services.ferrum_backend import ferrum_drs_configured
from app.services.ferrum_wes import ferrum_wes_configured

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/health", tags=["health"])

_FEATURES_TTL_SECONDS = 60.0
_features_cache: tuple[float, dict[str, Any]] | None = None


def reset_features_cache() -> None:
    """Drop cached feature flags (tests)."""
    global _features_cache
    _features_cache = None


async def check_features() -> dict[str, Any]:
    """Prüfe welche Features wirklich verfügbar sind.

    Gibt ehrliche Feature Flags zurück (keine Frontend-Env-Variablen).
    Cached for 60s in non-test deployments so probes do not load spaCy/models.
    """
    global _features_cache
    testing = os.environ.get("TESTING") == "1"
    now = time.monotonic()
    if not testing and _features_cache is not None:
        cached_at, cached = _features_cache
        if now - cached_at < _FEATURES_TTL_SECONDS:
            return dict(cached)

    features = await _compute_features()
    if not testing:
        _features_cache = (now, features)
    return dict(features)


async def _compute_features() -> dict[str, Any]:
    features: dict[str, Any] = {
        "embeddings": False,
        "semantic_search": False,
        "llm_summaries": False,
        "locus_rag": False,
        "spacy_ner": False,
        "blast": False,
        "nextflow": False,
    }

    # Import only — do not construct SentenceTransformer (downloads/loads weights).
    try:
        from sentence_transformers import SentenceTransformer  # noqa: F401

        features["embeddings"] = True
        features["semantic_search"] = True
    except ImportError:
        pass

    settings = get_settings()
    backend = settings.resolved_llm_backend()
    if backend == "anthropic":
        key = (settings.anthropic_api_key or "").strip()
        features["llm_summaries"] = bool(
            key and key != "dummy" and key.startswith("sk-ant-") and len(key) > 20
        )
    elif backend == "openai_compatible":
        base = (settings.openai_api_base or "").strip().rstrip("/")
        if base:
            try:
                headers: dict[str, str] = {}
                ok = (settings.openai_api_key or "").strip()
                if ok:
                    headers["Authorization"] = f"Bearer {ok}"
                async with httpx.AsyncClient(timeout=5.0) as client:
                    resp = await client.get(f"{base}/models", headers=headers)
                    features["llm_summaries"] = resp.status_code == 200
            except (httpx.HTTPError, OSError, ValueError):
                features["llm_summaries"] = False
        else:
            features["llm_summaries"] = False
    else:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(
                    f"{settings.ollama_base_url.rstrip('/')}/api/tags",
                    timeout=5.0,
                )
                if resp.status_code == 200:
                    data = resp.json()
                    models = data.get("models", [])
                    features["llm_summaries"] = len(models) > 0
                else:
                    features["llm_summaries"] = False
        except (httpx.HTTPError, OSError, ValueError):
            features["llm_summaries"] = False

    # Package presence only — do not load the spaCy pipeline on every probe.
    try:
        import spacy

        features["spacy_ner"] = bool(spacy.util.is_package("de_core_news_sm"))
    except ImportError:
        pass

    from app.core.profile import is_demo_profile

    features["blast"] = shutil.which("blastn") is not None or bool(settings.execution_gate_url)
    if settings.execution_gate_url and is_demo_profile():
        features["blast_scope"] = "allowlist"
    elif features["blast"]:
        features["blast_scope"] = "local"
    else:
        features["blast_scope"] = "off"
    features["nextflow"] = shutil.which("nextflow") is not None
    try:
        import phenopackets.schema.v2  # noqa: F401

        features["phenopackets"] = True
    except ImportError:
        features["phenopackets"] = False
    features["locus_rag"] = bool(getattr(settings, "locus_enabled", False))

    from app.core.llm_choice import anthropic_key_usable

    if not features["llm_summaries"] and anthropic_key_usable(settings):
        features["llm_summaries"] = True
    return features


@router.get("", response_model=dict[str, Any])
async def health_check() -> dict[str, Any]:
    """Basic liveness probe: returns 200 if the API is running.

    Returns:
        dict: Status, version, metadata, and honest feature flags.
    """
    settings = get_settings()
    features = await check_features()
    from app.core.llm_choice import llm_catalog, question_text_leaves_this_host, resolve_backend

    backend = resolve_backend(settings)
    data_sovereignty = "partial" if question_text_leaves_this_host(settings, backend) else "full"
    return {
        "status": "healthy",
        "version": settings.version,
        "developed_by": (
            "Synaptic Four — proudly developed by individuals on the autism spectrum in Germany."
        ),
        "ga4gh_alignment": True,
        # Same value as gaia_x_ready in /gaia-x/compliance: no Gaia-X certification.
        "gaia_x_alignment": False,
        "features": features,
        "deployment": (settings.deployment or "").lower(),
        "profile": os.environ.get("BRA_PROFILE", "").strip().lower() or "full",
        "data_sovereignty": data_sovereignty,
        "llm": llm_catalog(settings),
        "ga4gh_backend": {
            # BRA has no DRS of its own either: Ferrum's, or none configured.
            "drs": "ferrum" if ferrum_drs_configured(settings) else "none",
            # BRA has no WES of its own any more (Ferrum ADR-043 profile compute).
            "wes": "ferrum" if ferrum_wes_configured() else "none",
        },
    }


@router.get("/ready", response_model=dict[str, Any])
async def readiness_check(
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any] | JSONResponse:
    """Readiness probe: checks database connectivity.

    Returns 200 only if a simple DB query succeeds. Returns 503 when the DB
    is unreachable (Kubernetes readiness / load balancer).
    """
    try:
        await db.execute(text("SELECT 1"))
        return {"status": "ready", "database": "connected"}
    except Exception:
        # Details only in the log: this probe is unauthenticated and the error text can
        # name the database host.
        logger.exception("Readiness check failed")
        return JSONResponse(
            status_code=503,
            content={"status": "not_ready", "database": "disconnected"},
        )
