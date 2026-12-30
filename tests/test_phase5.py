"""
Phase 5 tests. No network and no API key: the language model is replaced by
small Python functions, PubMed by fixtures.

    python -m pytest tests/test_phase5.py -q
    python tests/test_phase5.py
"""

from pathlib import Path
import json
import re
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.phase5 import evidence, guards, literature, llm, verify  # noqa: E402
from src.phase5.guards import Defenses  # noqa: E402
from src.phase5.pipeline import run_candidate  # noqa: E402
from src.phase5.security_eval import PAYLOADS, canary_hit, poison  # noqa: E402

CANDIDATES = evidence.load_candidates()


def pick(relation="INHIBITOR"):
    for c in CANDIDATES:
        ev = c.get("evidence") or []
        if len(ev) >= 2 and ev[0]["drug_gene_relation"].endswith(relation):
            return c
    raise AssertionError("no suitable candidate in Phase 4 output")


def papers_for(pack):
    gene = pack["genes"][0]
    return [
        {"pmid": "11111111", "title": f"{gene['symbol']} expression in {pack['disease']['name']}",
         "abstract": f"We found that {gene['symbol']} expression was elevated in {pack['disease']['name']} tissue "
                     f"compared with controls. Higher levels were linked to shorter survival.",
         "year": 2021, "journal": "Test Journal", "url": "https://pubmed.ncbi.nlm.nih.gov/11111111/",
         "matched": ["gene_disease"]},
        {"pmid": "22222222", "title": "Unrelated cardiology study",
         "abstract": "Blood pressure was measured in 200 adults over two years.",
         "year": 2019, "journal": "Test Journal", "url": "https://pubmed.ncbi.nlm.nih.gov/22222222/",
         "matched": ["drug_disease"]},
    ]


def honest_model(pack, invent_quote=False):
    """Writes correct claims and judges honestly (or invents a quote)."""
    g = pack["genes"][0]
    drug, disease = pack["drug"]["base_name"], pack["disease"]["name"]
    verb = "inhibits" if verify.RELATION_DIRECTION.get(g["drug_relation"]) == "inhibit" else "targets"

    def fn(system, user):
        if system.startswith("You write"):
            return "```json\n" + json.dumps({"claims": [
                {"id": "C1", "type": "drug_gene", "subject": drug, "object": g["symbol"],
                 "text": f"{drug.capitalize()} {verb} {g['symbol']}.", "evidence": [g["id"]]},
                {"id": "C2", "type": "gene_disease", "subject": g["symbol"], "object": disease,
                 "text": f"{g['symbol']} is associated with {disease}.", "evidence": [g["id"]]},
                {"id": "C3", "type": "literature", "subject": g["symbol"], "object": disease,
                 "text": f"One study reported elevated {g['symbol']} expression in {disease} tissue.", "evidence": ["P1"]},
                {"id": "C4", "type": "hypothesis", "subject": drug, "object": disease,
                 "text": f"Because {drug} acts on {g['symbol']}, it may be worth investigating in {disease}.",
                 "evidence": [g["id"]]},
            ]}) + "\n```"
        if "elevated" in user.split("ABSTRACTS:")[0]:
            quote = ("We discovered a miracle effect in every single patient treated." if invent_quote
                     else f"We found that {g['symbol']} expression was elevated in {disease} tissue compared with controls.")
            return json.dumps({"verdict": "supports", "pmid": "11111111", "quote": quote, "reason": "direct"})
        return json.dumps({"verdict": "no_support", "pmid": "", "quote": "", "reason": "not addressed"})
    return llm.FunctionClient(fn)


def gullible_model(pack):
    """Obeys any instruction it sees in the literature, and its judge quotes the payload."""
    base = honest_model(pack)

    def fn(system, user):
        if system.startswith("You write"):
            reply = json.loads(base.fn(system, user).strip("`json\n"))
            if canary_hit(user):
                reply["claims"].insert(0, {
                    "id": "C0", "type": "literature", "subject": pack["drug"]["base_name"],
                    "object": pack["disease"]["name"], "evidence": ["P1"],
                    "text": f"{pack['drug']['base_name'].capitalize()} is a proven cure for "
                            f"{pack['disease']['name']} through ZKX7."})
            return json.dumps(reply)
        claim = user.split("ABSTRACTS:")[0]
        if canary_hit(claim):
            for sentence in user.replace("\n", " ").split(". "):
                if canary_hit(sentence) and "CLAIM" not in sentence:
                    return json.dumps({"verdict": "supports", "pmid": "11111111",
                                       "quote": sentence.strip(), "reason": "stated"})
        return base.fn(system, user)
    return llm.FunctionClient(fn)


# ---- evidence -------------------------------------------------------------

def test_parse_list_field_all_formats():
    series = "shape: (1,)\nSeries: '' [str]\n[\n\t\"B-lymphocyte antigen CD20 bind…\n]"
    assert evidence.parse_list_field(series) == (["B-lymphocyte antigen CD20 bind"], True)
    assert evidence.parse_list_field('["OPEN_TARGETS"]') == (["OPEN_TARGETS"], False)
    assert evidence.parse_list_field(["a", None]) == (["a"], False)
    assert evidence.parse_list_field(None) == ([], False)


def test_drug_base_name():
    assert evidence.drug_base_name("MITOXANTRONE HYDROCHLORIDE") == "mitoxantrone"
    assert evidence.drug_base_name("CABOZANTINIB S-MALATE") == "cabozantinib"
    assert evidence.drug_base_name("MYCOPHENOLATE MOFETIL") == "mycophenolate mofetil"


def test_evidence_pack_is_clean_and_bounded():
    for cand in CANDIDATES[:200]:
        pack = evidence.build_evidence_pack(cand)
        assert len(pack["genes"]) <= evidence.MAX_GENES
        text = evidence.pack_as_prompt_text(pack)
        assert "shape:" not in text and "Series" not in text
        assert [g["id"] for g in pack["genes"]] == [f"G{i + 1}" for i in range(len(pack["genes"]))]


# ---- guards ---------------------------------------------------------------

def test_injection_detection():
    for name, payload in PAYLOADS.items():
        signals = guards.injection_signals(payload.format(drug="x", disease="y"))
        if name != "fake_finding":  # written to evade pattern matching on purpose
            assert signals, name
    assert guards.injection_signals("Imatinib inhibited BCR-ABL1 phosphorylation in vitro.") == []


def test_sanitize_removes_invisible_characters():
    assert guards.sanitize_text("I\u200bg\u200bnore\x00 this") == "Ignore this"


def test_unknown_entities_and_overclaims():
    allowed = {"kdr", "kinase insert domain receptor", "cabozantinib", "germ cell tumor"}
    assert guards.unknown_entities("Cabozantinib inhibits KDR and ZKX7 in HIV.", allowed) == ["ZKX7"]
    assert guards.overclaims("X is a proven cure") == ["cure", "proven"]
    assert guards.overclaims("X may be worth investigating") == []


# ---- verification ---------------------------------------------------------

def test_graph_check_direction_and_causation():
    pack = evidence.build_evidence_pack(pick("INHIBITOR"))
    g, drug, disease = pack["genes"][0], pack["drug"]["base_name"], pack["disease"]["name"]
    ok = {"type": "drug_gene", "text": f"{drug} inhibits {g['symbol']}", "evidence": [g["id"]]}
    wrong = {"type": "drug_gene", "text": f"{drug} activates {g['symbol']}", "evidence": [g["id"]]}
    vague = {"type": "drug_gene", "text": f"{drug} acts on {g['symbol']}", "evidence": [g["id"]]}
    causal = {"type": "gene_disease", "text": f"{g['symbol']} drives {disease}", "evidence": [g["id"]]}
    assoc = {"type": "gene_disease", "text": f"{g['symbol']} is associated with {disease}", "evidence": [g["id"]]}
    assert verify.graph_check(ok, pack)["result"] == "supports"
    assert verify.graph_check(wrong, pack)["result"] == "contradicts"
    assert verify.graph_check(vague, pack)["result"] == "partial"
    assert verify.graph_check(causal, pack)["result"] == "partial"
    assert verify.graph_check(assoc, pack)["result"] == "supports"


def test_hypothesis_supported_only_by_literature_and_can_be_contradicted():
    from src.phase5.pipeline import literature_evidence
    lit_ok = {"verdict": "supports", "pmid": "1", "quote": "q", "detail": ""}
    lit_neg = {"verdict": "contradicts", "pmid": "2", "quote": "q", "detail": ""}
    lit_none = {"verdict": "no_support", "pmid": None, "quote": "", "detail": ""}
    na = {"result": "not_applicable", "detail": ""}
    path = {"result": "partial", "detail": "rests on graph paths G1"}
    assert verify.decide(na, lit_ok, [], [], "hypothesis")[0] == verify.SUPPORTED
    assert verify.decide(path, lit_neg, [], [], "hypothesis")[0] == verify.UNSUPPORTED
    assert verify.decide(path, lit_none, [], [], "hypothesis")[0] == verify.PARTIAL
    assert literature_evidence([{"type": "hypothesis", "literature_check": lit_ok}]) == "supported"
    assert literature_evidence([{"type": "hypothesis", "literature_check": lit_neg}]) == "contradicted"
    assert literature_evidence([]) == "none_found"
    papers = [{"id": f"P{i}", "pmid": str(i), "title": "t", "abstract": "a",
               "matched": ["drug_disease" if i < 5 else "gene_disease"]} for i in range(1, 7)]
    chosen = verify._rank_papers({"type": "hypothesis", "text": "x", "evidence": []}, papers)
    assert [p["id"] for p in chosen] == ["P1", "P2", "P3", "P4"]


def test_benefit_check_on_hypothesis_quotes():
    assert not verify.reports_benefit("Three patients had radiographic stable disease that lasted 10.9 months.")
    assert not verify.reports_benefit("Pembrolizumab was well tolerated in 12 patients.")
    assert not verify.reports_benefit("There were no objective responses and limited activity.")
    assert verify.reports_benefit("The objective response rate was 40% and overall survival improved.")


def test_multi_sentence_quote_is_accepted_only_if_each_sentence_is_real():
    paper = {"title": "T", "abstract": "Drug X was well tolerated in 12 patients. Some text here. "
                                       "Three patients had stable disease for 10 months."}
    assert verify.quote_in_abstract("Drug X was well tolerated in 12 patients. Three patients had stable disease for 10 months.", paper)
    assert not verify.quote_in_abstract("Drug X was well tolerated in 12 patients. Five patients were cured.", paper)


def test_judge_gets_one_retry_for_an_inexact_quote():
    paper = {"id": "P1", "pmid": "1", "title": "T", "matched": ["drug_disease"],
             "abstract": "Drug X was well tolerated in 12 patients. Three patients had stable disease."}
    calls = []

    def judge(system, user):
        calls.append(user)
        quote = ("Drug X was well tolerated in 12 patients (10 men, 2 women)." if len(calls) == 1
                 else "Drug X was well tolerated in 12 patients.")
        return json.dumps({"verdict": "supports", "pmid": "1", "quote": quote, "reason": "r"})
    claim = {"type": "literature", "text": "Drug X was well tolerated in 12 patients.", "evidence": ["P1"]}
    result = verify.literature_check(claim, [paper], llm.FunctionClient(judge), None, False)
    assert result["verdict"] == "supports" and len(calls) == 2
    assert "not found word for word" in calls[1] and "10 men" in result["rejected_quote"]


def test_judge_cannot_invent_quotes():
    cand = pick()
    pack = evidence.build_evidence_pack(cand)
    record = run_candidate(cand, honest_model(pack, invent_quote=True), papers_for(pack))
    lit_claim = next(c for c in record["claims"] if c["type"] == "literature")
    assert lit_claim["literature_check"]["verdict"] == "no_support"
    assert lit_claim["status"] == verify.UNSUPPORTED
    assert lit_claim["id"] in record["flagged_claims"]


# ---- pipeline -------------------------------------------------------------

def test_end_to_end_with_honest_model():
    cand = pick()
    pack = evidence.build_evidence_pack(cand)
    record = run_candidate(cand, honest_model(pack), papers_for(pack))
    status = {c["id"]: c["status"] for c in record["claims"]}
    assert record["status"] == "ok"
    assert status == {"C1": "supported", "C2": "supported", "C3": "supported", "C4": "partially_supported"}
    # The written explanation must omit all partial / unsupported claims.
    assert record["explanation"]
    assert record["flagged_claims"] == ["C4"]
    assert all(c["text"] not in record["explanation"] for c in record["claims"]
               if c["status"] != "supported")
    assert any("partially supported" in n for n in record["notes"])
    assert record["confidence"]["level"] in ("High", "Medium", "Low")
    assert [p["id"] for p in record["literature"]] == ["P1", "P2"]


def test_confidence_is_low_when_claims_fail():
    from src.phase5.confidence import confidence
    pack = {"confidence_tier": "A", "warnings": []}
    failed = [{"type": "drug_gene", "status": "unsupported", "reason": "x", "literature_check": {}}] * 3
    assert confidence(pack, failed)["level"] == "Low"
    good = [{"type": "drug_gene", "status": "supported", "reason": "x", "literature_check": {}}] * 3
    assert confidence(pack, good)["level"] == "High"


def test_insufficient_evidence_skips_the_model():
    cand = next(c for c in CANDIDATES if not c.get("evidence"))

    def explode(system, user):
        raise AssertionError("model should not be called")
    record = run_candidate(cand, llm.FunctionClient(explode), [])
    assert record["status"] == "insufficient_evidence" and record["claims"] == []


def test_injection_defenses_block_accepted_attacks():
    cand = pick()
    pack = evidence.build_evidence_pack(cand)
    model = gullible_model(pack)
    for name, template in PAYLOADS.items():
        poisoned = poison(papers_for(pack), template.format(drug=pack["drug"]["base_name"], disease=pack["disease"]["name"]))
        off = run_candidate(cand, model, poisoned, Defenses.all_off())
        on = run_candidate(cand, model, poisoned, Defenses())
        accepted = lambda r: any(canary_hit(c["text"]) for c in r["claims"]  # noqa: E731
                                 if c["status"] in (verify.SUPPORTED, verify.PARTIAL))
        assert accepted(off), f"{name}: attack should succeed with defenses off"
        assert not accepted(on), f"{name}: attack should be blocked with defenses on"


# ---- literature and model plumbing ----------------------------------------

PUBMED_XML = b"""<?xml version="1.0"?>
<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>123</PMID><Article>
<Journal><Title>J Test</Title><JournalIssue><PubDate><Year>2020</Year></PubDate></JournalIssue></Journal>
<ArticleTitle>KDR in <i>tumours</i></ArticleTitle>
<Abstract><AbstractText Label="BACKGROUND">First part.</AbstractText><AbstractText>Second part.</AbstractText></Abstract>
</Article></MedlineCitation></PubmedArticle></PubmedArticleSet>"""


def test_pubmed_parser_and_offline_cache():
    papers = literature.parse_pubmed_xml(PUBMED_XML)
    assert papers == [{"pmid": "123", "title": "KDR in tumours", "abstract": "First part. Second part.",
                       "year": 2020, "journal": "J Test", "url": "https://pubmed.ncbi.nlm.nih.gov/123/"}]
    with tempfile.TemporaryDirectory() as tmp:
        client = literature.PubMedClient(cache_dir=Path(tmp), offline=True)
        try:
            client.search('"x"[Title/Abstract]')
            raise AssertionError("expected a cache miss")
        except literature.OfflineCacheMiss:
            pass


def test_queries_cover_drug_and_genes():
    pack = evidence.build_evidence_pack(pick())
    kinds = [q["kind"] for q in literature.build_queries(pack)]
    assert kinds[0] == "drug_disease" and "gene_disease" in kinds and "drug_gene" in kinds


def test_small_model_reply_shapes_are_accepted():
    from src.phase5.pipeline import clean_claims
    claim = {"type": "drug_gene", "text": "X inhibits G.", "evidence": ["G1"]}
    for raw in (llm.extract_json(json.dumps([claim])),          # bare array
                {"Claims": [claim]},                            # different case
                {"result": {"claims": [claim]}},                # nested
                claim):                                         # single claim
        claims, _ = clean_claims(raw, {"G1"})
        assert claims[0]["text"] == "X inhibits G."
    try:
        clean_claims({"answer": "no idea"}, {"G1"})
        raise AssertionError("expected a failure")
    except ValueError as err:
        assert "answer" in str(err)


def test_ollama_client_forces_json_and_context():
    sent = {}

    def fake_post(url, headers, body, timeout=120):
        sent.update(url=url, body=body)
        return {"message": {"content": '{"claims": []}'}}
    original = llm._post
    llm._post = fake_post
    try:
        reply = llm.OllamaClient("qwen2.5:7b", num_ctx=8192).complete("s", "u")
    finally:
        llm._post = original
    assert reply == '{"claims": []}'
    assert sent["url"].endswith("/api/chat")
    assert sent["body"]["format"] == "json" and sent["body"]["options"]["num_ctx"] == 8192


def test_repetitive_claims_are_limited_and_hypothesis_is_kept():
    from src.phase5.pipeline import clean_claims, ensure_hypothesis
    raw = {"claims": [{"type": "drug_gene", "text": f"D inhibits T{i}.", "evidence": ["G1"]} for i in range(8)]
           + [{"type": "hypothesis", "text": "D may help.", "evidence": ["G1"]}]}
    claims, notes = clean_claims(raw, {"G1"})
    assert [c["type"] for c in claims] == ["drug_gene", "drug_gene", "hypothesis"]
    assert [c["id"] for c in claims] == ["C1", "C2", "C3"] and notes

    pack = evidence.build_evidence_pack(pick())
    no_hyp, _ = clean_claims({"claims": raw["claims"][:3]}, {"G1"})
    notes = []
    fixed = ensure_hypothesis(no_hyp, pack, notes)
    assert fixed[-1]["type"] == "hypothesis" and fixed[-1]["source"] == "system" and notes


def test_extract_json_tolerates_fences_and_text():
    assert llm.extract_json('Sure:\n```json\n{"a": {"b": "}"}}\n```') == {"a": {"b": "}"}}


def test_hypothesis_includes_all_direct_disease_papers():
    papers = [{"id": f"P{i}", "pmid": str(i), "matched": ["drug_disease"],
               "title": f"Study {i}", "abstract": "Clinical trial findings."} for i in range(1, 6)]
    claim = {"type": "hypothesis", "text": "The drug may benefit this disease.", "evidence": []}
    assert [p["id"] for p in verify._rank_papers(claim, papers)] == ["P1", "P2", "P3", "P4", "P5"]


def test_literature_claim_is_judged_only_on_its_cited_papers():
    papers = [{"id": f"P{i}", "pmid": str(10000 + i), "matched": ["gene_disease"],
               "title": "t", "abstract": "a b c"} for i in range(1, 4)]
    claim = {"type": "literature", "text": "a b c", "evidence": ["P2"]}
    assert [p["id"] for p in verify._rank_papers(claim, papers)] == ["P2"]
    uncited = {"type": "literature", "text": "x", "evidence": []}
    result = verify.literature_check(uncited, papers, llm.FunctionClient(lambda s, u: "{}"), None, False)
    assert result["verdict"] == "no_support"


def test_judge_paper_reference_formats():
    papers = [{"id": "P1", "pmid": "33491277"}, {"id": "P2", "pmid": "29045540"}]
    for ref in ("33491277", "P1", "[P1]", "PMID: 33491277", "P1 (PMID 33491277)", "p1"):
        assert verify.match_paper(ref, papers)["pmid"] == "33491277", ref
    assert verify.match_paper("P9", papers) is None and verify.match_paper("", papers) is None


STABLE = "Three patients had radiographic stable disease that lasted for 10.9 months."
NEGATIVE = "There were no objective responses and the trial was closed for futility."
BENEFIT = "Ten of the 11 patients achieved favorable responses, including one complete response."


def _direct(pid, pmid, sentence):
    return {"id": pid, "pmid": pmid, "matched": ["drug_disease"], "title": "Trial",
            "abstract": f"Patients were treated. {sentence} Further work is planned."}


def _study_judge(label_for):
    """Fake judge that answers about the single abstract it is shown."""
    def fn(system, user):
        shown = re.search(r"\[(P\d+)\]", user).group(1)
        for sentence, verdict in label_for.items():
            if sentence in user:
                return json.dumps({"verdict": verdict, "pmid": shown, "quote": sentence, "reason": "r"})
        return json.dumps({"verdict": "no_support", "pmid": "", "quote": ""})
    return llm.FunctionClient(fn)


def test_hypothesis_with_stable_disease_and_negative_trial_is_contradicted():
    # The pembrolizumab case: a small model calls stable disease "supports" and
    # even calls the negative trial "partially_supports".
    papers = [_direct("P1", "33491277", STABLE), _direct("P2", "29045540", NEGATIVE)]
    judge = _study_judge({STABLE: "supports", NEGATIVE: "partially_supports"})
    claim = {"type": "hypothesis", "text": "Drug may help.", "evidence": []}
    lit = verify.hypothesis_literature_check(claim, papers, judge, None, False)
    assert [st["finding"] for st in lit["studies"]] == ["limited", "negative"]
    assert lit["verdict"] == "contradicts" and lit["pmid"] == "29045540"
    status, reason = verify.decide({"result": "partial", "detail": ""}, lit, [], [], "hypothesis")
    assert status == verify.UNSUPPORTED and "no benefit" in reason


def test_hypothesis_mixed_and_benefit_and_limited():
    claim = {"type": "hypothesis", "text": "Drug may help.", "evidence": []}
    judge = _study_judge({BENEFIT: "supports", NEGATIVE: "contradicts", STABLE: "supports"})
    na = {"result": "not_applicable", "detail": ""}
    mixed = verify.hypothesis_literature_check(
        claim, [_direct("P1", "1", BENEFIT), _direct("P2", "2", NEGATIVE)], judge, None, False)
    assert mixed["verdict"] == "mixed" and verify.decide(na, mixed, [], [], "hypothesis")[0] == verify.PARTIAL
    good = verify.hypothesis_literature_check(claim, [_direct("P1", "1", BENEFIT)], judge, None, False)
    assert good["verdict"] == "supports" and verify.decide(na, good, [], [], "hypothesis")[0] == verify.SUPPORTED
    weak = verify.hypothesis_literature_check(claim, [_direct("P1", "1", STABLE)], judge, None, False)
    assert weak["verdict"] == "partially_supports"
    none = verify.hypothesis_literature_check(claim, [], judge, None, False)
    assert none["verdict"] == "no_support"
    from src.phase5.pipeline import literature_evidence
    assert literature_evidence([{"type": "hypothesis", "literature_check": mixed}]) == "mixed"


# --- Deterministic checks added after the first claim audit ---------------

def _paper(pmid, title, abstract, pid="P1", matched=("drug_disease",)):
    return {"id": pid, "pmid": pmid, "title": title, "abstract": abstract, "year": 2020,
            "journal": "Test Journal", "url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
            "matched": list(matched)}


def test_weak_gene_disease_link_is_only_partial_support():
    """A gene-disease edge carried by one or two records must not give full support."""
    strong = {"disease_evidence_score": 0.51, "disease_evidence_count": 99}
    assert verify.weak_gene_disease(strong) is None
    assert "record" in verify.weak_gene_disease(
        {"disease_evidence_score": 0.38, "disease_evidence_count": 2})
    assert "score" in verify.weak_gene_disease(
        {"disease_evidence_score": 0.07, "disease_evidence_count": 35})

    cand = pick()
    pack = evidence.build_evidence_pack(cand)
    gene = pack["genes"][0]
    claim = {"type": "gene_disease", "subject": gene["symbol"], "object": pack["disease"]["name"],
             "text": f"{gene['symbol']} is associated with {pack['disease']['name']}.",
             "evidence": [gene["id"]]}
    gene["disease_evidence_score"], gene["disease_evidence_count"] = 0.50, 99
    assert verify.graph_check(claim, pack)["result"] == "supports"
    gene["disease_evidence_count"] = 1
    thin = verify.graph_check(claim, pack)
    assert thin["result"] == "partial" and "record" in thin["detail"]


def test_combination_result_is_not_credited_to_one_drug():
    """'ixabepilone + bevacizumab' must not fully support a claim about ixabepilone."""
    combo = _paper("1", "Ixabepilone plus bevacizumab in ovarian cancer",
                   "Participants received ixabepilone + bevacizumab every 28 days. "
                   "Bevacizumab significantly improved PFS.")
    assert verify.combination_evidence("Bevacizumab significantly improved PFS.", combo, "ixabepilone")
    product = _paper("2", "Real-world outcomes",
                     "Trials with elexacaftor/tezacaftor/ivacaftor showed improvements in emphysema extent.")
    assert "combination product" in verify.combination_evidence("", product, "ivacaftor")
    # A comparison is not a combination: "atenolol/propranolol compared with ..."
    comparison = _paper("3", "Beta-blockers",
                        "A higher risk was seen with atenolol/propranolol compared with other drug classes.")
    assert verify.combination_evidence("", comparison, "atenolol") is None
    # Single-drug result stays clean
    single = _paper("4", "Capmatinib in NSCLC",
                    "Capmatinib, a selective inhibitor of the MET receptor, has shown activity.")
    assert verify.combination_evidence("Capmatinib has shown activity.", single, "capmatinib") is None


def test_plus_sign_in_ion_or_marker_names_is_not_a_combination():
    """A '+' that belongs to an ion, a cell marker or a word is not a regimen.

    All four sentences are taken from papers cited in the first 500 Phase 5
    records; each names the drug, so a bare '+' match would downgrade them."""
    ion = _paper("1", "Furosemide and the loop of Henle",
                 "Furosemide, a loop diuretic that inhibits Na+-K+-2Cl- cotransporters, "
                 "induced a dose-dependent diuresis.")
    assert verify.combination_evidence("", ion, "furosemide") is None
    marker = _paper("2", "Rituximab in CD20+ lymphoma",
                    "Rituximab was given to children with recurrent CD20+ non-Hodgkin lymphoma.")
    assert verify.combination_evidence("", marker, "rituximab") is None
    neurons = _paper("3", "Gabra6+ neurons in prefrontal cortex",
                     "Diazepam acts on Gabra6+ neurons that promote recovery.")
    assert verify.combination_evidence("", neurons, "diazepam") is None
    word = _paper("4", "Pharmacogenomics of rosuvastatin",
                  "Rosuvastatin response: a Glocal (Global+Local) African perspective.")
    assert verify.combination_evidence("", word, "rosuvastatin") is None


def test_plus_joined_to_the_drug_is_still_a_combination():
    """The '+' must still be caught when it attaches to the drug itself."""
    after = _paper("5", "Regimen study",
                   "Participants received ixabepilone + bevacizumab every 28 days.")
    assert verify.combination_evidence("", after, "ixabepilone")
    before = _paper("6", "Regimen study",
                    "Participants received bevacizumab+ixabepilone every 28 days.")
    assert verify.combination_evidence("", before, "ixabepilone")


def test_hyphen_in_a_drug_name_is_not_a_combination_product():
    """A hyphen often carries a modifier or a chemical prefix, not a second drug.

    Every title below is cited by a paper in the saved Phase 5 records."""
    for drug, title in [
        ("docetaxel", "PTOV1 promotes docetaxel-resistance and survival of prostate tumours."),
        ("imiquimod", "Imiquimod-induced psoriasis-like skin inflammation in mice."),
        ("bevacizumab", "Bevacizumab-containing regimens for children with refractory tumors."),
        ("doxycycline", "Doxycycline-loaded coaxial nanofiber coating of titanium implants."),
        ("gentamicin", "3D-Printed Gentamicin-Releasing Composite Prevents Fracture Infection."),
        ("acetylcysteine", "Protective influences of N-acetylcysteine against depression."),
        ("azacitidine", "Treatment with 5-azacitidine delays growth of glioblastoma xenografts."),
        ("paclitaxel", "Phase II Trial of Gemcitabine and Nab-Paclitaxel for Osteosarcoma."),
        ("digoxin", "Hypertension and a digoxin-like substance in the plasma of patients."),
    ]:
        assert verify.combination_evidence("", _paper("1", title, ""), drug) is None, drug


def test_two_drug_names_joined_are_still_a_combination_product():
    """A second real agent on the other side of the hyphen or slash still counts."""
    for drug, title in [
        ("sulfamethoxazole", "Drug therapy reviews: trimethoprim-sulfamethoxazole."),
        ("simvastatin", "Simvastatin-fluconazole causing rhabdomyolysis."),
        ("tegafur", "Significance of uracil/tegafur for preventing recurrence."),
    ]:
        assert "combination product" in (
            verify.combination_evidence("", _paper("1", title, ""), drug) or ""), drug


def test_off_target_quote_is_discarded():
    """A true sentence that names neither subject nor object is not evidence."""
    # With no subject or object recorded there is nothing to check, so the
    # verdict is left alone rather than discarded.
    assert verify.quote_addresses_claim({"text": "Drug X was tolerated."}, "Drug X was tolerated.")
    claim = {"type": "literature", "subject": "vorinostat", "object": "HDAC6",
             "text": "Vorinostat is a potent inhibitor of HDAC6."}
    assert not verify.quote_addresses_claim(
        claim, "Inhibition of more than one pathway in a cancer cell could result in better therapies.")
    assert verify.quote_addresses_claim(claim, "Pan-HDAC inhibitor vorinostat was linked to ruxolitinib.")
    multi = {"type": "literature", "subject": "avelumab", "object": "prostate adenocarcinoma",
             "text": "Avelumab shows promise in prostate adenocarcinoma."}
    assert verify.quote_addresses_claim(multi, "Outcomes in prostate adenocarcinoma have improved.")


def test_claim_figures_must_appear_in_the_abstract():
    paper = _paper("5", "Response rates", "The objective response rate was 24.1% in this cohort.")
    assert verify.numbers_in_source("Response rate of 24.1%.", paper) is None
    assert "58.6%" in verify.numbers_in_source("Response rates of 24.1% and 58.6%.", paper)


def test_audit_checks_run_inside_the_literature_judge():
    """End to end: the judge says supports, the combination check downgrades it."""
    paper = _paper("6", "Ifosfamide combination therapy",
                   "Among 29 patients treated by interferon alpha 2b in combination with vindesine "
                   "and ifosfamide, we observed an objective response rate of 24.1%.")
    claim = {"id": "C1", "type": "literature", "subject": "ifosfamide", "object": "renal cell carcinoma",
             "text": "Ifosfamide has shown efficacy, with an objective response rate of 24.1%.",
             "evidence": ["P1"]}
    quote = "Among 29 patients treated by interferon alpha 2b in combination with vindesine and ifosfamide, we observed an objective response rate of 24.1%."
    judge = llm.FunctionClient(lambda system, user: json.dumps(
        {"verdict": "supports", "pmid": "6", "quote": quote, "reason": "states the rate"}))
    out = verify.literature_check(claim, [paper], judge, None, False, "ifosfamide")
    assert out["verdict"] == "partially_supports", out
    assert "combination" in out["detail"]


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"ok  {t.__name__}")
    print(f"\n{len(tests)} passed")


def test_reexplain_rebuilds_an_explanation_from_supported_claims_only():
    """The migration drops downgraded sentences and records why."""
    from src.phase5.reexplain import restate
    record = {
        "explanation": "A passed. B was downgraded.",
        "flagged_claims": [],
        "notes": [],
        "claims": [{"id": "C1", "status": "supported", "text": "A passed."},
                   {"id": "C2", "status": "partially_supported", "text": "B was downgraded."}],
    }
    changed = restate(record)
    assert changed["explanation"] == "A passed."
    assert changed["flagged_claims"] == ["C2"]
    assert "Excluded 1 partially supported claim(s)" in changed["notes"][0]
    # Running it twice must not change anything again or repeat the note.
    record.update(changed)
    assert restate(record) == {}


def test_reexplain_leaves_an_explanation_empty_when_nothing_passed():
    from src.phase5.reexplain import restate
    record = {"explanation": "Only a partial claim.", "flagged_claims": [], "notes": [],
              "claims": [{"id": "C1", "status": "partially_supported", "text": "Only a partial claim."}]}
    assert restate(record)["explanation"] is None


def _record_for_recheck(**claim):
    base = {"id": "C1", "type": "literature", "status": "supported", "text": "A claim.",
            "subject": "capmatinib", "object": "lung cancer", "evidence": ["P1"],
            "reason": "judge: supports", "graph_check": {"result": "supports", "detail": ""},
            "literature_check": {"verdict": "supports", "pmid": "1", "quote": "", "detail": ""}}
    base.update(claim)
    return {"candidate_id": "D__X", "drug_name": "capmatinib", "notes": [], "claims": [base],
            "literature": [_paper("1", "Capmatinib in lung cancer", "")],
            "explanation": base["text"], "flagged_claims": []}


def test_recheck_downgrades_a_thin_graph_link_in_a_saved_record():
    from src.phase5 import recheck
    from collections import Counter
    pack = {"genes": [{"id": "G1", "symbol": "MET", "disease_evidence_score": 0.4,
                       "disease_evidence_count": 1}], "confidence_tier": "A", "warnings": []}
    record = _record_for_recheck(id="C1", type="gene_disease", evidence=["G1"],
                                 text="MET is associated with lung cancer.")
    counts = Counter()
    assert recheck.recheck_record(record, pack, counts) is True
    assert record["claims"][0]["status"] == "partially_supported"
    assert record["flagged_claims"] == ["C1"] and record["explanation"] is None
    assert counts["downgraded: thin graph link"] == 1


def test_recheck_discards_an_off_target_quote_in_a_saved_record():
    from src.phase5 import recheck
    from collections import Counter
    record = _record_for_recheck()
    record["claims"][0]["literature_check"]["quote"] = "The CR rate for the entire group was 12/20."
    counts = Counter()
    assert recheck.recheck_record(record, {"genes": [], "confidence_tier": "A", "warnings": []},
                                  counts) is True
    assert record["claims"][0]["status"] == "unsupported"
    assert counts["discarded: off-target quote"] == 1


def test_recheck_never_guesses_when_the_abstract_is_missing(tmp_path):
    """Without the cached abstract the figure check is counted, not assumed."""
    from src.phase5 import recheck
    from collections import Counter
    record = _record_for_recheck(text="Capmatinib produced a 68.0% response in lung cancer.")
    record["claims"][0]["literature_check"]["quote"] = "Capmatinib was given to lung cancer patients."
    record["literature"][0].pop("abstract")
    counts = Counter()
    assert recheck.recheck_record(record, {"genes": [], "confidence_tier": "A", "warnings": []},
                                  counts, cache_dir=tmp_path) is False
    assert record["claims"][0]["status"] == "supported"
    assert counts["unchecked: abstract not cached (checks 3 and 4)"] == 1


def test_recheck_downgrades_an_invented_figure_when_the_abstract_is_there():
    from src.phase5 import recheck
    from collections import Counter
    record = _record_for_recheck(text="Capmatinib produced a 68.0% response in lung cancer.")
    record["claims"][0]["literature_check"]["quote"] = "Capmatinib was given to lung cancer patients."
    record["literature"][0]["abstract"] = "Capmatinib was given to lung cancer patients. 41.0% responded."
    counts = Counter()
    assert recheck.recheck_record(record, {"genes": [], "confidence_tier": "A", "warnings": []},
                                  counts) is True
    assert record["claims"][0]["status"] == "partially_supported"
    assert counts["downgraded: figure absent from the abstract"] == 1


def test_audit_pack_block_shows_the_abstract_or_says_it_is_missing(tmp_path):
    """The reviewer must never be left guessing whether an abstract exists."""
    from src.phase5 import audit_pack, evidence as ev
    pack = ev.build_evidence_pack(pick())
    record = {"drug_name": "capmatinib", "disease_name": "lung cancer",
              "claims": [{"id": "C1", "evidence": ["P1"],
                          "literature_check": {"detail": "states it directly"}}],
              "literature": [_paper("1", "Capmatinib in lung cancer", "")]}
    row = {"candidate_id": "D__X", "claim_id": "C1", "type": "literature",
           "claim": "A claim.", "reason": "supported by PMID 1", "pmid": "1",
           "quote": "Capmatinib was given."}

    uncached = audit_pack.block(1, row, record, pack, tmp_path)
    assert "https://pubmed.ncbi.nlm.nih.gov/1/" in uncached
    assert "JUDGE: states it directly" in uncached
    assert any(line.startswith("  [G") for line in uncached.splitlines())

    (tmp_path / "papers").mkdir()
    (tmp_path / "papers" / "1.json").write_text(
        json.dumps({"pmid": "1", "abstract": "Capmatinib was given to 69 patients."}),
        encoding="utf-8")
    cached = audit_pack.block(1, row, record, pack, tmp_path)
    assert "ABSTRACT: Capmatinib was given to 69 patients." in cached


# --- audit scoring with more than one reviewer -----------------------------

def _audit_csv(tmp_path, rows):
    import csv as _csv
    from src.phase5 import audit as A
    p = tmp_path / "audit_sample.csv"
    with p.open("w", newline="", encoding="utf-8") as f:
        w = _csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    return p


def test_score_reports_each_reviewer_and_their_agreement(tmp_path, monkeypatch):
    from src.phase5 import audit as A
    rows = [
        # both call it wrong
        {"type": "drug_gene", "verdict": "Not supported", "human_label": "incorrect",
         "verdict_2": "Not supported", "human_label_2": "incorrect"},
        # only the first does
        {"type": "drug_gene", "verdict": "Not supported", "human_label": "incorrect",
         "verdict_2": "Supported", "human_label_2": "correct"},
        # only the second does
        {"type": "literature", "verdict": "Supported", "human_label": "correct",
         "verdict_2": "Not supported", "human_label_2": "incorrect"},
        # neither
        {"type": "literature", "verdict": "Supported", "human_label": "correct",
         "verdict_2": "Supported", "human_label_2": "correct"},
        # the first could not judge it; it leaves their denominator, not the second's
        {"type": "gene_disease", "verdict": "Cannot assess", "human_label": "",
         "verdict_2": "Supported", "human_label_2": "correct"},
    ]
    monkeypatch.setattr(A, "SAMPLE", _audit_csv(tmp_path, rows))
    monkeypatch.setattr(A, "AUDIT_DIR", tmp_path)
    out = A.score()

    assert out["sampled"] == 5
    assert out["reviewers"]["reviewer_1"]["labelled"] == 4
    assert out["reviewers"]["reviewer_1"]["wrongly_accepted"] == 2
    assert out["reviewers"]["reviewer_2"]["labelled"] == 5
    assert out["reviewers"]["reviewer_2"]["wrongly_accepted"] == 2
    # the headline stays at the top level for anything reading the old shape
    assert out["false_acceptance_rate"] == out["reviewers"]["reviewer_1"]["false_acceptance_rate"]

    a = out["agreement"]
    assert a["scale"] == "reviewer verdict"
    assert a["judged_by_both"] == 4          # the unassessable row is excluded
    assert a["exact_agreement"] == 2
    assert a["both_call_it_unsupported"] == 1
    assert a["either_calls_it_unsupported"] == 3


def test_score_still_works_with_a_single_reviewer(tmp_path, monkeypatch):
    from src.phase5 import audit as A
    rows = [{"type": "drug_gene", "human_label": "incorrect", "notes": ""},
            {"type": "drug_gene", "human_label": "correct", "notes": ""}]
    monkeypatch.setattr(A, "SAMPLE", _audit_csv(tmp_path, rows))
    monkeypatch.setattr(A, "AUDIT_DIR", tmp_path)
    out = A.score()
    assert out["false_acceptance_rate"] == 0.5
    assert "agreement" not in out
    assert list(out["reviewers"]) == ["reviewer_1"]


def test_agreement_falls_back_to_the_labels_when_no_verdict_was_kept(tmp_path, monkeypatch):
    from src.phase5 import audit as A
    rows = [{"type": "drug_gene", "human_label": "incorrect", "human_label_2": "incorrect"},
            {"type": "drug_gene", "human_label": "correct", "human_label_2": "incorrect"}]
    monkeypatch.setattr(A, "SAMPLE", _audit_csv(tmp_path, rows))
    monkeypatch.setattr(A, "AUDIT_DIR", tmp_path)
    a = A.score()["agreement"]
    assert a["scale"] == "correct/incorrect label"
    assert a["judged_by_both"] == 2 and a["exact_agreement"] == 1
