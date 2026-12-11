"""The only module that talks to OpenAI.

Owns: structured outputs (Pydantic), disk cache keyed by request hash, retries, token and cost logging,
budget guard, image downscaling, Langfuse tracing (optional). Rules: .claude/skills/llm-calls/SKILL.md. Task A1.

Minimal slice (A1-min): `LLM.vision_json` for one image + prompt -> Pydantic object. Text and speech calls are
added the same way when a stage needs them.
"""
from copilot.llm.cascade import CascadeResult, Rung, Step, run_cascade
from copilot.llm.client import LLM, LLMConfigError, LLMResult
from copilot.llm.cost import BudgetExceeded, CostLog
from copilot.llm.prompts import Prompt, load_prompt
from copilot.llm.tracing import Tracer

__all__ = ["LLM", "BudgetExceeded", "CascadeResult", "CostLog", "LLMConfigError", "LLMResult", "Prompt", "Rung", "Step",
           "Tracer", "load_prompt", "run_cascade"]
