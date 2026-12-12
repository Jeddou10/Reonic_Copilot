"""A4: evidence graph, fact audit and downstream grounding guard."""
from .graph import EvidenceGraph
from .verifier import VerificationReport, verify_answers, verify_facts

__all__ = ["EvidenceGraph", "VerificationReport", "verify_answers", "verify_facts"]

from .live import LiveVerifier, StreamingFactWriter

__all__ += ["LiveVerifier", "StreamingFactWriter"]
