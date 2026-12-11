# backend/AGENTS.md

Python 3.11, managed with uv. Read the root `AGENTS.md` first.

- Install: `uv sync` (from this folder). Run tests: `uv run pytest`. Lint: `uv run ruff check .`
- Package: `src/copilot/`, one subpackage per pipeline stage (see each `__init__.py` docstring and `docs/ARCHITECTURE.md`).
- Settings: `copilot.config.settings`; never read env vars or hardcode model names elsewhere.
- Data shapes: Pydantic models that mirror `contracts/*.schema.json`. Change both together.
- LLM calls only via `copilot.llm` (skill `llm-calls`). Unit tests must not hit the network; mark real-model tests with `@pytest.mark.llm`.
- Prompts: `src/copilot/<stage>/prompts/<name>.md`, versioned, small and focused.
- Each stage exposes a pure function `run(input) -> output` so it can be tested and replayed alone.
- Fact Store (`copilot.fusion`): extractors write with `FactStore.record_fact`, later stages read claims, questions and item drafts. Never build `Fact`/`Claim` objects by hand. Skill `fact-store`.
- Save intermediate outputs of every run to `out/runs/` for debugging and the demo.
- New or finished feature: update its points in `docs/project_map/map.json` with a `detect` rule (a grep for the function, a test count) so the map can prove it. Skill `code-chart`.
- Git: work on a task branch and open a pull request; never commit to `main` (root `AGENTS.md`, section 7).
