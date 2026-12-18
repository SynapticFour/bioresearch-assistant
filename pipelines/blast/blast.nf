/*
 * BLAST search for BRA, run by Ferrum's WES (profile `compute`, FERRUM_WES_EXECUTOR=local).
 *
 * BRA submits:   workflow_url file:///opt/bra/workflows/blast.nf, workflow_type NFL,
 *                workflow_attachment query.fasta, workflow_params below.
 * Output:        results.xml (BLAST XML, outfmt 5) in the run directory.
 *
 * Every parameter is checked here, not only in BRA: anyone who may use WES can submit
 * this workflow with their own parameters, and they end up in a shell command.
 * Databases are looked up in $BLASTDB (the BLAST database volume).
 */

params.query    = 'query.fasta'
params.database = 'nt'
params.program  = 'blastn'
params.evalue   = 0.001
params.max_hits = 10

def allowedPrograms = ['blastn', 'blastp', 'blastx', 'tblastn', 'tblastx']
if (!(params.program in allowedPrograms)) {
    error "program must be one of ${allowedPrograms}"
}
if (!(params.database ==~ /[A-Za-z0-9][A-Za-z0-9_.-]{0,63}/)) {
    error "database must be a database name (letters, digits, . _ -)"
}
if (!(params.query ==~ /[A-Za-z0-9][A-Za-z0-9_.-]{0,127}/)) {
    error "query must be the file name of an attachment"
}
def evalue = params.evalue as Double
def maxHits = params.max_hits as Integer
if (evalue <= 0 || maxHits < 1 || maxHits > 5000) {
    error "evalue must be > 0 and max_hits between 1 and 5000"
}

process blast {
    publishDir "${launchDir}", mode: 'copy'

    input:
    path query

    output:
    path 'results.xml'

    script:
    """
    ${params.program} -query ${query} -db ${params.database} \\
        -out results.xml -outfmt 5 \\
        -max_target_seqs ${maxHits} -evalue ${evalue}
    """
}

workflow {
    blast(file("${launchDir}/${params.query}", checkIfExists: true))
}
