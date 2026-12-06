/** Shown when this process is the slim demo, not a local install. */

export function DemoInstallNote({ compact = false }: { compact?: boolean }) {
  return (
    <div className="rounded-lg border border-sky-200 bg-sky-50 p-3 text-sm text-sky-950">
      {compact ? (
        <p>
          Demo zum Ausprobieren. Fragen gehen an die konfigurierte API, hier Groq.
          Eine lokale Installation behält das Modell, die Embeddings und BLAST auf
          dem eigenen Rechner. Workflows dieser Demo laufen über Ferrum.
        </p>
      ) : (
        <>
          <p className="font-medium">In der lokalen Installation</p>
          <p className="mt-1">
            Phenopackets und Nextflow gehören zur vollständigen Installation und
            laufen dort auf dem eigenen Rechner. Diese Demo führt ein synthetisches
            BLAST gegen eine kurze Sequenz über die Allowlist aus. nt und nr bleiben
            bei Ihnen. Literatur, Stichwort-Fragen, Zusammenfassungen und
            Pseudonymisierung per Muster können Sie hier testen. Das Sprachmodell
            der Demo ist Groq. Fragen verlassen diesen Rechner.
          </p>
        </>
      )}
    </div>
  );
}
