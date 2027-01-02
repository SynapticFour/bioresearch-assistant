# Compliance & Regulatory Framework

## BioResearch Assistant — Synaptic Four

### Stand: August 2026 | Version: 0.2.0

> **Wichtiger Hinweis (kein Rechtsrat):**
> Dieses Dokument beschreibt technische und organisatorische Maßnahmen,
> die den datenschutzfreundlichen Einsatz des BioResearch Assistant
> unterstützen sollen. Es stellt **keine verbindliche Aussage zur
> Rechtskonformität** eines konkreten Einsatzes dar und ersetzt keine
> individuelle rechtliche Beratung. Ob eine Verarbeitung „DSGVO-konform“
> ist, hängt von Nutzungskontext, Verantwortlichen, Verträgen und
> weiteren Umständen ab.
>
> Zusätzlich: Diese Software ist in dieser Dokumentation als
> Forschungs-/Datenplattform beschrieben und nicht als automatisch
> zertifiziertes Medizinprodukt deklariert. Eine etwaige regulatorische
> Einordnung ist durch die verantwortliche Organisation gesondert zu prüfen.

---

## Übersicht

BioResearch Assistant wurde von Grund auf für den Einsatz in regulierten Umgebungen entwickelt. Diese Dokumentation beschreibt die Konformität mit relevanten Standards, Gesetzen und Frameworks.

---

## 1. DSGVO / GDPR – Technische Unterstützung

### 1.1 Rechtsgrundlagen (Art. 6, 9 DSGVO)

Gesundheits- und Genomdaten sind besondere Kategorien (Art. 9 DSGVO).
BioResearch Assistant kann in Szenarien eingesetzt werden, in denen sich
Verantwortliche auf folgende Rechtsgrundlagen stützen **möchten**:

| Szenario | Rechtsgrundlage |
|----------|----------------|
| Klinische Forschung | Art. 9 Abs. 2 lit. j DSGVO + §27 BDSG |
| Einwilligung | Art. 6 Abs. 1 lit. a + Art. 9 Abs. 2 lit. a |

### 1.2 Pseudonymisierung (Art. 4 Nr. 5 DSGVO)

Technisch umgesetzt sind u. a.:

- Presidio-basierte PII-Erkennung
- Verschlüsselte Mapping-Speicherung (AES-256)
- Vollständiges Audit Log aller Operationen
- De-Pseudonymisierung nur mit expliziter Berechtigung
- Deutsche Sondermuster: Patienten-IDs, LANR, Daten

Rechtshinweis: Pseudonymisierte Daten gelten gemäß DSK-Richtlinien (Sept. 2025) als personenbezogen für den Empfänger — auch bei Drittlandübertragungen.

### 1.3 Drittlandtransfers (Art. 44-49 DSGVO)

⚠️ WICHTIG für Anthropic Claude API:

Die KI-Zusammenfassung via Anthropic API überträgt Daten in die USA (Drittland).

Empfehlung für produktiven Einsatz (unverbindlich, ohne Gewähr):

- Option A: Ollama (lokal) verwenden → kein Transfer
- Option B: Nur pseudonymisierte Abstracts senden
- Option C: EU-SCCs mit Anthropic abschließen

BioResearch Assistant zeigt in der UI einen Hinweis wenn Anthropic API aktiv ist.

### 1.4 Auftragsverarbeitung (Art. 28 DSGVO)

Wenn BioResearch Assistant für Dritte betrieben wird, **kann** ein
Auftragsverarbeitungsvertrag (AVV / DPA) erforderlich sein. Ob dies im
Einzelfall zutrifft, hängt von Rollenverteilung und Einsatzszenario ab.
Ein Vertragstext liegt **nicht** in diesem öffentlichen Repository
(es gibt kein `docs/AVV-TEMPLATE.md`). Anfrage: **contact@synapticfour.com**.
Das ersetzt keine anwaltliche Prüfung.

### 1.5 Verzeichnis der Verarbeitungstätigkeiten

BioResearch Assistant verarbeitet:

| Datenkategorie | Zweck | Speicherort |
|----------------|-------|-------------|
| Paper-Abstracts | Literaturrecherche | Lokal (PostgreSQL) |
| Phenopackets | Phänotypdaten für die Forschung | Lokal (PostgreSQL) |
| Pseudonym-Mappings | DSGVO-Compliance | Lokal (verschlüsselt) |
| Audit Logs | Nachvollziehbarkeit | Lokal (PostgreSQL) |
| Embeddings | Semantische Suche | Lokal (pgvector) |

### 1.6 Betroffenenrechte (Art. 15-22 DSGVO)

| Recht | Technische Unterstützung | Beispiel |
|-------|--------------------------|----------|
| Auskunft (Art. 15) | Exportfunktionen, Audit-Logs | Audit Log Export |
| Löschung (Art. 17) | Delete-Endpunkte | DELETE /… APIs |
| Portabilität (Art. 20) | Exportfunktionen | FAIR Export (JSON/ZIP) |
| Widerspruch (Art. 21) | Datenisolation, Filter | User/Team Isolation |

### 1.7 Kennzeichnung von KI-Text (KI-Verordnung, Art. 50)

**Zweck:** BioResearch Assistant hilft Forschenden, Literatur zu suchen, zusammenzufassen und
Fragen an die eigene Sammlung zu stellen. Er ist nicht für Diagnose, Behandlung oder klinische
Entscheidungen bestimmt.

| Ausgabe | Sichtbar auf der Seite | Maschinenlesbar |
|---------|------------------------|-----------------|
| Antwort der Bibliothek | „KI-erzeugt. Bitte an den Quellen prüfen.“ | `ai_generated` in `/library/rag` |
| Zusammenfassung eines Papers | wie oben | `ai_generated` in `/library/summarize`, `summary_ai_generated` am Paper |
| Vorschläge im Notizbuch | wie oben | `ai_generated_fields` am Notizbuch |
| Antwort von Locus | keine eigene Seite | `ai_generated` in `/locus/rag` |
| CSV der Literatursuche | Spalte „Summary (AI-generated)“ | Spaltenname |

Die Seite setzt zusätzlich `data-ai-generated="true"` am Text. Kopiert jemand den Text in ein
anderes Dokument oder in den Inhalt eines Notizbuchs, geht die Kennzeichnung verloren. Ob diese
Maßnahmen im Einzelfall genügen, ist rechtlich zu prüfen.

---

## 2. Deutsches Recht

### 2.1 BDSG (Bundesdatenschutzgesetz)

§27 BDSG erlaubt Verarbeitung besonderer Kategorien für wissenschaftliche Forschung ohne Einwilligung wenn:

- Forschungszweck nicht anders erreichbar
- Schutzmaßnahmen implementiert (✅ Pseudonymisierung)
- Daten so früh wie möglich anonymisiert

### 2.2 §393 SGB V (Cloud-Verarbeitung)

Seit Juli 2024 gilt für Cloud-Verarbeitung von GKV-Sozialdaten:

- BSI C5 Type 2 Zertifizierung erforderlich
- Nur EU/EWR Rechenzentren

Status BioResearch Assistant:

- ✅ On-premise Installation: §393 SGB V nicht anwendbar
- ⚠️ Cloud-Deployment: BSI C5 Zertifizierung des Cloud-Anbieters prüfen (DFN-Cloud ✅, OTC ✅, Azure DE ✅)

### 2.3 Landesdatenschutzgesetze

Deutschland hat 16 Landesdatenschutzgesetze. On-premise Installation ermöglicht Betrieb unter dem jeweiligen Landesrecht. Empfehlung: Lokalen Datenschutzbeauftragten konsultieren.

### 2.4 GDNG (Gesundheitsdatennutzungsgesetz)

Seit Januar 2025 in Kraft. Ermöglicht erleichterte Nutzung von Gesundheitsdaten für Forschung. BioResearch Assistant unterstützt GDNG-konforme Pseudonymisierung und Audit-Trails.

---

## 3. GAIA-X – Architektonische Ausrichtung

### 3.1 Architektur-Alignment („Level 0“)

Die Architektur des BioResearch Assistant orientiert sich an
GAIA‑X‑Prinzipien. Eine **formale GAIA‑X Zertifizierung liegt nicht vor**.

- Transparenz: Self-Description API (/api/v1/gaia-x)
- Datenschutz: Pseudonymisierung, Audit-Logs, On‑Premise‑Option
- Sicherheit: Maßnahmen entlang OWASP Top 10, Verschlüsselung
- Interoperabilität: GA4GH Standards, REST API
- Portabilität: FAIR Export, Standard-Formate

### 3.2 Perspektive „Label Level 1“

Für ein GAIA‑X‑Label sind zusätzliche organisatorische und rechtliche
Schritte nötig. Mögliche nächste Schritte (aus Sicht der Betreiber):

1. GAIA-X Wizard verwenden (wizard.lab.gaia-x.eu)
2. Verifiable Credential erstellen (VC-JWT)
3. Bei GAIA-X Clearing House einreichen

### 3.3 Ausgewählte GAIA-X Anforderungen (technische Sicht)

| Kriterium | Technische Maßnahmen (Beispiele) |
|-----------|----------------------------------|
| P1 Governance | Versionierung, Changelog, Lizenz (Apache-2.0) |
| P2 Datenschutz | Pseudonymisierung, Audit, On‑Premise‑Option |
| P3 Sicherheit | Verschlüsselung, AuthN/Z, OWASP-orientiertes Review |
| P4 Portabilität | Docker, Standardprotokolle, FAIR Export |
| P5 Transparenz | Self‑Description API, offene Schnittstellen |
| P6 Nachhaltigkeit | Nicht bewertet, kundenspezifisch |

---

## 4. GA4GH Standards

### 4.1 Implementierte Standards

| Standard | Version | Status |
|----------|---------|--------|
| WES (Workflow Execution Service) | v1.1 | ✅ |
| DRS (Data Repository Service) | v1.4 | ✅ |
| Phenopackets | v2.0 | ✅ |
| GA4GH Passports (AAI) | v1.0 | ID-token JWKS + nested visa JWT verify; dataset bytes are Ferrum |

### 4.2 Framework for Responsible Sharing

GA4GH Framework Prinzipien — Umsetzung:

- Respect Persons: Pseudonymisierung, Betroffenenrechte
- Solidarity: FAIR Datenexport, Interoperabilität
- Fairness: Open Source (Apache-2.0)
- Respect for Privacy: On-premise, lokale KI
- Reciprocity: GA4GH Standards implementiert
- Risk/Benefit: Audit Logs, Zugriffskontrollen

### 4.3 Data Use Ontology (DUO)

Empfehlung: DUO-Codes in FAIR Export und Phenopackets integrieren:

- DUO:0000007 disease specific research
- DUO:0000042 general research use
- DUO:0000011 population origins or ancestry research

---

## 5. Internationale Standards

### 5.1 FAIR Prinzipien

| Prinzip | Status | Umsetzung |
|---------|--------|-----------|
| Findable | ✅ | DOI via Zenodo, DataCite |
| Accessible | ✅ | REST API, DRS |
| Interoperable | ✅ | GA4GH, JSON-LD, Dublin Core |
| Reusable | ✅ | Lizenzen, DMP, Metadaten |

### 5.2 ISO/IEC 27001 (Informationssicherheit)

Ausgewählte Kontrollen werden technisch unterstützt, eine formale
ISO‑27001‑Zertifizierung liegt **nicht** vor:

- A.8 Asset Management: Audit Logs ✅
- A.9 Access Control: User Isolation ✅
- A.10 Kryptographie: AES-256, HTTPS ✅
- A.12 Betriebssicherheit: Docker, Backups ✅
- A.14 Systementwicklung: OWASP Review ✅
- A.16 Incident Management: Error Logging ✅
- A.18 Compliance: technical controls that can support a GDPR/GA4GH programme — **not** a certificate

### 5.3 HIPAA (USA)

Für US-Kunden können folgende Funktionen beim Erreichen
von HIPAA-Anforderungen unterstützen:

- PHI Pseudonymisierung ✅
- Audit Logs ✅
- Verschlüsselung at rest und in transit ✅
- Zugriffskontrolle ✅

Hinweis: Eine vollständige HIPAA‑Compliance erfordert zusätzliche
vertragliche, organisatorische und technische Maßnahmen (z. B. BAA)
und kann nicht allein durch die Software gewährleistet werden.

### 5.4 ICH GCP E6(R3) (Klinische Studien)

Für klinische Forschung:

- Audit Trail ✅
- Datensicherheit ✅
- Pseudonymisierung ✅
- FAIR Export für eCRF-Kompatibilität ✅

---

## 6. Technische Sicherheitsmaßnahmen

### 6.1 Verschlüsselung

| Bereich | Methode | Standard |
|---------|---------|----------|
| Daten in Ruhe | AES-256-GCM (Pseudonym-Mappings) | NIST SP 800-38D |
| Daten in Transit | TLS 1.2+ | BSI TR-02102 |
| Passwörter | secrets.token_urlsafe(64) | OWASP |
| Pseudonym-Mappings | AES-256 | NIST |

### 6.2 Zugriffskontrolle

- OIDC/JWT Authentifizierung
- Rollenbasierte Isolation (User/Team/Open)
- Rate Limiting (slowapi)
- Security Headers (OWASP)

### 6.3 Audit

- Vollständiges Audit Log aller Pseudonymisierungen
- De-Pseudonymisierungen protokolliert
- FAIR Export Aktionen protokolliert
- Log-Retention: konfigurierbar

### 6.4 Encryption at Rest (Art. 32 DSGVO — Betreiberpflicht)

**Option C: Cloud-Provider Encryption**

AWS EBS, Azure Managed Disks, OTC EVS bieten transparente Disk-Verschlüsselung. Bei BSI C5-zertifizierten Anbietern standardmäßig aktiv.

**Konsequenz ohne Encryption at Rest**

Bei einem Datenleck ohne Verschlüsselung:

- Meldepflicht an Aufsichtsbehörde (Art. 33)
- Meldepflicht an Betroffene (Art. 34)
- Bußgeldrisiko bis 4% des Jahresumsatzes
- Mit Verschlüsselung: Art. 34 Meldung an Betroffene entfällt in der Regel

**Empfehlung Synaptic Four:** Installation Guide um Encryption at Rest Sektion erweitern. Kunden auf diese Pflicht explizit hinweisen.

---

## 7. Empfehlungen für Produktionsbetrieb

### 7.1 Vor dem Go-Live (Checkliste für Betreiber:innen)

Die folgende Liste bietet eine technische Orientierung und ersetzt keine
individuelle Beratung:

- ☐ Datenschutz-Folgenabschätzung (DSFA/DPIA) gemäß Art. 35 DSGVO prüfen und ggf. durchführen
- ☐ Rollenklärung: Verantwortlicher / Auftragsverarbeiter / ggf. gemeinsame Verantwortlichkeit
- ☐ Vertragslage prüfen (z. B. AVV/BAA mit Hosting‑Provider und ggf. Synaptic Four)
- ☐ Lokalen Datenschutzbeauftragten und Informationssicherheitsbeauftragten einbinden
- ☐ Verzeichnis der Verarbeitungstätigkeiten (VVT) aktualisieren
- ☐ OIDC Provider konfigurieren (kein Dev‑Mode in Produktion)
- ☐ CORS_ORIGINS auf notwendige Domains einschränken
- ☐ Verschlüsselung at rest (Datenbank/Volumes) und Backups implementieren
- ☐ Monitoring und Incident‑Prozess (z. B. Log‑Überwachung, Alarmierung) etablieren

### 7.2 KI-Konfiguration

| Modus | Datenschutz | Empfehlung |
|-------|-------------|------------|
| Ollama (lokal) | ✅ Optimal | Für Gesundheitsdaten |
| Anthropic API | ⚠️ USA-Transfer | Nur pseudonymisierte Daten |
| Kein KI | ✅ Optimal | Maximale Kontrolle |

### 7.3 Cloud vs. On-Premise

| Deployment | §393 SGB V | DSGVO | Empfehlung |
|------------|------------|-------|------------|
| On-premise | ✅ | ✅ | Kliniken |
| DFN-Cloud | ✅ | ✅ | Unis |
| OTC (Telekom) | ✅ | ✅ | Unternehmen |
| Azure DE | ✅ | ✅ | Enterprise |
| US-Cloud | ❌ | ⚠️ | Nicht empfohlen |

---

## 8. Roadmap Compliance

BRA ist **nicht** ISO-27001-, BSI-C5- oder GAIA-X-zertifiziert. Es gibt **keinen** öffentlichen Zertifizierungszeitplan in diesem Repository. DPA/AVV on request via contact@synapticfour.com (kein Template in diesem Repo).

---

## 12. NIS2 Direktive / NIS2UmsuCG

### Status Deutschland

Das NIS2-Umsetzungsgesetz (NIS2UmsuCG) ist am 6. Dezember 2025 in Kraft getreten — ohne Übergangsfrist. Betroffene Unternehmen mussten sich bis 6. März 2026 beim BSI registrieren.

### Gilt NIS2 für eure Kunden?

| Kundentyp | NIS2 betroffen? | Begründung |
|-----------|-----------------|------------|
| Universitätskliniken (Gesundheitssektor, Größe) | oft ja | Sektor + Schwellen |
| Große Pharma/CROs (>50 MA) | oft ja | Gesundheitssektor |
| Universitäten/Forschungsgruppen | oft nein | Bildungseinrichtungen häufig ausgenommen — selbst prüfen |
| Kleine CROs (<50 MA, <10M€) | oft nein | Unter Größenschwelle |
| Nationale Forschungsinfrastrukturen | prüfen | Abhängig von Einordnung |

### Gilt NIS2 für Synaptic Four?

Aktuell (Startup-Phase): Wahrscheinlich nein — unter der Größenschwelle (50 MA / 10M€). Bei Wachstum: Prüfung erforderlich.

### Was NIS2-Kunden von Software erwarten

Kunden die selbst unter NIS2 fallen, werden von ihren Softwarelieferanten (Supply Chain Security) verlangen:

- Vulnerability Disclosure Policy ✅
- Patch-Management Prozess ✅
- Security Incident Response ✅
- SBOM (Software Bill of Materials) ✅

BioResearch Assistant erfüllt diese Anforderungen bereits weitgehend.

### NIS2 und Zertifizierungen

ISO 27001 kann einen Teil der NIS2-Anforderungen abdecken. **BRA ist nicht ISO-27001-zertifiziert.** Es gibt keinen öffentlichen Zertifizierungsfahrplan.

### Was die Software technisch bereitstellt

Für Betreiber, die selbst unter NIS2 fallen, sind u. a. relevant:

- Vulnerability Disclosure Policy
- Patch-Prozess und Security Incident Response (siehe SECURITY.md)
- Security Headers
- SBOM (Software Bill of Materials)
- On-premise-Deployment und Audit-Log

Das ist **keine** Zusicherung, dass ein Einsatz NIS2 erfüllt — die formale Verantwortung liegt beim Betreiber. Es ist auch **kein** Vergleich mit namentlichen Alternativen.

---

## 9. Roadmap (produktbezogen, kein Zertifizierungsversprechen)

| Version | Status | Thema |
|---------|--------|-------|
| 1.1.0 | geplant | Hybrid Search, ELN Collaboration |
| 1.2.0 | geplant | DUO-Codes in Phenopackets |
| 2.0.0 | geplant | Crypt4GH-Anbindung |

Zertifizierungen (ISO 27001, GAIA-X, BSI C5) sind **nicht** Teil dieser öffentlichen Roadmap.

---

## 10. Kontakt & Verantwortlichkeit

**Verantwortlicher (Art. 4 Nr. 7 DSGVO):**
Synaptic Four
[Adresse]
contact@synapticfour.com

**Technisch-organisatorische Maßnahmen (TOM):**
Auf Anfrage: contact@synapticfour.com

**Sicherheitsmeldungen:**
contact@synapticfour.com
(PGP Key auf Anfrage)

---

*Dieses Dokument wird bei wesentlichen Änderungen der Rechtslage aktualisiert. Letzte Überprüfung: März 2026.*
*Kein Rechtsrat — für verbindliche Einschätzung deutschen IT-Anwalt konsultieren.*
