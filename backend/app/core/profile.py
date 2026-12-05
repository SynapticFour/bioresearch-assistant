"""Process profile for the demo image.

``BRA_PROFILE=demo`` is the slim image: no local torch, spaCy, BLAST, Nextflow,
or JRE. Workflow execution is Ferrum's WES. The language model is an HTTP API.
"""

from __future__ import annotations

import os


def is_demo_profile() -> bool:
    return os.environ.get("BRA_PROFILE", "").strip().lower() == "demo"
