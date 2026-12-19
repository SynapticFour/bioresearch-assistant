# Architecture

```
┌─────────────┐     ┌─────────────────┐     ┌──────────────┐
│   React     │────▶│    FastAPI      │────▶│ PostgreSQL   │
│ TypeScript  │     │   Python 3.11   │     │ + pgvector   │
│ Tailwind    │     │   SQLAlchemy    │     │ (768-dim)    │
└─────────────┘     └────────┬────────┘     └──────────────┘
                             │
                    ┌────────▼────────┐
                    │   Ollama (local)│
                    │   Presidio NLP  │
                    └─────────────────┘
```

BRA is a workbench: UI + FastAPI backend. Its GA4GH DRS and WES under `/ga4gh/` are Ferrum's: BRA proxies them to `FERRUM_DRS_URL` / `FERRUM_WES_URL` (or the service registry) and answers 503 without them ([IDENTITY.md](IDENTITY.md)).

Local LLM is optional (Ollama). External LLM APIs send content to that provider. Locus (on-prem RAG): [LOCUS-MODULE.md](LOCUS-MODULE.md). Deployment matrix: [deployment/README.md](deployment/README.md).

The longer contributor overview is [../ARCHITECTURE.md](../ARCHITECTURE.md). Decision records are indexed in [adr/README.md](adr/README.md). What stays on the computer, and what goes outside, is in the [README](../README.md#what-stays-on-your-computer-and-what-goes-outside).
