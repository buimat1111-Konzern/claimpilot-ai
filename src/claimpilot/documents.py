"""Case files and PDF text: loading, extraction and quote normalisation.

Shared by the tools (read_documents, fact verification), the dashboard and the tests.
"""

from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

import pymupdf
from pydantic import BaseModel

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"
CASES_DIR = DATA_DIR / "cases"
POLICY_PATH = DATA_DIR / "policy.json"

CLAIM_ID_PATTERN = re.compile(r"^CLM-\d{4}-\d{3}$")
MIN_TEXT_CHARS = 20  # less extractable text than this = unreadable (e.g. a scan without text layer)


class CaseDocument(BaseModel):
    doc_id: str
    doc_type: str
    title: str
    filename: str


class CaseFile(BaseModel):
    claim_id: str
    synthetic: bool
    line_of_business: str
    claim_type: str
    received_at: str
    damage_type: dict[str, str]
    reported_amount_eur: str | None
    documents: list[CaseDocument]

    def document(self, doc_id: str) -> CaseDocument | None:
        return next((d for d in self.documents if d.doc_id == doc_id), None)


def list_case_ids() -> list[str]:
    return sorted(p.name for p in CASES_DIR.iterdir() if (p / "case.json").is_file())


def load_case(claim_id: str, cases_dir: Path = CASES_DIR) -> CaseFile:
    if not CLAIM_ID_PATTERN.match(claim_id):
        raise ValueError(f"invalid claim id: {claim_id!r}")
    return CaseFile.model_validate_json((cases_dir / claim_id / "case.json").read_text(encoding="utf-8"))


def extract_pages(pdf_path: Path) -> list[str] | None:
    """Text of each page, or None if the PDF cannot be opened or has no usable text layer."""
    try:
        with pymupdf.open(pdf_path) as doc:
            pages = [page.get_text() for page in doc]
    except Exception:  # missing or corrupt file: report as unreadable, never crash the agent
        return None
    if sum(len(page.strip()) for page in pages) < MIN_TEXT_CHARS:
        return None
    return pages


def squash(text: str) -> str:
    """Unicode NFC, no soft hyphens, whitespace (incl. line breaks) collapsed to single spaces."""
    text = unicodedata.normalize("NFC", text).replace("­", "")
    return re.sub(r"\s+", " ", text).strip()


def normalize(text: str) -> str:
    """Normalise text for quote matching: squash() plus case-insensitive comparison."""
    return squash(text).casefold()


def load_policy() -> dict:
    return json.loads(POLICY_PATH.read_text(encoding="utf-8"))
