"""Settings from .env at the repository root. Model names are never hardcoded elsewhere."""
from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", env_file_encoding="utf-8", extra="ignore")

    openai_api_key: str = ""
    copilot_vision_model: str = ""
    copilot_text_model: str = ""
    copilot_stt_model: str = ""
    copilot_stt_price_per_min: float = 0.0
    # USD per 1M tokens for the configured models, copied from the OpenAI pricing page. Without them the cost
    # of a call is unknown, so the LLM wrapper refuses uncached calls (fail closed on the budget).
    copilot_vision_price_in_per_m: float = 0.0
    copilot_vision_price_out_per_m: float = 0.0
    copilot_text_price_in_per_m: float = 0.0
    copilot_text_price_out_per_m: float = 0.0
    copilot_text_max_output_tokens: int = 16000
    """Output cap for structured text calls. Reasoning tokens count against it; a cut-off answer is paid but not
    cached, so a cap that is too low makes every rerun pay again."""
    # User decision 12 Dec evening: no upper limit on spend. Unset (the default) = no budget guard; the cost log
    # still records every call. A number sets a limit again (0 = cached answers only, as the eval uses).
    copilot_budget_usd: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    # The cost log lives on each laptop, so the guard only sees local spend.
    copilot_machine_budget_usd: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    copilot_temperature: float | None = None
    """Sent only when set: some models reject a temperature parameter."""
    copilot_vision_reasoning_effort: Literal["none", "minimal", "low", "medium", "high", "xhigh"] | None = None
    """Reasoning effort for the vision model, sent only when set (reasoning models only). Chosen by measurement."""
    # Strong vision model for critical decisions (inspector, missing-photo double-check, retake confirmation).
    copilot_vision_strong_model: str = ""
    copilot_vision_strong_price_in_per_m: float = 0.0
    copilot_vision_strong_price_out_per_m: float = 0.0
    copilot_vision_strong_reasoning_effort: Literal["none", "minimal", "low", "medium", "high", "xhigh"] | None = None
    copilot_cache_dir: Path = REPO_ROOT / ".cache" / "llm"

    # Langfuse tracing of pipeline model calls (copilot.llm.tracing). Off unless both keys are set. Use the same
    # Langfuse project as the Claude Code plugin, so agent sessions and pipeline runs sit side by side.
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_base_url: str = "https://cloud.langfuse.com"
    langfuse_user_id: str = ""
    """Who ran the pipeline (first name is enough), shown as the user on each trace."""
    langfuse_environment: str = "development"
    """Langfuse environment of every trace (lowercase, e.g. development, demo), so test runs stay out of demo views."""
    copilot_tracing: bool = True
    """Kill switch: COPILOT_TRACING=0 turns tracing off even when keys are set."""
    copilot_trace_images: bool = True
    """Upload the downscaled photo with each vision trace. All test data is fictional; set 0 to send names only."""
    copilot_trace_text: bool = True
    """Send transcript text to Langfuse: the payload and parsed output of each text call (transcript windows, quotes)
    and the transcript of each voice note. All test data is fictional; set 0 for real customer data, then traces keep
    only sizes, tokens, cost, latency, model and prompt version."""

    # API (copilot.api, task A5). User decision 12 Dec: spending is open unless the person running the server caps it.
    copilot_api_max_usd: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    """The most one API run or edit may spend. Unset (None) = open: no per-run cap (and with COPILOT_BUDGET_USD /
    COPILOT_MACHINE_BUDGET_USD unset, no limit at all). A number > 0 is the cap (a request above it gets 422).
    0 = off: cached answers only, a request asking to spend gets 403."""
    copilot_voice_note_max_seconds: int = Field(default=120, ge=1, le=600)
    copilot_voice_note_stt_model: str = ""
    copilot_voice_note_stt_price_per_min: float = Field(default=0.0, ge=0, allow_inf_nan=False)
    copilot_api_voice_note_max_usd: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    """Optional cap for voice notes only. Unset inherits the normal API allowance (open by default)."""
    copilot_api_cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    """Comma-separated browser origins allowed to call the API (the Node UI); no credentials are sent."""
    copilot_api_max_file_mb: float = Field(default=25.0, gt=0, allow_inf_nan=False)
    """Largest single uploaded file (413 above it)."""
    copilot_api_max_upload_mb: float = Field(default=300.0, gt=0, allow_inf_nan=False)
    """Largest request body, all files together (413 above it)."""

    # Shared website and WhatsApp intake. These model overrides only affect intake.
    openai_model: str = ""
    openai_transcription_model: str = ""
    copilot_input_max_usd: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    """Most the intake (website, WhatsApp, email submissions) may spend. Unset = open; 0 = cached answers only."""
    copilot_input_price_in_per_m: float = Field(default=0.0, ge=0, allow_inf_nan=False)
    copilot_input_price_out_per_m: float = Field(default=0.0, ge=0, allow_inf_nan=False)
    whatsapp_access_token: str = Field(default="", repr=False)
    whatsapp_phone_number_id: str = ""
    whatsapp_business_number: str = ""
    whatsapp_verify_token: str = Field(default="", repr=False)
    whatsapp_app_secret: str = Field(default="", repr=False)
    whatsapp_api_version: str = ""
    # Email intake: the server reads this mailbox over IMAP (for Gmail, an app password) and files each new
    # email under the visit it names. Empty user or password switches it off.
    email_imap_host: str = "imap.gmail.com"
    email_imap_user: str = ""
    email_imap_password: str = Field(default="", repr=False)
    email_imap_folder: str = "INBOX"
    email_poll_seconds: int = Field(default=30, ge=10)
    # Only emails received on or after this day (YYYY-MM-DD) are read; empty means the day the server starts.
    email_since: str = ""
    # Off (default): an email that names no visit is ignored, not stored, never sent to a model, so a normal
    # inbox can be read. On: such emails go to the text model, then wait under "Unassigned emails".
    email_review_unmatched: bool = False
    # Only emails whose subject contains this text (any case) are read, e.g. "Reonic inquiry". Empty = all.
    email_subject_filter: str = ""
    public_base_url: str = ""

    @property
    def api_cors_origins(self) -> list[str]:
        return [o.strip() for o in self.copilot_api_cors_origins.split(",") if o.strip()]

    @model_validator(mode="before")
    @classmethod
    def _blank_means_default(cls, data):
        """`KEY=` with nothing after it (as copied from .env.example) keeps the default instead of failing."""
        if isinstance(data, dict):
            return {k: v for k, v in data.items() if not (isinstance(v, str) and v.strip() == "")}
        return data

    @field_validator("copilot_cache_dir")
    @classmethod
    def _repo_relative(cls, v: Path) -> Path:
        """A relative path in .env is relative to the repo root, not to wherever the command runs."""
        return v if v.is_absolute() else REPO_ROOT / v

    @field_validator("copilot_vision_price_in_per_m", "copilot_vision_price_out_per_m", "copilot_text_price_in_per_m",
                     "copilot_text_price_out_per_m", "copilot_vision_strong_price_in_per_m",
                      "copilot_vision_strong_price_out_per_m", "copilot_stt_price_per_min", mode="before")
    @classmethod
    def _empty_price_is_unset(cls, v):
        return 0.0 if v in ("", None) else v

    @field_validator("copilot_temperature", "copilot_vision_reasoning_effort", "copilot_vision_strong_reasoning_effort",
                     mode="before")
    @classmethod
    def _empty_is_none(cls, v):
        return None if v in ("", None) else v

    data_raw: Path = REPO_ROOT / "data" / "raw"
    data_catalog: Path = REPO_ROOT / "data" / "catalog"
    testcases: Path = REPO_ROOT / "data" / "testcases"
    runs_dir: Path = REPO_ROOT / "out" / "runs"


def spend_limit(cfg: Settings) -> float | None:
    """The budget guard's limit: the smaller of COPILOT_BUDGET_USD and COPILOT_MACHINE_BUDGET_USD, or None (no
    limit) when neither is set."""
    limits = [v for v in (cfg.copilot_budget_usd, cfg.copilot_machine_budget_usd) if v is not None]
    return min(limits) if limits else None


def lowered(limit: float | None, ceiling: float) -> float:
    """A machine budget lowered to `ceiling` for one operation (a run cap, a note cap); no limit -> the ceiling."""
    return ceiling if limit is None else min(limit, ceiling)


settings = Settings()
