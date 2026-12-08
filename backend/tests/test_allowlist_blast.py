"""Synthetic allowlist BLAST: XML parse and the seeded query."""

from app.core.llm_choice import question_text_leaves_this_host, sovereignty_for
from app.services.allowlist_blast import SEEDED_QUERY, normalized_sequence, parse_blast_xml
from app.services.ferrum_passport import ferrum_bearer

XML = """
makeblastdb: done
<BlastOutput>
  <BlastOutput_program>blastn</BlastOutput_program>
  <BlastOutput_version>BLASTN 2.16.0</BlastOutput_version>
  <BlastOutput_db>/tmp/toy</BlastOutput_db>
  <BlastOutput_iterations>
    <Iteration>
      <Iteration_hits>
        <Hit>
          <Hit_id>synthetic-subject</Hit_id>
          <Hit_def>synthetic-subject</Hit_def>
          <Hit_len>32</Hit_len>
          <Hit_hsps>
            <Hsp>
              <Hsp_bit-score>59.0</Hsp_bit-score>
              <Hsp_evalue>1.2e-12</Hsp_evalue>
              <Hsp_identity>32</Hsp_identity>
              <Hsp_align-len>32</Hsp_align-len>
              <Hsp_query-from>1</Hsp_query-from>
              <Hsp_query-to>32</Hsp_query-to>
              <Hsp_hit-from>1</Hsp_hit-from>
              <Hsp_hit-to>32</Hsp_hit-to>
              <Hsp_qseq>ACGT</Hsp_qseq>
              <Hsp_hseq>ACGT</Hsp_hseq>
              <Hsp_midline>||||</Hsp_midline>
            </Hsp>
          </Hit_hsps>
        </Hit>
      </Iteration_hits>
    </Iteration>
  </BlastOutput_iterations>
</BlastOutput>
"""


def test_parse_ignores_text_before_the_xml() -> None:
    parsed = parse_blast_xml(XML, "run-1")
    assert parsed.statistics.program == "blastn"
    assert parsed.hits[0].hit_id == "synthetic-subject"
    assert parsed.hits[0].hsps[0].score == 59.0
    assert parsed.statistics.num_hits == 1


def test_seeded_query_strips_a_fasta_header() -> None:
    text = ">synthetic-query\n" + SEEDED_QUERY
    assert normalized_sequence(text) == SEEDED_QUERY


def test_remote_openai_compatible_is_partial() -> None:
    class Settings:
        openai_api_base = "https://api.groq.com/openai/v1"

    assert question_text_leaves_this_host(Settings(), "openai_compatible") is True
    assert sovereignty_for("openai_compatible", Settings()) == "partial"
    assert sovereignty_for("ollama", Settings()) == "full"


def test_static_bearer_does_not_call_the_broker(monkeypatch) -> None:
    class Settings:
        ferrum_bearer_token = "tok-static"
        session_cookie_name = "bra_access_token"

    monkeypatch.setattr(
        "app.services.ferrum_passport.get_settings",
        lambda: Settings(),
    )
    assert ferrum_bearer() == "tok-static"


def test_demo_password_is_not_a_bearer(monkeypatch) -> None:
    class Settings:
        ferrum_bearer_token = None
        session_cookie_name = "bra_access_token"

    monkeypatch.setattr(
        "app.services.ferrum_passport.get_settings",
        lambda: Settings(),
    )
    assert ferrum_bearer() is None
