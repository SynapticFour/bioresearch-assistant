# BRA's compute runtime: Ferrum's `compute` profile (DRS + WES + TES + TRS, Ferrum
# ADR-043) plus what BRA's workflows need. WES runs them in this container
# (FERRUM_WES_EXECUTOR=local, set by the base image).
#
#   docker build -f deploy/compute/Dockerfile -t bioresearch-assistant-compute .
#
# Published as ghcr.io/synapticfour/bioresearch-assistant-compute:<BRA tag> by release.yml.
ARG FERRUM_COMPUTE_IMAGE=ghcr.io/synapticfour/ferrum:v0.5.22-compute@sha256:01a3693e62958142fc39556ecce3435ece28a3810a3a281f8cc86ebfe1449bf7
FROM ${FERRUM_COMPUTE_IMAGE}

USER root
# NCBI BLAST+ from Debian (blastn, blastp, …). Databases come from the BLAST volume.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ncbi-blast+ \
    && rm -rf /var/lib/apt/lists/*

# BRA's workflows. WES accepts only these (FERRUM_WES_ALLOWED_WORKFLOW_SOURCES): they
# run with the gateway's environment. Compose may add more sources.
COPY pipelines/blast/blast.nf /opt/bra/workflows/blast.nf
ENV FERRUM_WES_ALLOWED_WORKFLOW_SOURCES=file:///opt/bra/workflows/ \
    BLASTDB=/blast/db

USER 65532:65532
