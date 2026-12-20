# BRA's compute runtime: Ferrum's `compute` profile (DRS + WES + TES + TRS, Ferrum
# ADR-043) plus what BRA's workflows need. WES runs them in this container
# (FERRUM_WES_EXECUTOR=local, set by the base image).
#
#   docker build -f deploy/compute/Dockerfile -t bioresearch-assistant-compute .
#
# Published as ghcr.io/synapticfour/bioresearch-assistant-compute:<BRA tag> by release.yml.
ARG FERRUM_COMPUTE_IMAGE=ghcr.io/synapticfour/ferrum:v0.5.5-compute@sha256:b634978ae0d56488de893932818a8914c6378cb96f73634378fa540c916cd069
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
