"""BioResearch Assistant backend application."""

# Single source for the version shown by /health, the Gaia-X compliance document and the
# DRS/WES service-info. Kept equal to backend/pyproject.toml (a test checks this);
# release images override it with APP_VERSION from the tag (release.yml sets
# BRA_RELEASE_VERSION from the tag and passes it to backend, frontend and bundle), so a
# released deployment reports the tag even when this line lags. It lagged at 0.2.20 when
# v0.2.22 was cut, which only showed outside a release: a deployment without APP_VERSION,
# or a Gaia-X document generated from a checkout. Nothing ties either number to the tag.
__version__ = "0.2.23"
