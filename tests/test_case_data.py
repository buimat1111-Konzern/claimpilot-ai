"""Data checks: cases, PDFs, ground truth and oracle scripts fit together (no tools needed yet)."""

import json

import pytest

from claimpilot.documents import CASES_DIR, DATA_DIR, PROJECT_ROOT, extract_pages, list_case_ids, load_case, normalize

ORACLE_DIR = PROJECT_ROOT / "tests" / "fixtures" / "oracle"
GROUND_TRUTH = {c["claim_id"]: c for c in json.loads((DATA_DIR / "ground_truth" / "expected.json").read_text(encoding="utf-8"))["cases"]}
TOOLS = {"read_documents", "check_coverage", "validate_invoice", "check_inconsistencies", "assess_claim", "draft_communication"}
CASE_IDS = list_case_ids()


def iter_quotes(node, doc_id=None):
    """Yield (doc_id, quote) for every quoted fact in a tool input; doc_id is inherited from the parent."""
    if isinstance(node, dict):
        doc_id = node.get("doc_id", doc_id)
        if "quote" in node:
            yield doc_id, node["quote"]
        for value in node.values():
            yield from iter_quotes(value, doc_id)
    elif isinstance(node, list):
        for item in node:
            yield from iter_quotes(item, doc_id)


def test_ten_cases_six_dev_four_holdout():
    assert len(CASE_IDS) == 10
    assert sorted(GROUND_TRUTH) == CASE_IDS
    splits = [c["split"] for c in GROUND_TRUTH.values()]
    assert splits.count("dev") == 6 and splits.count("holdout") == 4


@pytest.mark.parametrize("claim_id", CASE_IDS)
def test_pdfs_are_readable_and_marked_synthetic(claim_id):
    for doc in load_case(claim_id).documents:
        pages = extract_pages(CASES_DIR / claim_id / doc.filename)
        assert pages, f"{doc.doc_id} unreadable"
        assert "SYNTHETISCHES DEMO-DOKUMENT" in pages[0]


@pytest.mark.parametrize("claim_id", CASE_IDS)
def test_case_files_contain_no_ground_truth(claim_id):
    raw = (CASES_DIR / claim_id / "case.json").read_text(encoding="utf-8")
    for leak in ("expected", "split", "holdout", "RECOMMEND_", "MANUAL_REVIEW", "REQUEST_INFORMATION"):
        assert leak not in raw


@pytest.mark.parametrize("claim_id", CASE_IDS)
def test_oracle_quotes_exist_in_their_documents(claim_id):
    case = load_case(claim_id)
    texts = {d.doc_id: normalize(" ".join(extract_pages(CASES_DIR / claim_id / d.filename))) for d in case.documents}
    oracle = json.loads((ORACLE_DIR / f"{claim_id}.json").read_text(encoding="utf-8"))
    steps = oracle["steps"]

    assert oracle["claim_id"] == claim_id
    assert steps[0] == {"tool": "read_documents", "input": {"document_ids": sorted(texts)}}
    quotes = list(iter_quotes([s["input"] for s in steps]))
    assert quotes, "oracle without quotes"
    for doc_id, quote in quotes:
        assert doc_id in texts, f"unknown document {doc_id}"
        assert 8 <= len(quote) <= 300, f"quote length out of range: {quote!r}"
        assert normalize(quote) in texts[doc_id], f"{doc_id}: quote not found: {quote!r}"


@pytest.mark.parametrize("claim_id", CASE_IDS)
def test_oracle_uses_exactly_the_required_tools(claim_id):
    oracle = json.loads((ORACLE_DIR / f"{claim_id}.json").read_text(encoding="utf-8"))
    used = {s["tool"] for s in oracle["steps"]}
    truth = GROUND_TRUTH[claim_id]
    assert used <= TOOLS
    assert used == set(truth["required_tools"])
    assert not used & set(truth["irrelevant_tools"])
    draft = oracle["steps"][-1]
    assert draft["tool"] == "draft_communication"
    assert draft["input"]["message_type"] in truth["expected_message_types"]
