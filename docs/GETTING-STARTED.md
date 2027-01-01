# Getting started

**Prerequisites:** Docker Desktop, Python 3.11 or 3.12, about 8 GB RAM (16 GB recommended), about 20 GB free disk. Full variants: [INSTALL.md](INSTALL.md).

## Zero-risk proof (no Docker)

```bash
python3 -m venv .venv && . .venv/bin/activate      # Python 3.11 or 3.12
pip install --require-hashes --no-deps --extra-index-url https://download.pytorch.org/whl/cpu -r backend/requirements.lock
make prove
```

If the tests pass, the last line is `BRA prove OK. Live stack: make up`. The coverage gate stays in CI (`pytest --cov-fail-under=72`), not in `make prove`.

## Compose stack

```bash
make up
```

The first start writes `.env` with new passwords and keys, builds three images (10 to 20 minutes) and loads the language model last. `make install` does the same and asks for ports, model and isolation first. A second run keeps every setting in `.env`. After start:

- Frontend: http://localhost:3000
- Backend API: http://localhost:8000
- API docs: http://localhost:8000/docs

All of it listens on this computer only, and nobody has to sign in. Example papers, a phenopacket and a notebook: `docker compose -f docker-compose.full.yml exec backend python scripts/seed_demo_data.py`.

Local Vite frontend is typically `http://localhost:5173`.

Stop and keep data: `make down`. Remove volumes: `make destroy`.

## Optional Ferrum / Solum

The compose files start Ferrum's `compute` image (service `ferrum`, with its own database in BRA's PostgreSQL) as BRA's DRS and WES; BLAST and PhenoFlow run there. To use an institutional Ferrum instead, set `FERRUM_DRS_URL` and `FERRUM_WES_URL` (including the `/ga4gh/drs/v1` and `/ga4gh/wes/v1` prefixes). BRA has no WES of its own: without `FERRUM_WES_URL` workflows answer 503. See [IDENTITY.md](IDENTITY.md).

Solum subject-link: [SOLUM-SUBJECT-BRIDGE.md](SOLUM-SUBJECT-BRIDGE.md).

Next: [ARCHITECTURE.md](ARCHITECTURE.md) · [FOR-EVALUATORS.md](FOR-EVALUATORS.md).
