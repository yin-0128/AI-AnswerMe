"""Rescue for cut-off answers (calculation-improvement-design.md, E1).

When the worked-route model stops on the output limit (``done_reason == "length"``), the
student gets nothing. One more call, thinking off, sends the original question and excerpts
plus the end of the model's own working and asks for the final answer. Only the end is kept:
the latest computed values are usually there, and the whole working would not fit
``num_ctx``. Change a note only together with a new version string.
"""

from __future__ import annotations

_RESCUE_0_1 = """Your earlier attempt at this question ran out of space before the final \
answer was written. The end of that working is below. It is your own draft, not course \
material.

WORKING (cut off):
<<<
{working}
>>>
{partial}
Write the final answer now, following the rules above:
- Use the results in the working where they follow the excerpts and the values given in the \
question. Do not start the working again from the beginning.
- Show the main steps briefly and give the final values, with citations.
- If a step was not finished in the working, finish it briefly, or say which part is not \
finished.
- Do not mention this note or the earlier attempt."""

RESCUE_NOTES = {"rescue-0.1": _RESCUE_0_1}


def rescue_messages(
    version: str, messages: list[dict], working: str, partial_answer: str, max_chars: int
) -> tuple[list[dict], int, bool]:
    """``messages`` with the rescue note appended to the last (question) message.

    Returns (messages, characters of working kept, whether the working was trimmed)."""
    if version not in RESCUE_NOTES:
        raise ValueError(f"unknown rescue note version: {version}")
    working = working.strip()
    trimmed = len(working) > max_chars
    kept = working[-max_chars:] if trimmed else working
    partial = partial_answer.strip()
    partial_block = (
        f"\nAnswer text written before the cut-off:\n<<<\n{partial}\n>>>\n" if partial else ""
    )
    note = RESCUE_NOTES[version].format(working=kept, partial=partial_block)
    last = messages[-1]
    out = [*messages[:-1], {**last, "content": f"{last['content']}\n\n=====\n\n{note}"}]
    return out, len(kept), trimmed
