# Changelog
BioResearch Assistant — Synaptic Four
Format: [Keep a Changelog](https://keepachangelog.com)
Versioning: [Semantic Versioning](https://semver.org)

---

## [Unreleased]

## [0.2.25] - 2027-01-02

### Added

- **AI text says that it is AI text** (AI Act Art. 50). The page shows "KI-erzeugt. Bitte an den Quellen prüfen." / "AI-generated. Please check against the sources." next to every paper summary, library answer and notebook suggestion, and marks the element with `data-ai-generated="true"`. In the API, `/library/rag`, `/library/summarize` and `/locus/rag` answer with `ai_generated: true`, papers with `summary_ai_generated`, notebooks with `ai_generated_fields`. `/library/summarize` also names the model in `model_used`.

### Changed

- **The page names the real receiver of questions.** It said "Groq" in fixed text, also on a local installation without sign-in where the model runs on the same computer. Health now answers `llm.outside_provider` (for example `Groq (USA)`, or `null` when questions stay), and the page says that.
- The literature CSV calls its last column `Summary (AI-generated)` instead of `Summary`. A script that reads the column by name needs the new name.
- `docs/COMPLIANCE.md` no longer lists treatment and clinical documentation as uses: BRA is for research and makes no clinical decision.

## [0.2.24] - 2027-01-01

### Fixed

Found on 2027-01-01 by following the guides on an empty computer. CI now does the same on every pull request (`first-start`).

- **BRA starts on a computer that never ran it.** None of the compose files loaded without `FERRUM_DRS_ADMIN_SECRET`, which only the migration of old DRS data needs: Compose checks required variables in every service, also in profiles nobody asked for. The full stack also required `BRA_VERSION` without saying so; it now builds its Ferrum image from the checkout.
- **The installer writes settings that the backend accepts.** It wrote `ENVIRONMENT=production` with `DEPLOYMENT=local`, which the backend refuses, and replaced `docker-compose.full.yml` by a file of its own without Ferrum, so files and workflows answered 503. It now starts the file from the repository. An existing `.env` is completed and never overwritten; the settings of an old installer are repaired.
- **The installer never deletes a database on its own.** With another password in `.env` it removed all volumes and began anew. It now stops and says what to do.
- **The local stack listens on this computer only** (`BIND_ADDRESS`), because nobody signs in there. In production Ollama is no longer reachable from outside.
- **The page calls its own address** and nginx passes the calls on, so other ports and other computers work. Uploads above 1 MB and answers slower than a minute no longer fail at nginx.
- **Production starts.** The check against the default database password looked at the user name too, and that is `bioresearch` in `docker-compose.prod.yml`: it refused every password.
- **Production finds the language model**: the compose file set `OLLAMA_BASE_URL`, the backend read `OLLAMA_URL`; and the default model is now the one that the installer loads (`mistral`).
- `CORS_ORIGINS` with commas, as documented, stopped the backend at the start.
- `./install.sh --prod` stopped at `INSTITUTION=Meine Institution` from the example file. It now reads `.env` without running it and names everything that is missing at once. A release carries `docker-compose.prod.yml` and `.env.example`.
- `reset_db.sh` removes the right volume whatever the folder is called, and no longer prints part of the password. `backup.sh` also saves Ferrum's database and files and the settings with the pseudonymisation key.
- The guides install into a Python environment of its own (Ubuntu and Debian refuse anything else) and name the Python versions that the locked packages support.

### Security

Found on 2027-01-01 by asking every route as a stranger and as an ordinary signed-in person. All of it was in v0.2.23 and earlier. From now on `backend/tests/test_who_may_do_what.py` asks the same questions, and a new route without a sign-in fails there.

**Possible without signing in:**

- **With `FERRUM_BEARER_TOKEN` set, a stranger reached Ferrum with the operator's token.** For files, `Authorization: Bearer x` was enough; for workflows no header was needed. BRA checked only that something stood there and then used the operator's token, because `x` is not a passport. Now a request without a passport gets 401 when sign-in is on, and the operator's token is used only where BRA runs without sign-in. **If you had set it and others could reach BRA, replace that token.**

**Possible for everyone who was signed in:**

- **Changing the code mappings of all exports** (`/terminology/overrides`), also those of other people's hospital exports. Now for administrators. Check yours with `GET /api/v1/terminology/overrides`; `created_by_user_id` says who made each one.
- **Copying any file under `DRS_STORAGE_PATH` into one's own files** (`/api/v1/drs/ingest/path`), if its name was known. Now for administrators.
- **Naming another patient, or more rights, when linking a record to Solum**: BRA speaks to Solum with its own token. Now the caller's own record and the capabilities in `SOLUM_SUBJECT_CAPABILITY`; anything else is for administrators.
- **Leaving Ferrum's file and workflow routes with `..` in the path**, and reaching its others, with the caller's own token. Now 400.
- **With a typing error in `DEPSEUDO_ACCESS`, everyone who knew a mapping id could turn pseudonyms back into names.** An unknown value now means `owner`.
- **A Keycloak role `admin` of another program counted as administrator of BRA** if the token had no realm roles. Only roles of BRA's own client (`OIDC_CLIENT_ID`) count now.

## [0.2.23] - 2026-12-30

### Fixed

- **The compute image is built on the pinned Ferrum again.** `deploy/compute/Dockerfile` stayed at Ferrum v0.5.10 while `VERSIONS.lock` and the conformance workflow moved on, so `bioresearch-assistant-compute` v0.2.21 and v0.2.22 contain Ferrum v0.5.10. They lack every Ferrum fix since then, among them the access rules for htsget (v0.5.16), attachments that could run as the workflow engine, and cut-off downloads that looked complete (both v0.5.19). Now v0.5.20. **Move to this release if you run BRA with its compute image.**
- Examples for Azure, OTC and offline installs named BRA v0.2.1.

## [0.2.21] - 2026-12-26

- Pin Ferrum v0.5.7 (`9fde0000`).

- Pin Ferrum v0.5.6 (`6d32cd11`).

- **Ferrum compute base v0.5.5.** `deploy/compute/Dockerfile` and the conformance workflow use `ghcr.io/synapticfour/ferrum:v0.5.5-compute@sha256:b634978a…`; `VERSIONS.lock` pins Ferrum v0.5.5 (`5f510ae6`). v0.5.5 adds the pathogen sample metadata (F1) and one shared migration (a database it migrated cannot be opened by v0.5.4); no route BRA uses changes.

## [0.2.20] - 2026-12-20

BRA's DRS is Ferrum's, as its WES already is: the built-in Python DRS is removed. Upgrade note: an install without `FERRUM_DRS_URL` (or a service registry) answers 503 on every DRS request from this version on. The compose files already set it. Objects a native install kept under `DRS_STORAGE_PATH` move to Ferrum with `backend/scripts/import_drs_to_ferrum.py` (dry run without `--apply`).

### Removed

- **Built-in DRS.** `app/services/drs_service.py` (local object store with sidecar ACL), `drs_streaming.py`, `drs_access_url.py` and `scripts/backfill_tenancy.py` are gone. `/ga4gh/drs/v1` and `/api/v1/drs` are always proxied to Ferrum, still only for signed-in callers (401 without a token when sign-in is on, although Ferrum may serve unbound metadata anonymously); without a Ferrum DRS they answer 503 with what to set, and `/api/v1/health` reports `ga4gh_backend.drs: none`. BRA serves only the two endpoints Ferrum has no equivalent for: `POST /api/v1/drs/objects/extract-metadata` (FASTA/VCF header metadata, nothing stored; the old `/ga4gh/drs/v1/...` place keeps its deprecation headers until 15 January 2027) and `POST /api/v1/drs/ingest/path` (uploads a server-side file under `DRS_STORAGE_PATH` to Ferrum as the caller).

### Changed

- **PhenoFlow, phenopacket asset links and the FAIR export read DRS objects from Ferrum.** Before, they read BRA's local store even when DRS was proxied to Ferrum, so they missed objects stored there. New `app/services/ferrum_drs.py` reads objects, access URLs and the catalog as the caller (owner isolation applies). `scripts/seed_demo_data.py` uploads the demo FASTA and VCF to Ferrum and links them by Ferrum's ids.
- **Conformance: HelixTest DRS checks go through BRA to Ferrum.** The `helixtest-ga4gh` job sets `FERRUM_DRS_URL` to the Ferrum compute container and seeds `test-object-1` there.
- **Ferrum compute base v0.5.4.** `deploy/compute/Dockerfile` and the conformance workflow use `ghcr.io/synapticfour/ferrum:v0.5.4-compute@sha256:98d198bf…`; `VERSIONS.lock` pins Ferrum v0.5.4 (`7b3ff918`). v0.5.4 completes ADR-043 phase 3 with no route or behaviour change.

## [0.2.19] - 2026-12-18

BRA's workflows now run on Ferrum's `compute` profile, the same way DRS runs on Ferrum (Ferrum ADR-043 phase 3). BRA has no WES of its own any more. Upgrade note: the compose service `ferrum-drs` (SQLite) is replaced by `ferrum` (compute, Postgres `ferrum-db`), which serves DRS and WES. Objects stored with v0.2.18 stay in the old volume until you run `docker compose --profile migrate run --rm drs-migrate --apply` (dry run without `--apply`; start `ferrum-drs-legacy` first). BLAST databases move to the volume `blast_data` (`./setup-blast-db.sh`).

- **WES: Ferrum's `compute` image is BRA's WES.** The compose files start `ferrum` from `bioresearch-assistant-compute` (Ferrum compute plus BLAST+ and `blast.nf`, built from `deploy/compute/Dockerfile`) and set `FERRUM_WES_URL`. BLAST and PhenoFlow submit their runs with the user's token; Ferrum runs Nextflow in its container, keeps runs per owner and accepts only workflows under `FERRUM_WES_ALLOWED_WORKFLOW_SOURCES` (`file:///opt/bra/workflows/`). `/ga4gh/wes/v1` is proxied to Ferrum; without `FERRUM_WES_URL` or a service registry it answers 503, and `/api/v1/health` reports `ga4gh_backend.wes: none`.
- **BLAST runs as a WES run.** `POST /api/v1/blast/search` submits `BLAST_WORKFLOW_URL` with the query as a workflow attachment; results are read from the run's `results.xml` output in Ferrum. New `pipelines/blast/blast.nf` checks program, database and query names and refuses anything else. New settings `BLAST_WORKFLOW_URL`, `BLAST_DB_DIR`, `BLAST_EXTRA_DATABASES` (`16S_ribosomal_RNA` is now allowed by default).
- **Fix: the Biopython BLAST parser read fields that `NCBIXML` does not have** (`hit_start`, `hit_end`, `hit`; NCBIXML names them `sbjct_*`), so real results failed with 500. A test now parses real `blastn` output with both parsers.
- **PhenoFlow** stores Ferrum's run ids (migration `012`, `phenoflow_run_items.wes_run_id` becomes text; earlier UUIDs stay valid) and reads run state live from Ferrum.
- **Removed:** BRA's Python WES (`app/services/wes_service.py`, `/ga4gh/wes/v1` endpoints, Nextflow and BLAST+ in the backend image, `pipelines/blast/blast_search.nf`) and the settings `WES_WORK_DIR`, `WES_SUBPROCESS_TIMEOUT_SECONDS`, `BLAST_WORKFLOW_PATH`, `WES_ALLOW_REMOTE_WORKFLOWS`, `WES_ALLOWED_WORKFLOW_HOSTS`. The table `workflow_runs` stays in the database, unused.
- **New `backend/scripts/migrate_ferrum_drs.py`** copies DRS objects from v0.2.18's Ferrum to the compute Ferrum with owners, aliases (including the old id) and SHA-256 checks; dry run by default, resumes from its map file.
- **Conformance:** `helixtest-ga4gh` runs HelixTest's WES checks through BRA's proxy against Ferrum's compute image.
- **Release:** a second image, `ghcr.io/synapticfour/bioresearch-assistant-compute`.

- **Pins: Ferrum v0.5.3.** The compute image builds on `ghcr.io/synapticfour/ferrum:v0.5.3-compute@sha256:1c4b8607…`; `VERSIONS.lock` names v0.5.3 (`d63bd33`). The migrate profile keeps `v0.5.2-drs` to read v0.2.18's DRS data.

## [0.2.18] - 2026-12-18

BRA's DRS is now Ferrum's `drs` profile. Upgrade note: existing DRS objects stay in BRA's old storage until you run `backend/scripts/import_drs_to_ferrum.py --apply` (dry run without `--apply`). Production compose needs `FERRUM_DRS_ADMIN_SECRET` and the OIDC settings.

- **DRS: Ferrum's `drs` image is BRA's DRS (Ferrum ADR-043 step 5).** The compose files start a `ferrum-drs` service (SQLite, own volume, only reachable from BRA) and point `FERRUM_DRS_URL` at it unless `.env` sets another Ferrum. BRA forwards the caller's token. Ferrum records owner and team per object and enforces `ISOLATION_MODE` itself, with the same OIDC settings and team rule. `POST /api/v1/drs/ingest/path` uploads the server-side file to Ferrum as the caller. New `backend/scripts/import_drs_to_ferrum.py` moves old local DRS data with owners, aliases and SHA-256 checks; it defaults to a dry run and resumes after interruption. See `docs/ISOLATION-MODES.md`. Needs Ferrum v0.5.1 (`drs` image, owner isolation).
- **`docker-compose.prod.yml`: the backend now gets the OIDC settings, `PASSPORT_AUDIENCE` and `ISOLATION_MODE`.** Before, the production compose passed none of them, so a production backend could not start. The production DRS also had no volume.
- **Pins: Ferrum v0.5.1, Solum v0.1.5, HelixTest v0.2.3** in `VERSIONS.lock`. Ferrum v0.5.0 removed its deprecated `/ga4gh` aliases; BRA's proxy already uses Ferrum's `/api/v1/drs` since v0.2.17. The compose files pin `ghcr.io/synapticfour/ferrum:v0.5.1-drs@sha256:5dce43aa…`.

## [0.2.17] - 2026-12-16

DRS in Ferrum's layout before Ferrum removes its deprecated aliases (G7), and fixes from an external review. `VERSIONS.lock` pins Ferrum v0.4.1 and HelixTest v0.2.1. With `FERRUM_DRS_URL` or the service registry set, this release needs Ferrum v0.4.0 or later (Ferrum-only DRS calls go to Ferrum's `/api/v1/drs`).

- **Fixes from an external review (16.12.2026).**
  - DRS: an object id belongs to whoever registered it. Another user uploading the same file name, or registering it by path, gets 409 instead of replacing the bytes and taking over the access entry. Metadata extraction reads in pieces and stops at 50 MB. Listing reads the access file once per request instead of once per object.
  - Zenodo: users upload with their own token (header `X-Zenodo-Token`, field on the FAIR export page). `ZENODO_TOKEN` is used only for admins. The token goes in the `Authorization` header instead of the query string, and Zenodo's error text is logged, not returned.
  - `/api/v1/gaia-x/compliance` claims a data location and GDPR alignment only when the operator sets `DATA_LOCATION` or `GDPR_ALIGNMENT_DECLARED`; data sovereignty follows whether question text leaves the host. `/api/v1/health` reports `gaia_x_alignment: false`, matching `gaia_x_ready`. `/health/ready` no longer puts the database error in its answer.
  - WES: with `WES_ALLOW_REMOTE_WORKFLOWS=1`, an empty `WES_ALLOWED_WORKFLOW_HOSTS` allows no remote host (before: every host). Cloud metadata hosts and addresses are refused even when listed; URLs with userinfo are refused.
  - Visas: only from `OIDC_ISSUER`, the Ferrum broker and the new `GA4GH_VISA_ISSUERS`; `iss` is verified.
  - Team mode no longer forms a team from the mail domain. Without a visa, group or organization claim a user keeps their data to themselves.
  - One version: `backend/app/__init__.py` (0.2.16, the latest tag) feeds `/health`, the compliance document and the DRS/WES service-info; pyproject, package.json and Docker defaults match, checked by a test. Comma-separated values in `WES_ALLOWED_WORKFLOW_HOSTS` and `SERVICE_REGISTRY_HOST_ALLOWLIST` no longer fail at start (JSON lists still work).
- **DRS in Ferrum's layout (Ferrum ADR-042), so G7 does not break BRA.** `/ga4gh/drs/v1` carries only what the DRS specification defines. Catalog, upload, byte stream and metadata extraction move to `/api/v1/drs` with Ferrum's paths and shapes: `GET /api/v1/drs/objects` (array of DRS objects), `POST /api/v1/drs/ingest/file` (form `file`, `name`), `GET /api/v1/drs/objects/{id}/stream`; BRA-only `POST /api/v1/drs/ingest/path` and `/objects/extract-metadata`. The old places answer until the next release with `Deprecation`, `Sunset: Fri, 15 Jan 2027` and `Link: rel="successor-version"`. Access URLs in DRS objects point at the new stream path. The frontend uses the new paths.
- **Ferrum proxy follows the same layout.** With `FERRUM_DRS_URL` (or the service registry), spec paths go to Ferrum's `/ga4gh/drs/v1`, Ferrum-only ones (catalog, stream, ingest; also when a client still calls the old BRA path) to Ferrum's `/api/v1/drs`, which is where they stay after Ferrum removes its aliases. BRA-only endpoints are no longer forwarded. Request and response bodies are streamed instead of read whole.
- **Uploads stream.** DRS uploads are written to disk while they arrive (the old path read the file into memory), with MD5 and SHA-256 computed on the way; DRS objects list SHA-256 first, as Ferrum does.
- **idna 3.22** in `requirements.txt` and the hashed lock.

## [0.2.3] – [0.2.16] - 2026-10 to 2026-12-15

Tags v0.2.3 to v0.2.16 were cut without their own sections here. Their changes, newest first:

- **Single sign-on (v0.2.16).** With the broker, the login page tries one silent sign-in per tab (`prompt=none`), so a Keycloak session from Ferrum or another app on the same broker signs the assistant in. Without one the broker answers `login_required` and the page shows the sign-in button (`/login?sso=0`). Sign-out returns the broker `/logout` URL, which ends the Keycloak session for every app on that broker. Needs ga4gh-infra 0.2.16. `VERSIONS.lock` pins Ferrum v0.3.26 and ga4gh-infra-v0.2.16.
- On a host whose BLAST scope is the allowlist, Workflows does not offer STAR, GATK, a custom Nextflow URL, or a BLAST form that asks for nt, nr, and an e-value. The page points at BLAST. The BLAST page no longer adds a Nextflow warning beside a working search. Pseudonymization states which patterns this demo recognizes.
- The Phenopackets page follows the health feature. A build that includes the schema shows the list and the create button. PhenoFlow stays closed while Nextflow is absent, and that note no longer says Phenopackets are missing.
- The demo signs in through the GA4GH broker, the same entry Ferrum uses. The browser passport is stored as an httpOnly cookie and sent on Ferrum and execution-gate calls. A shared researcher password is not used. Phenopackets are part of the slim demo image.
- Licence is Apache-2.0 from this commit. Versions released before this change were published under the Business Source License 1.1. See [LICENSING-HISTORY.md](LICENSING-HISTORY.md).
- A `v*.*.*` tag no longer builds or attaches `bra-offline-*.tar.gz` or `models-bundle-*.tar.gz`. GitHub rejects a Release asset at or above 2 GiB. The tag still publishes the two GHCR images, `install.sh`, `import.sh`, and `SHA256SUMS.txt`. The archives are built on `workflow_dispatch` and distributed as an OCI artifact or from a download host ([docs/RELEASING.md](docs/RELEASING.md)).

## [0.2.2] - 2026-10-03

- **Service registry lookup** — `SERVICE_REGISTRY_URL` resolves DRS (`drsservice`) and WES. A missing `stale` field is fresh. Several fresh rows are an error unless a service id or organization is set. An empty host allowlist does not restrict ordinary hosts and is unsafe for a public deployment. Loopback, link-local, and cloud metadata stay blocked unless that host is listed. The service URL must use the registry URL's scheme. A failed lookup with a static `FERRUM_*_URL` is logged as a static fallback.
- Production Compose starts Ollama only with `--profile ollama`. `LLM_PROVIDER=anthropic` or `openai_compatible` boots without that container. `/api/v1/health` stays `healthy` when the model server is absent.
- OIDC and RAM notes label what the unit tests cover and what was not executed (no live Keycloak or broker login; RAM figures are Compose limits, not a measured RSS).

- Optional module `modules/variant_interpretation/`: juxtaposes a Locus RAG source list with Ferrum DRS/WES technical metadata only when `LOCUS_ENABLED` and both `FERRUM_DRS_URL` and `FERRUM_WES_URL` are set. Otherwise it stays inactive and does not raise. No recommendation, no diagnosis, no new data source.
- Docs: supported versions in [SECURITY.md](SECURITY.md) are **0.2.x** (v1.0.0 remains a published mistake tag). DPA/AVV is on request — there is no `docs/AVV-TEMPLATE.md` in this tree.
- HelixTest patch `0001-default-bearer-for-confidential-drs-wes.patch` regenerated against suite SHA `4a10e12` (`HELIXTEST_DEFAULT_BEARER` on `get_builder` / `post_json`).
- Release workflow writes notes to `release-notes.md` and uses `body_path` (git log bodies can contain `EOF` and broke `GITHUB_OUTPUT`).
- `make verify-release` is the local gate before a tag. Push to `main` and pull requests run the secret scan and dependency review. Product CI, conformance, CodeQL, `build-images.yml`, and deploys are `workflow_dispatch`. A `v*.*.*` tag runs the Release workflow: GHCR backend and frontend images, plus the offline bundle on the GitHub Release. The models bundle stays a manual dispatch.

### Security

- **urllib3 2.8.0** — PYSEC-2026-4175 (HTTPS proxy TLS configuration ignored or overridden), PYSEC-2026-4176 (chunked deflate streaming can loop), PYSEC-2026-4177 (unbounded chunk-size line). `requirements.txt` already allowed `>=2.5.0,<3`. The lock pin moved from 2.7.0.
- **axios 1.20.0 and DOMPurify 3.4.16** — production `npm audit` reported high-severity axios issues through 1.19.0 and a DOMPurify hook issue in 3.4.13–3.4.15. The lock now has the patched releases inside the existing ranges. `react-router` 6.30.6 still has two moderate advisories whose non-breaking fix is not published; the 7.18.4 upgrade is a major and is not in this tag. `npm audit --omit=dev --audit-level=high` is the release gate.
- **Not upgraded in this tag.** `transformers` 4.57.6 still has PYSEC-2026-3929 (`save_pretrained` path traversal, fix 5.10.0) and PYSEC-2026-4174 (custom generation code downloaded before trust consent; pip-audit listed no fix). `sentence-transformers` 2.7.0 still has PYSEC-2026-4164 (local model load bypasses `trust_remote_code`, fix 5.6.0). Those fixes are 5.x majors. `make verify-release` ignores those three ids and the older transformers ids already recorded on this line. spaCy `de-core-news-sm` and `en-core-web-sm` are not on PyPI, so pip-audit skips them.

## [0.2.1] - 2026-08-17

Suite join tag (Ferrum HTTP proxy + visa-verify + HelixTest pin). Git tag `v0.2.1`.

- Optional Ferrum DRS/WES HTTP proxy (`maybe_proxy_ferrum`) when `FERRUM_*` URLs are set. Tag **v0.2.0** does not include this.
- Commercial path: [COMMERCIAL.md](docs/COMMERCIAL.md). BRA stays a separate license; no combo SKU.
- HelixTest pin **v0.1.3** (`1832c04`).
- BUSL Change Date: four years from each version (no longer `2030-03-01`).
- README badges: GAIA-X / DSGVO are **not certified**.
- Nested GA4GH visa JWTs (`ga4gh_passport_v1`) are signature-verified (broker JWKS, then visa `iss`). Failed visas are dropped. Dataset bytes stay Ferrum’s job when `FERRUM_*` URLs are set.
- JupyterLite-class compute notebooks (nbformat v4 / Pyodide in the SPA). Optional JupyterHub sidecar without `DATABASE_URL`. No JupyterHub in Ferrum, no Colab.
- Institute IdP profiles (`OIDC_PROFILE`: Keycloak, Entra, LS Login, broker): groups isolation, RP-initiated logout, Entra without Passport scope. BRA does not issue Passports.

## [0.2.0] - 2026-08-15

Pre-1.0 release. The March 2026 initial tag was published as v1.0.0 by mistake.

### Added

- **`make prove`** — backend pytest without Docker and without the coverage gate (that remains CI).

### Security (Uniklinik-Bar)

- Production start refuses unauthenticated local auth, `ISOLATION_MODE=open`, CORS `*`, missing OIDC, and default DB password `bioresearch`.
- OIDC callback sets an httpOnly session cookie and redirects to the SPA (`/auth/callback`); tokens are not returned as JSON.
- WES/BLAST/PhenoFlow/DRS/notebook queries are tenant-scoped; owner-less workflow runs are rejected outside `open`.
- BLAST databases and local `.nf` paths are allowlisted; HelixTest TRS stubs require `WES_HELIXTEST_STUBS=1`.
- Markdown preview is sanitized (DOMPurify). Docker socket removed from default compose (optional DiD overlay only).
- Nextflow install pinned to a GitHub release tag (no `curl | bash`).
- Operator checklist: [docs/deployment/UNIKLINIK.md](docs/deployment/UNIKLINIK.md).

- Locus (curated on-prem RAG): `locus_chunks` table, `LOCUS_ENABLED`, `GET/POST /api/v1/locus/*`, demo seed script — see [docs/LOCUS-MODULE.md](docs/LOCUS-MODULE.md).

### Security (supply chain, 2026-08-15)

- JWT verification uses PyJWT + cryptography (no python-jose / python-ecdsa).
- `cryptography` ≥50 (Presidio anonymizer pinned at 2.2.362 so 2.2.364 cannot cap below 50).
- `pytest` ≥9.0.3 with `pytest-asyncio` ≥1.3.
- GitHub Actions checkout/setup-python/setup-node v7, cache v6.
- Dependabot disabled again (unreviewed majors). Operator patching: `pip-audit` / `npm audit` in CI. Residual transformer 4.x advisories documented in [docs/SBOM.md](docs/SBOM.md).

## [0.1.0] - 2026-03-01

Initiales Release von BioResearch Assistant.
Vollständige KI-gestützte Forschungsplattform
für biomedizinische Forschung — DSGVO-konform,
on-premise, Open Standards.

### Features

#### Literaturrecherche
- PubMed Integration mit Keyword-Suche
- PII-Erkennung vor Suchanfragen
- Paper-Speicherung in lokaler Bibliothek
- KI-Zusammenfassungen (DE/EN, gecacht)
- Bulk Import (CSV/JSON/ZIP)

#### Semantische Bibliothekssuche
- Multilinguales Embedding-Modell
  (paraphrase-multilingual-mpnet-base-v2, 768-dim)
- Vektorbasierte Ähnlichkeitssuche via pgvector
- Konfigurierbarer Threshold-Slider (0.3–1.8)
- Similarity Score pro Ergebnis (0–100%)
- Query Preprocessing (Stopwort-Extraktion)

#### RAG — Frag deine Bibliothek
- Natürlichsprachige Fragen an gespeicherte Papers
- LLM-generierte Prosa-Antworten mit Quellenangaben
- Kontext-Truncation (8000 Zeichen, Ollama-sicher)
- Vollständig lokal (Ollama) oder Anthropic API
- Prompt-Injection Schutz

#### Pseudonymisierung (DSGVO)
- Presidio-basierte PII-Erkennung
- Deutsche Sondermuster: LANR, Patienten-IDs,
  Datumsformate (DD.MM.YYYY), Telefonnummern
- Konfigurierbare Patienten-ID Patterns (.env)
- AES-256 verschlüsselte Mapping-Speicherung
- Vollständiges Audit Log
- De-Pseudonymisierung mit API-Key

#### Phenopackets v2
- GA4GH Phenopackets v2.0 Standard
- HPO Ontologie Integration (EBI API)
- Validierung, Export, Verknüpfung mit Literatur
- Direkte Literatursuche aus Phenopacket

#### DRS — Dateiverwaltung
- GA4GH DRS v1.4 Standard
- Upload bis 500MB (Drag & Drop)
- Große Dateien (>500MB) via Server-Pfad
- VCF Metadaten-Extraktion (Header-Parsing)
- FASTA, VCF, FASTQ, BAM, CRAM, BED, GFF

#### BLAST Sequenzsuche
- Direkte Binary-Ausführung (kein shell=True)
- IUPAC Sequenz-Validierung
- DB-Status Check vor Suche
- Setup Script (setup-blast-db.sh)
- Unterstützte DBs: 16S, nt, nr

#### Pipelines & Workflows (GA4GH WES)
- GA4GH WES v1.1 Standard
- Nextflow Pipeline Integration
- Async Subprocess Execution
- Status, Logs, Cancel

#### Research Notebook (ELN)
- Markdown-basiertes Laborbuch
- Auto-Save (2s Debounce)
- KI-Assistent (Zusammenfassung + Nächste Schritte)
- KI liest verknüpfte Papers als Kontext
- Verknüpfung: Papers, DRS, Phenopackets
- Export als Markdown

#### FAIR Data Export
- 3-Schritt Wizard
- FAIR Compliance Score (F/A/I/R)
- DataCite + Dublin Core Metadaten
- Data Management Plan Template
- ZIP Download
- Optionaler Zenodo Upload (DOI)

#### Sicherheit (OWASP Top 10)
- Security Headers (X-Content-Type-Options,
  X-Frame-Options, Referrer-Policy, HSTS)
- BLAST Sequenz-Validator (IUPAC only)
- Workflow Allowlist
- CORS Production Warning
- Dev Mode Auth blockiert in Produktion
- Rate Limiting (slowapi) auf allen Endpoints
- Zenodo SSRF URL Allowlist
- Prompt-Injection Schutz (RAG)
- Vollständiges Audit Logging

#### Standards & Compliance
- DSGVO / GDPR konform
- §393 SGB V (On-premise)
- GDNG 2025
- GAIA-X Standard Compliance
- GA4GH WES v1.1, DRS v1.4, Phenopackets v2.0
- FAIR Prinzipien
- OWASP Top 10
- HIPAA (technisch)
- ICH GCP E6(R3)
- EHDS-ready (Pflichten ab 2029)
- NIS2 Supply Chain ready

#### Infrastruktur
- FastAPI + PostgreSQL 16 + pgvector
- React + TypeScript + Tailwind CSS
- Ollama (lokal) oder Anthropic API
- Docker Compose (One-Command Install)
- Alembic Datenbankmigrationen
- Railway / Vercel Deployment Support

---

## Roadmap

### [1.1.0] — Hybrid Search & Collaboration
Geplant: 2026 Q2

- Hybrid Search (Vektor + Keyword kombiniert)
- Team Collaboration im ELN
  (Notebooks teilen, kommentieren)
- VCF → Literatursuche Button
  (Gen-Extraktion aus VCF-Header)
- Notebook Templates

### [1.2.0] — Platform & Compliance
Geplant: 2026 Q3

- Version History im ELN
- GAIA-X Level 1 Verifiable Credential
- BSI C5 Self-Assessment
- Data Use Ontology (DUO) in Phenopackets
- Notebook Export als PDF

### [2.0.0] — Enterprise & Genomic Privacy
Geplant: 2027 Q1

- Crypt4GH: Verschlüsselung genomischer Daten
  nach GA4GH Standard (hg-Crypt4GH)
- ISO 27001 Zertifizierung
- EHDS Secondary Use Compliance (2029 vorbereiten)
- Multi-Tenant Architektur
- SSO Enterprise Integration

---
