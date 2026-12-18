"""BioResearch Assistant backend application."""

# Single source for the version shown by /health, the Gaia-X compliance document and the
# DRS/WES service-info. Kept equal to backend/pyproject.toml (a test checks this);
# release images override it with APP_VERSION from the tag.
__version__ = "0.2.18"
