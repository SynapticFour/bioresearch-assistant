/** Who receives the questions, from the health answer. Null: they stay on this machine. */
export function parseOutsideProvider(data: unknown): string | null | undefined {
  const llm = (data as { llm?: { outside_provider?: unknown } } | null | undefined)?.llm;
  if (!llm || typeof llm !== "object") return undefined;
  if (typeof llm.outside_provider === "string" && llm.outside_provider) {
    return llm.outside_provider;
  }
  return llm.outside_provider === null ? null : undefined;
}

/** One sentence about where questions go. Empty while the answer is not known. */
export function whereQuestionsGo(provider: string | null | undefined): string {
  if (provider === undefined) return "";
  if (provider === null) return "Fragen bleiben auf diesem Rechner.";
  if (provider === "other") return "Fragen gehen an einen anderen Rechner.";
  return `Fragen gehen an ${provider}.`;
}
