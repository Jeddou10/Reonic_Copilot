"""Stage 8: deterministic grounding verifier (task A4). Verbatim quote checks, file and option id validity, status
rules, signature and personal-data rules. Rules: .claude/skills/evidence-grounding/SKILL.md; design in
`copilot.grounding.verifier`. Fact-level invariants already run on entry (copilot.fusion.verify); this stage checks
the final answers and flags against the visit's sources."""
from copilot.grounding.verifier import GroundingReport, check_evidence, find_verbatim, verify, verify_answer

__all__ = ["GroundingReport", "check_evidence", "find_verbatim", "verify", "verify_answer"]

# Graph-aware verification extends, rather than replaces, the final grounding stage.
from .graph import EvidenceGraph
from .graph_verifier import VerificationReport, verify_answers, verify_facts
from .live import LiveVerifier, StreamingFactWriter

__all__ += ["EvidenceGraph", "VerificationReport", "verify_answers", "verify_facts", "LiveVerifier", "StreamingFactWriter"]
