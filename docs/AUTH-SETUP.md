# Authentifizierung einrichten

## Überblick
BioResearch Assistant unterstützt OpenID Connect (OIDC)
mit GA4GH Passport Spec v1.2.

**Datenisolation:** In Produktion ist `ISOLATION_MODE=user` oder `team` Pflicht (`open` wird beim Start abgelehnt). Siehe [ISOLATION-MODES.md](ISOLATION-MODES.md). Uniklinik-Checkliste: [deployment/UNIKLINIK.md](deployment/UNIKLINIK.md).

## Session (httpOnly Cookie)

Der OIDC-Callback tauscht den Authorization Code serverseitig und setzt das Cookie `bra_access_token` (httpOnly, SameSite=Lax, Secure außerhalb von Dev). Die SPA speichert **keine** Access Tokens in `localStorage`. Logout: `POST /api/v1/auth/logout` gibt `{ "idp_logout_url": "..." }` zurück; die SPA leitet den Browser zum IdP `end_session_endpoint` (RP-initiated Logout) oder nach `/login`.

`OIDC_REDIRECT_URI` und `FRONTEND_BASE_URL` müssen **same-origin** zur SPA sein (Reverse-Proxy). Sonst speichert der Browser das Cookie nicht für die UI.

`OIDC_REDIRECT_URI` und `FRONTEND_BASE_URL` müssen **same-origin** zur SPA sein (Reverse-Proxy). Sonst speichert der Browser das Cookie nicht für die UI.

| Umgebung | Beispiel |
|----------|----------|
| Produktion | `OIDC_REDIRECT_URI=https://bra.uniklinik.example/api/v1/auth/callback` · `FRONTEND_BASE_URL=https://bra.uniklinik.example` |
| Lokales Vite | `OIDC_REDIRECT_URI=http://localhost:5173/api/v1/auth/callback` · `FRONTEND_BASE_URL=http://localhost:5173` (Vite-Proxy) |

## Unterstützte Provider

### 1. Keycloak (empfohlen für Institutionen)
Selbst gehostet, volle Kontrolle, GA4GH Passport Support.

```bash
docker run -p 8080:8080 \
  -e KEYCLOAK_ADMIN=admin \
  -e KEYCLOAK_ADMIN_PASSWORD=admin \
  quay.io/keycloak/keycloak:latest start-dev
```

Dann:
1. Realm erstellen: bioresearch
2. Client erstellen: bioresearch-assistant
3. Client Secret kopieren
4. In .env eintragen:
   ```
   OIDC_ISSUER=http://localhost:8080/realms/bioresearch
   OIDC_CLIENT_ID=bioresearch-assistant
   OIDC_CLIENT_SECRET=dein-secret
   OIDC_REDIRECT_URI=http://localhost:5173/api/v1/auth/callback
   FRONTEND_BASE_URL=http://localhost:5173
   ```

### 2. ELIXIR AAI (für Forschungsinstitute)
ELIXIR ist die europäische Forschungsinfrastruktur.
GA4GH Passport nativ unterstützt.

1. Account auf https://aai.elixir-europe.org
2. Service registrieren
3. In .env:
   ```
   OIDC_ISSUER=https://login.elixir-czech.org/oidc
   OIDC_CLIENT_ID=dein-client-id
   OIDC_CLIENT_SECRET=dein-secret
   OIDC_REDIRECT_URI=https://deine-app/api/v1/auth/callback
   FRONTEND_BASE_URL=https://deine-app
   ```

### 3. Google (nicht für Uniklinik-Produktion)

US-IdP (Drittland). Nur Evaluation. Primärlogin in der UI ist institutionelles OIDC / Entra ID.
1. https://console.cloud.google.com
2. OAuth2 Client erstellen
3. In .env:
   ```
   OIDC_ISSUER=https://accounts.google.com
   OIDC_CLIENT_ID=xxx.apps.googleusercontent.com
   OIDC_CLIENT_SECRET=dein-secret
   OIDC_REDIRECT_URI=http://localhost:5173/api/v1/auth/callback
   FRONTEND_BASE_URL=http://localhost:5173
   ```

## De-Pseudonymisierung — Zugriffskontrolle

Wer darf De-Pseudonymisierung durchführen, wird über **DEPSEUDO_ACCESS** gesteuert:

| Wert   | Bedeutung |
|--------|-----------|
| `owner` | Nur der User, der pseudonymisiert hat (Standard) |
| `team`  | Alle Mitglieder desselben Teams |
| `admin` | Nur Nutzer mit Rolle `admin` |

Beispiel in `.env`:
```bash
DEPSEUDO_ACCESS=owner   # Standard
# DEPSEUDO_ACCESS=team
# DEPSEUDO_ACCESS=admin
```

Jeder De-Pseudonymisierungs-Zugriff wird im Audit Log protokolliert (operation_type=DEPSEUDONYMIZE).

## Dev-Modus (kein Auth)

Ohne `OIDC_ISSUER` + `OIDC_CLIENT_ID` und mit explizitem `DEPLOYMENT=local|development|test` gibt es einen Dev-User. **In Produktion startet der Prozess dann nicht** (`assert_runtime_hardened`). Leeres `DEPLOYMENT` gilt als Produktion (fail-closed).

## GA4GH Passport Visas

BRA **consumes** `ga4gh_passport_v1` / `ga4gh_visa_v1` from the JWKS-verified OIDC ID token **and verifies nested visa JWTs** only from trusted issuers: `OIDC_ISSUER`, the Ferrum broker and `GA4GH_VISA_ISSUERS`. A visa from any other `iss` is dropped before keys are fetched; `iss` is verified, and broker visas need the broker key. It does **not** issue Passports. `AffiliationAndRole` dicts may set team isolation. Passport-gated **bytes** remain Ferrum’s job: BRA forwards the caller's token; `FERRUM_BEARER_TOKEN` is used only where BRA runs without sign-in. When `SERVICE_REGISTRY_URL` is set, DRS and WES bases come from that registry. An empty `SERVICE_REGISTRY_HOST_ALLOWLIST` does not restrict ordinary hosts and is unsafe for a public deployment. Loopback, link-local, and cloud metadata addresses stay blocked unless that host is listed. See [DECISIONS.md](../DECISIONS.md).

Not executed: a live registry, a Keycloak login, or a broker login.

Claim types (visa JWT signature verified; dataset grants still enforced on DRS/WES by Ferrum):

- ResearcherStatus — researcher assertion from the broker
- AffiliationAndRole — institutional affiliation (team isolation)
- ControlledAccessGrants — dataset grants — **enforced on DRS/WES by Ferrum**, not by BRA

---

## Beispiel: Microsoft Entra ID (typische Universitätsklinik)

Viele deutsche Universitätskliniken nutzen **Microsoft Entra ID (Azure AD)** als Identity Provider.

### Integration mit Azure AD / Microsoft Entra ID

1. **Im Azure Portal:**
   portal.azure.com → Azure Active Directory → App-Registrierungen → Neue Registrierung

   - **Name:** BioResearch Assistant
   - **Unterstützte Kontotypen:** „Nur Konten in diesem Organisationsverzeichnis“
   - **Umleitungs-URI:** `https://bra.institute.example/api/v1/auth/callback`

2. **Nach der Registrierung:**
   - Application (client) ID kopieren → `OIDC_CLIENT_ID`
   - Zertifikate & Geheimnisse → Neuer geheimer Clientschlüssel → Wert kopieren → `OIDC_CLIENT_SECRET`

3. **OIDC Issuer:**
   `OIDC_ISSUER=https://login.microsoftonline.com/{TENANT-ID}/v2.0`
   Tenant ID: Azure AD → Übersicht → Mandanten-ID

4. **In .env eintragen:**
   ```
   OIDC_ISSUER=https://login.microsoftonline.com/TENANT-ID/v2.0
   OIDC_CLIENT_ID=APPLICATION-ID
   OIDC_CLIENT_SECRET=CLIENT-SECRET
   OIDC_REDIRECT_URI=https://bra.institute.example/api/v1/auth/callback
   FRONTEND_BASE_URL=https://bra.institute.example
   MICROSOFT_TENANT_ID=TENANT-ID
   OIDC_PROFILE=entra
   ```

   Entra stellt **keine** GA4GH Passports aus. BRA mappt `groups` und `tid` für Team-Isolation und fordert **kein** `ga4gh_passport_v1` am Login. Passport-Visas kommen nur, wenn ein Broker (ga4gh-infra / LS Login) vorgeschaltet ist.

5. **API-Berechtigungen:**
   Azure AD → App-Registrierungen → BioResearch Assistant → API-Berechtigungen → Berechtigung hinzufügen → Microsoft Graph → openid, email, profile

### Andere häufige IdP-Muster (keine Kundenliste)

| Muster | Typischer Provider | Konfiguration |
|--------|--------------------|---------------|
| Entra-first Klinik | Azure AD / Entra ID | Wie oben |
| DFN-AAI / Shibboleth | Shibboleth + OIDC-Brücke | [DFN-AAI Anleitung](deployment/DFN-CLOUD.md#authentifizierung-mit-dfn-aai) |
| Forschungsverbund | ELIXIR AAI / LS Login | [ELIXIR Anleitung](#2-elixir-aai-für-forschungsinstitute) |

Diese Tabellenzeilen sind **technische Muster**, keine Referenzkunden und keine Aussage, dass eine genannte Institution BRA einsetzt.

### Shibboleth (ältere Institutionen)

Manche Institutionen nutzen noch Shibboleth. Lösung: **Keycloak als OIDC-Brücke** vor Shibboleth:

```
[Browser] → [BioResearch] → [Keycloak] → [Shibboleth] → [LDAP]
```

Keycloak kann als SAML-zu-OIDC Bridge fungieren.
Anleitung: [AUTH-SHIBBOLETH-BRIDGE.md](AUTH-SHIBBOLETH-BRIDGE.md)

### GA4GH Passports an Unikliniken

Für kontrollierte Datensätze (z. B. EGA) stellt der **AAI-Broker** (ga4gh-infra oder ELIXIR) die Visas aus. BRA prüft die ID-Token-Signatur **und** die nested Visa-JWTs. Die **Durchsetzung auf Bytes** (DRS/WES) liegt bei Ferrum, wenn BRA als Client (`FERRUM_DRS_URL` / `FERRUM_WES_URL`) den Bearer weiterreicht.

## IdP-Profil (`OIDC_PROFILE`)

Operator-Claims-Map: `auto` (Default, aus `OIDC_ISSUER`) | `keycloak` | `entra` | `ls-login` | `broker`. Dateien unter `backend/app/idp_profiles/`. BRA **stellt keine Passports aus** (`issues_passports: false` in `GET /api/v1/auth/status`).

| Profil | Typischer Issuer | Login-Scope | Groups-Claim |
|--------|------------------|-------------|--------------|
| keycloak | `.../realms/...` | inkl. `ga4gh_passport_v1` | `groups` |
| entra | `login.microsoftonline.com` | `openid email profile` (kein Passport) | `groups` |
| ls-login | ELIXIR / Life Science Login | inkl. `ga4gh_passport_v1` | `eduperson_entitlement` |
| broker | ga4gh-infra AAI | inkl. `ga4gh_passport_v1` | `groups` |

### What this tree executed

Unit tests, not a live login:

- `OIDC_PROFILE=keycloak` and `broker` are claims maps in `backend/app/idp_profiles/*.toml`. Keycloak and the broker request `openid email profile ga4gh_passport_v1`. Isolation reads the `groups` claim (`groups_claim = "groups"`), not `realm_access.roles`.
- `extract_roles` also reads `realm_access.roles` for admin role checks. That is covered by `test_extract_roles_from_keycloak_realm_access`.
- Issuer detection: an issuer containing `/realms/` selects the keycloak profile; `http://127.0.0.1:8180` selects broker. Covered by `test_detect_profile_ls_login_and_broker`.

Not executed: a Keycloak login, a broker login, or a token from either issuer.

SAML nur über Keycloak als Brücke — Compose-Beispiel: [docker-compose.keycloak-saml.yml](../docker-compose.keycloak-saml.yml), Anleitung: [AUTH-SHIBBOLETH-BRIDGE.md](AUTH-SHIBBOLETH-BRIDGE.md).
