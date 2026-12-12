from datetime import date

import pytest
from pydantic import ValidationError

from ai_answerme.domain.evaluation import EvalRecord


def _record(**overrides):
    data = {
        "record_id": "UCCD2103_MAY2024-Q1A",
        "subject_id": "operating_systems",
        "exam": {"paper_id": "UCCD2103_MAY2024"},
        "question": {"parent_number": "Q1", "text": "Explain paging."},
        "dataset_split": "development",
    }
    data.update(overrides)
    return data


def test_minimal_draft_record_is_valid_with_null_marks():
    rec = EvalRecord.model_validate(_record())
    assert rec.question.marks is None
    assert rec.verification.status == "draft"
    assert rec.schema_version == "eval-record/0.1"


def test_verified_requires_answer_reviewer_and_date():
    with pytest.raises(ValidationError, match="reviewer"):
        EvalRecord.model_validate(_record(verification={"status": "verified"}))
    with pytest.raises(ValidationError, match="reference answer"):
        EvalRecord.model_validate(
            _record(verification={"status": "verified", "reviewer": "Y", "date": date(2026, 12, 6)})
        )


@pytest.mark.parametrize(
    "overrides",
    [
        {"unexpected_field": 1},
        {"subject_id": "physics"},
        {"dataset_split": "train"},
        {"question": {"parent_number": "Q1", "text": ""}},
        {"question": {"parent_number": "Q1", "text": "x", "marks": -1}},
        {"relevant_locations": [{"source_id": "s", "pages": [0], "relevance": 2}]},
    ],
)
def test_invalid_records_rejected(overrides):
    with pytest.raises(ValidationError):
        EvalRecord.model_validate(_record(**overrides))


def test_holdout_split_is_accepted():
    """Fourth split for papers held back to confirm later changes (owner decision 2026-12-13)."""
    assert EvalRecord.model_validate(_record(dataset_split="holdout")).dataset_split == "holdout"
