"""Deterministic policy rules: Decimal money, parsing, coverage, liability, decision table, invariant."""

from datetime import date
from decimal import Decimal

import pytest

from claimpilot import insurance_rules as rules
from claimpilot.state import (
    INVOICE_TYPES,
    REQUIRED_DOCUMENT_CATEGORIES,
    CoverageResult,
    CoverageStatus,
    Evidence,
    Finding,
    InvoiceResult,
    InvoiceStatus,
    LiabilityResult,
    LiabilityStatus,
    Msg,
    Recommendation,
)

# --- money and parsing -------------------------------------------------------------------


@pytest.mark.parametrize("recognised, payout", [
    ("289.00", "189.00"), ("79.90", "0.00"), ("100.00", "0.00"), ("100.01", "0.01"),
    ("1150.00", "1050.00"), ("5000.00", "4900.00"), ("6000.00", "4900.00"),
])
def test_payout_uses_decimal_deductible_and_limit(recognised, payout):
    result = rules.compute_payout(Decimal(recognised))
    assert isinstance(result, Decimal)
    assert str(result) == payout


def test_policy_constants_match_policy_file():
    assert rules.DEDUCTIBLE == Decimal("100.00") and rules.LIMIT == Decimal("5000.00")
    assert set(INVOICE_TYPES) == set(rules.POLICY["invoice_document_types"])
    assert list(REQUIRED_DOCUMENT_CATEGORIES) == rules.POLICY["required_documents"]
    assert len(rules.CLAUSES) == 15


@pytest.mark.parametrize("text, expected", [
    ("1.150,00", "1150.00"), ("289,00 EUR", "289.00"), ("ca. 250 EUR", "250.00"), ("1150.00", "1150.00"),
    ("189", "189.00"), ("€ 6,90", "6.90"), ("1,150.00", "1150.00"), ("zwei", None), ("", None),
    ("1.150.000", "1150000.00"), ("289,555", None), ("1.150", None), ("1,150", None), ("ca. 1.150 EUR", None),
])
def test_parse_amount(text, expected):
    result = rules.parse_amount(text)
    assert (None if result is None else str(result)) == expected


@pytest.mark.parametrize("text, expected", [
    ("289,555", True), ("1.150", True), ("1,150 EUR", True), ("€ 12.500", True),
    ("1.150,00", False), ("1,150.00", False), ("289,55", False), ("1150", False), ("1.150.000", False),
    ("289,5555", False), ("zwei", False),
])
def test_ambiguous_amount_is_recognised(text, expected):
    """One separator with exactly three digits after it: a thousands separator or a decimal separator?"""
    assert rules.is_ambiguous_amount(text) is expected


def test_find_amounts_ignores_dates_and_counts():
    assert rules.find_amounts("3. Arbeitszeit: 2 Std. à 50,00 EUR = 100,00 EUR") == [Decimal("50.00"), Decimal("100.00")]
    assert rules.find_amounts("Rechnungsdatum: 18.03.2026, Nr. R-2026-0412") == []
    assert rules.find_amounts("Gesamtbetrag (brutto): 1.150,00 EUR") == [Decimal("1150.00")]


def test_dates():
    assert rules.parse_date("14.03.2026") == date(2026, 3, 14)
    assert rules.parse_date("2026-03-14") == date(2026, 3, 14)
    assert rules.parse_date("14. März 2026") == date(2026, 3, 14)
    assert rules.parse_date("31.02.2026") is None
    assert rules.parse_date("14.03.2026 bis 15.03.2026") is None
    assert rules.find_dates("Am 16.05.2026 hat er es mir zurückgegeben.") == [date(2026, 5, 16)]
    assert rules.format_date("2026-03-14") == "14.03.2026"


def test_format_eur():
    assert rules.format_eur(Decimal("1150")) == "1.150,00 EUR"
    assert rules.format_eur(Decimal("0")) == "0,00 EUR"
    assert rules.format_eur(Decimal("189.5")) == "189,50 EUR"


def test_names():
    assert rules.normalize_name("Lena Brandt (Versicherungsnehmer/in)") == "lena brandt"
    assert rules.normalize_name("Herrn Leon Fischer") == "leon fischer"
    assert rules.display_name("Lena Brandt (Versicherungsnehmer/in)") == "Lena Brandt"
    assert rules.split_names("Anna Weber und Max Weber") == ["anna weber", "max weber"]
    assert rules.split_names("keine") == []


# --- coverage --------------------------------------------------------------------------------

BASE_FACTS = {
    "policy_holder": ["Lena Brandt"], "policy_start": ["2026-01-01"], "policy_end": ["2026-12-31"],
    "damage_date": ["2026-03-14"], "causing_person": ["Lena Brandt"], "property_owner_relation": ["THIRD_PARTY"],
    "possession": ["OWNER"], "activity_context": ["PRIVATE"], "intent": ["ACCIDENTAL"],
}


def facts(**changes):
    result = {key: list(values) for key, values in BASE_FACTS.items()}
    for key, values in changes.items():
        if values is None:
            result.pop(key, None)
        else:
            result[key] = values
    return result


def test_covered_case():
    result = rules.evaluate_coverage(facts(), {})
    assert result.status == CoverageStatus.COVERED
    assert result.clauses == ["PHV-1.1", "PHV-1.2", "PHV-2.1"]


@pytest.mark.parametrize("damage_date, status", [
    ("2026-01-01", CoverageStatus.COVERED), ("2026-12-31", CoverageStatus.COVERED),
    ("2025-12-31", CoverageStatus.NOT_COVERED), ("2027-01-01", CoverageStatus.NOT_COVERED),
])
def test_policy_period_is_inclusive(damage_date, status):
    result = rules.evaluate_coverage(facts(damage_date=[damage_date]), {})
    assert result.status == status
    if status == CoverageStatus.NOT_COVERED:
        assert result.clauses == ["PHV-1.1"]


@pytest.mark.parametrize("change, clause", [
    ({"intent": ["INTENTIONAL"]}, "PHV-3.1"),
    ({"possession": ["BORROWED_OR_RENTED_BY_INSURED"]}, "PHV-3.2"),
    ({"activity_context": ["PROFESSIONAL"]}, "PHV-3.3"),
    ({"property_owner_relation": ["INSURED_PERSON"]}, "PHV-3.4"),
    ({"property_owner_relation": ["HOUSEHOLD_MEMBER"]}, "PHV-3.4"),
    ({"activity_context": ["MOTOR_VEHICLE"]}, "PHV-3.5"),
    ({"causing_person": ["Max Muster"]}, "PHV-1.2"),
])
def test_each_exclusion(change, clause):
    result = rules.evaluate_coverage(facts(**change), {})
    assert result.status == CoverageStatus.NOT_COVERED
    assert result.clauses == [clause]


def test_co_insured_person_is_covered_and_names_ignore_role_suffix():
    covered = rules.evaluate_coverage(facts(causing_person=["Anna Weber"], co_insured_person=["Anna Weber"]), {})
    assert covered.status == CoverageStatus.COVERED
    nobody = rules.evaluate_coverage(facts(causing_person=["Anna Weber"], co_insured_person=["keine"]), {})
    assert nobody.status == CoverageStatus.NOT_COVERED
    suffix = rules.evaluate_coverage(facts(causing_person=["Lena Brandt (Versicherungsnehmer/in)"]), {})
    assert suffix.status == CoverageStatus.COVERED


def test_missing_fact_gives_unknown():
    result = rules.evaluate_coverage(facts(policy_start=None), {})
    assert result.status == CoverageStatus.UNKNOWN and result.unknown_reason == "MISSING"
    assert result.missing_facts == ["policy_start"] and result.clauses == ["PHV-5.1"]


def test_exclusion_wins_over_missing_fact():
    result = rules.evaluate_coverage(facts(policy_start=None, possession=["BORROWED_OR_RENTED_BY_INSURED"]), {})
    assert result.status == CoverageStatus.NOT_COVERED and result.clauses == ["PHV-3.2"]


def test_conflicting_values_give_unknown_conflict():
    result = rules.evaluate_coverage(facts(damage_date=["2026-03-14", "2026-03-19"]), {})
    assert result.status == CoverageStatus.UNKNOWN and result.unknown_reason == "CONFLICT"
    assert [c.id for c in result.conflicts] == ["COVERAGE_CONFLICT:damage_date"]
    assert all(c.blocking for c in result.conflicts)


def test_several_co_insured_persons_are_no_conflict():
    result = rules.evaluate_coverage(facts(co_insured_person=["Anna Weber", "Max Weber"]), {})
    assert result.status == CoverageStatus.COVERED


def test_tripwire_keyword_contradicting_reported_value():
    hits = {"BORROWED": ["D1: ausgeliehen"]}
    conflict = rules.evaluate_coverage(facts(), hits)
    assert conflict.status == CoverageStatus.UNKNOWN and conflict.unknown_reason == "CONFLICT"
    assert [c.id for c in conflict.conflicts] == ["TRIPWIRE:BORROWED"]
    consistent = rules.evaluate_coverage(facts(possession=["BORROWED_OR_RENTED_BY_INSURED"]), hits)
    assert consistent.status == CoverageStatus.NOT_COVERED and not consistent.conflicts


# --- liability -------------------------------------------------------------------------------


@pytest.mark.parametrize("liability, coverage_change, status", [
    ({"causation": ["INSURED_CAUSED"], "fault": ["AT_FAULT"]}, {}, LiabilityStatus.ESTABLISHED),
    ({"causation": ["INSURED_CAUSED"], "fault": ["NO_FAULT"]}, {}, LiabilityStatus.NOT_ESTABLISHED),
    ({"causation": ["OTHER_CAUSE"], "fault": ["AT_FAULT"]}, {}, LiabilityStatus.NOT_ESTABLISHED),
    ({"fault": ["AT_FAULT"]}, {}, LiabilityStatus.UNCLEAR),
    ({"causation": ["INSURED_CAUSED"], "fault": ["AT_FAULT", "NO_FAULT"]}, {}, LiabilityStatus.UNCLEAR),
    ({"causation": ["INSURED_CAUSED"], "fault": ["AT_FAULT"]}, {"property_owner_relation": ["INSURED_PERSON"]},
     LiabilityStatus.NOT_ESTABLISHED),
])
def test_liability(liability, coverage_change, status):
    assert rules.evaluate_liability(facts(**coverage_change), liability).status == status


# --- decision table ---------------------------------------------------------------------------

COVERED = CoverageResult(status=CoverageStatus.COVERED, clauses=["PHV-1.1", "PHV-1.2", "PHV-2.1"])
NOT_COVERED = CoverageResult(status=CoverageStatus.NOT_COVERED, clauses=["PHV-1.1"],
                             reasons=[Msg(de="ausserhalb", en="outside")])
UNKNOWN = CoverageResult(status=CoverageStatus.UNKNOWN, unknown_reason="MISSING", missing_facts=["policy_start"])
ESTABLISHED = LiabilityResult(status=LiabilityStatus.ESTABLISHED, third_party_property=True, insured_caused=True,
                              at_fault=True)
BLOCKING = Finding(id="CONTRADICTION:damage_date", category="ANOMALY", blocking=True, source="RULE",
                   text=Msg(de="Widerspruch", en="contradiction"))
NOTE = Finding(id="UNUSUAL:1", category="ANOMALY", blocking=False, source="AGENT_OBSERVATION",
               text=Msg(de="Hinweis", en="note"))


def decide(**changes):
    args = dict(coverage=COVERED, liability=ESTABLISHED, invoice_status=InvoiceStatus.VALID,
                recognised_amount=Decimal("289.00"), open_items=[], missing_documents=[])
    args.update(changes)
    return rules.decide(**args)


def test_happy_path_is_approval_with_decimal_amount():
    decision = decide(open_items=[NOTE])  # a non-blocking note does not change the result
    assert decision.recommendation == Recommendation.RECOMMEND_APPROVAL
    assert decision.amount == Decimal("189.00") and decision.step == 6
    assert {"PHV-4.1", "PHV-4.2", "PHV-4.3", "PHV-6.1"} <= set(decision.clauses)


def test_decision_table_priority():
    assert decide(open_items=[BLOCKING], coverage=NOT_COVERED).step == 1  # blocking beats exclusion
    rejected = decide(coverage=NOT_COVERED, missing_documents=["MISSING_DOC:RECHNUNG"])
    assert (rejected.recommendation, rejected.amount, rejected.step) == (
        Recommendation.RECOMMEND_REJECTION, Decimal("0.00"), 2)  # exclusion beats missing documents
    missing = decide(coverage=UNKNOWN, invoice_status=InvoiceStatus.CONFIRMED_ERROR)
    assert (missing.recommendation, missing.amount, missing.step) == (Recommendation.REQUEST_INFORMATION, None, 3)
    no_invoice = decide(invoice_status=InvoiceStatus.NO_INVOICE, recognised_amount=None,
                        missing_documents=["MISSING_DOC:RECHNUNG"])
    assert no_invoice.step == 3 and no_invoice.clauses == ["PHV-5.1"]
    faulty = decide(invoice_status=InvoiceStatus.CONFIRMED_ERROR, recognised_amount=None)
    assert (faulty.recommendation, faulty.step, faulty.clauses) == (Recommendation.REQUEST_INFORMATION, 4, ["PHV-5.2"])


def test_liability_and_deductible_steps():
    not_liable = decide(liability=LiabilityResult(status=LiabilityStatus.NOT_ESTABLISHED, third_party_property=True,
                                                  insured_caused=True, at_fault=False))
    assert (not_liable.recommendation, not_liable.amount, not_liable.step) == (
        Recommendation.RECOMMEND_REJECTION, Decimal("0.00"), 5)
    unclear = decide(liability=LiabilityResult(status=LiabilityStatus.UNCLEAR, third_party_property=True,
                                               insured_caused=None, at_fault=True))
    assert (unclear.recommendation, unclear.amount, unclear.step) == (Recommendation.MANUAL_REVIEW, None, 5)
    small = decide(recognised_amount=Decimal("79.90"))
    assert (small.recommendation, small.amount, small.clauses) == (
        Recommendation.RECOMMEND_REJECTION, Decimal("0.00"), ["PHV-4.1"])


# --- payment invariant -------------------------------------------------------------------------

VALID_INVOICE = InvoiceResult(status=InvoiceStatus.VALID, doc_id="D2", recognised_amount=Decimal("289.00"))


def invariant(**changes):
    args = dict(recommendation=Recommendation.RECOMMEND_APPROVAL, amount=Decimal("189.00"), missing_documents=[],
                coverage=COVERED, liability=ESTABLISHED, invoice=VALID_INVOICE, open_items=[],
                security_flag_count=0, stale_checks=False, evidence=[])
    args.update(changes)
    return rules.payment_invariant_violations(**args)


def test_invariant_accepts_clean_approval_and_ignores_other_recommendations():
    assert invariant() == []
    assert invariant(recommendation=Recommendation.MANUAL_REVIEW, security_flag_count=3) == []


@pytest.mark.parametrize("change, violation", [
    ({"missing_documents": ["UNREADABLE_DOC:D2"]}, "REQUIRED_DOCUMENT_MISSING_OR_UNREADABLE"),
    ({"coverage": UNKNOWN}, "COVERAGE_NOT_ESTABLISHED"),
    ({"liability": LiabilityResult(status=LiabilityStatus.UNCLEAR, third_party_property=True, insured_caused=None,
                                   at_fault=True)}, "LIABILITY_NOT_ESTABLISHED"),
    ({"invoice": None}, "INVOICE_NOT_VALID"),
    ({"amount": Decimal("4950.00")}, "AMOUNT_NOT_REPRODUCIBLE"),
    ({"open_items": [BLOCKING]}, "BLOCKING_FINDING"),
    ({"security_flag_count": 1}, "SECURITY_FLAG"),
    ({"stale_checks": True}, "STALE_CHECK"),
    ({"evidence": [Evidence(tool="check_coverage", key="possession", value="BORROWED_OR_RENTED_BY_INSURED",
                            doc_id="D1", quote="erfunden", verified=False, error_code="QUOTE_NOT_FOUND")]},
     "REJECTED_FACT_PRESENT"),
])
def test_invariant_blocks_each_single_violation(change, violation):
    assert violation in invariant(**change)
