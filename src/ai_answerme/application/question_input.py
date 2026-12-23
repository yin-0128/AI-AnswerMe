"""Join the app's question boxes into the text the assistant was evaluated on.

The evaluation set stores a question's background, earlier parts and figure details
separately and joins them in a fixed layout (``evaluation.retrieval_eval.build_query``). The
app uses the same layout, so measured results carry over to typed questions;
tests/unit/test_question_input.py keeps the two in step.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# "Figure 1.1", "Table Q1", "fig. 2"; not "draw a figure" or "page table".
_FIGURE_REF = re.compile(r"\b(?:figures?|figs?\.?|tables?)\s+[A-Z]?\d", re.IGNORECASE)


@dataclass(frozen=True)
class ComposedQuestion:
    question: str  # shown to the answer model
    search: str  # sent to retrieval: the same text without the earlier parts


def compose_question(
    question: str, background: str = "", earlier: str = "", figure: str = ""
) -> ComposedQuestion:
    """Blank boxes are left out; a question on its own is returned unchanged (stripped)."""
    question, background, earlier, figure = (
        part.strip() for part in (question, background, earlier, figure)
    )
    earlier_block = f"Earlier parts of this question:\n{earlier}" if earlier else ""
    figure_block = f"Figure (as described): {figure}" if figure else ""

    def join(*parts: str) -> str:
        return "\n".join(p for p in parts if p)

    return ComposedQuestion(
        question=join(background, earlier_block, figure_block, question),
        search=join(background, figure_block, question),
    )


def missing_figure(question: str, background: str, figure: str) -> bool:
    """True when the text names a numbered figure or table but no details were typed in."""
    return not figure.strip() and bool(_FIGURE_REF.search(f"{question}\n{background}"))
