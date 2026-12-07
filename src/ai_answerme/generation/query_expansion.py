"""Query expansion for search: the model writes a short notes-style passage that the relevant
slides would contain, and that passage is added to the search query (HyDE-style).

The passage comes from the model's general knowledge. It is used **only to search**. It is
never shown to the answer model, cited or returned as evidence, so the evidence policy (course
knowledge comes from the lecture notes) is unchanged. Its purpose is to bridge vocabulary gaps
such as an exam asking for the "7-State process model" while the slide is titled
"Two Suspend States".
"""

from __future__ import annotations

import re

from ai_answerme.generation.citations import strip_reasoning
from ai_answerme.generation.llm import Generator

EXPAND_PROMPTS = {
    "expand-0.1": """You help search a university course's lecture slides. Given an exam \
question, write a short passage (3-5 sentences) in the style of lecture-slide text that would \
contain the material needed to answer it. Use the standard technical terms, names of states, \
components, methods and formulas, including common alternative names for the same concept. \
Do not work out the question's specific numbers or scenario. Output only the passage.""",
}


def expand_query(generator: Generator, version: str, question: str) -> tuple[str, dict]:
    """Returns (passage, generation stats). The passage has no reasoning block or markup."""
    if version not in EXPAND_PROMPTS:
        raise ValueError(f"unknown query expansion prompt: {version}")
    messages = [
        {"role": "system", "content": EXPAND_PROMPTS[version]},
        {"role": "user", "content": f"Exam question:\n{question.strip()}"},
    ]
    result = generator.generate(messages)
    passage = re.sub(r"[*#`]+", "", strip_reasoning(result.text)).strip()
    return passage, result.stats
