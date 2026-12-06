import { useQuery } from "@tanstack/react-query";
import { health } from "@/api/endpoints";

export interface FeatureFlags {
  embeddings: boolean;
  semantic_search: boolean;
  llm_summaries: boolean;
  spacy_ner: boolean;
  blast: boolean;
  blastScope: "allowlist" | "local" | "off";
  nextflow: boolean;
  phenopackets: boolean;
}

const DEFAULT_FEATURES: FeatureFlags = {
  embeddings: false,
  semantic_search: false,
  llm_summaries: false,
  spacy_ner: false,
  blast: false,
  blastScope: "off",
  nextflow: false,
  phenopackets: true,
};

export function useFeatureFlags(): FeatureFlags {
  const { data } = useQuery({
    queryKey: ["health"],
    queryFn: () => health.check(),
  });
  const raw = (data as { features?: Record<string, unknown> } | undefined)?.features;
  if (raw && typeof raw === "object") {
    const scope = raw.blast_scope;
    return {
      embeddings: Boolean(raw.embeddings),
      semantic_search: Boolean(raw.semantic_search),
      llm_summaries: Boolean(raw.llm_summaries),
      spacy_ner: Boolean(raw.spacy_ner),
      blast: Boolean(raw.blast),
      blastScope: scope === "allowlist" || scope === "local" || scope === "off" ? scope : "local",
      nextflow: Boolean(raw.nextflow),
      phenopackets: raw.phenopackets !== false,
    };
  }
  return DEFAULT_FEATURES;
}
