import type { Language } from "../i18n";

/** Shown next to every text a language model wrote (AI Act Art. 50). */
export const AI_NOTICE: Record<Language, string> = {
  de: "KI-erzeugt. Bitte an den Quellen prüfen.",
  en: "AI-generated. Please check against the sources.",
};

/** Header row of the literature CSV. The abstract is from PubMed, the summary is not. */
export const PAPERS_CSV_HEADER =
  "PMID,Title,Authors,Year,Journal,Abstract,Summary (AI-generated)\n";
