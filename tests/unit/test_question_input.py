"""The app's question boxes must produce the same text as the evaluation set."""

from __future__ import annotations

import pytest

from ai_answerme.application.question_input import compose_question, missing_figure
from ai_answerme.evaluation.retrieval_eval import build_query


def _record(context, figure):
    return {"question": {"parent_context": context, "figure_text": figure, "text": "Find X."}}


@pytest.mark.parametrize("context", [None, "A shop has two tills."])
@pytest.mark.parametrize("earlier", [[], ["(i) Name one.", "(ii) Name two."]])
@pytest.mark.parametrize("figure", [None, "R1 connects to S1."])
def test_same_text_as_the_evaluation(context, earlier, figure):
    composed = compose_question("Find X.", context or "", "\n".join(earlier), figure or "")
    record = _record(context, figure)
    assert composed.question == build_query(record, True, earlier)
    # The default search config leaves earlier parts out of the search text.
    assert composed.search == build_query(record, True, None)


def test_question_alone_is_unchanged_and_blank_boxes_are_ignored():
    composed = compose_question("  What is a PCB? ", " \n", "", "  ")
    assert composed.question == composed.search == "What is a PCB?"


@pytest.mark.parametrize(
    "text",
    ["Refer to Figure 1.1.", "Based on Table Q1, find X.", "see fig. 2", "Tables 4.1 and 4.2"],
)
def test_missing_figure_is_noticed(text):
    assert missing_figure(text, "", "")
    assert missing_figure("Find X.", text, "")
    assert not missing_figure(text, "", "R1 connects to S1.")


@pytest.mark.parametrize("text", ["What is a page table?", "Draw a figure.", "Is it stable 24/7?"])
def test_general_words_do_not_ask_for_a_figure(text):
    assert not missing_figure(text, "", "")
