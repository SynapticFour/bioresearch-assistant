import type { ReactNode } from "react";
import { useTranslation } from "@/hooks/useTranslation";
import { AI_NOTICE } from "@/lib/aiMark";

/**
 * Wraps text a language model wrote: a visible notice for people and
 * `data-ai-generated` for machines (AI Act Art. 50).
 */
export function AiText({ children }: { children: ReactNode }) {
  const { language } = useTranslation();
  return (
    <div data-ai-generated="true">
      {children}
      <p className="mt-2 text-xs text-slate-600">{AI_NOTICE[language]}</p>
    </div>
  );
}
