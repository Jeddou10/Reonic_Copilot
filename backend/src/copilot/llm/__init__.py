"""The only module that talks to OpenAI.

Owns: structured outputs (Pydantic), disk cache keyed by request hash, retries, token and cost logging,
budget guard, image downscaling, Langfuse tracing (optional). Rules: .claude/skills/llm-calls/SKILL.md. Task A1.

`LLM.vision_json` for images, `LLM.text_json` for structured text, and `LLM.transcribe_audio` for completed recordings.
"""
from copilot.llm.audio import TranscriptionError
from copilot.llm.cascade import CascadeResult, Rung, Step, run_cascade
from copilot.llm.client import LLM, LLMConfigError, LLMResult
from copilot.llm.cost import BudgetExceeded, CostLog, check_max_usd, max_usd_arg
from copilot.llm.prompts import Prompt, load_prompt
from copilot.llm.tracing import Tracer, context_map

__all__ = ["LLM", "BudgetExceeded", "CascadeResult", "CostLog", "LLMConfigError", "LLMResult", "Prompt", "Rung", "Step",
           "Tracer", "TranscriptionError", "check_max_usd", "context_map", "load_prompt", "max_usd_arg",
           "run_cascade"]
