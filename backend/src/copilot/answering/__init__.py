"""Stage 7, Item Answerer (task C4). Code only: checklist answers from the Fact Store's claims, with evidence.

    from copilot.answering import answer_items
    result = answer_items(items, item_map, store, analysed={"photo", "talk"})
    result.answers, result.followups, result.report.summary()

Design: docs/research/item-answerer.md. The grounding verifier (stage 8) checks every answer afterwards.
"""
from copilot.answering.answer import AnswerReport, AnswerResult, answer_items, answer_one, freetext

__all__ = ["AnswerReport", "AnswerResult", "answer_items", "answer_one", "freetext"]
