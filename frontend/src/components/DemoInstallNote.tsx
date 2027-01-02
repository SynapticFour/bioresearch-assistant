import { useHealth } from "@/hooks/useHealth";
import { parseOutsideProvider, whereQuestionsGo } from "@/lib/llmProvider";

/** Shown when this process is the slim demo, not a local install. */

export function DemoInstallNote({ compact = false }: { compact?: boolean }) {
  const { data } = useHealth();
  const questions = whereQuestionsGo(parseOutsideProvider(data));
  return (
    <div className="rounded-lg border border-sky-200 bg-sky-50 p-3 text-sm text-sky-950">
      {compact ? (
        <p>
          Demo zum Ausprobieren. {questions} Eine lokale Installation behält das
          Modell, die Embeddings und BLAST auf dem eigenen Rechner. Workflows
          dieser Demo laufen über Ferrum.
        </p>
      ) : (
        <>
          <p className="font-medium">Nextflow ist in dieser Fassung nicht dabei</p>
          <p className="mt-1">
            Nextflow gehört zur vollständigen Installation und läuft dort auf dem
            eigenen Rechner. Diese Demo führt BLAST gegen eine DRS-Sequenz über die
            Allowlist aus. Phenopackets können Sie hier anlegen. Literatur,
            Stichwort-Fragen, Zusammenfassungen und Pseudonymisierung per Muster
            können Sie hier testen. {questions}
          </p>
        </>
      )}
    </div>
  );
}
