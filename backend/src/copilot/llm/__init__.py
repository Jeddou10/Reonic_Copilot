"""The only module that talks to OpenAI.

Owns: structured outputs (Pydantic), disk cache keyed by request hash, retries, token and cost logging,
budget guard, image downscaling. Rules: .claude/skills/llm-calls/SKILL.md. Task A1."""
