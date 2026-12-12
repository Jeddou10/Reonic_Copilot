"""Read a mailbox over IMAP and file each new email under the visit it names.

The flow for one email:
1. parse_email: sender, subject, body text, and the attachments the intake accepts (photos, audio, .txt).
2. match_visit: which visit the email is about. Code first ($0): exactly one visit's family name or street
   appears in the email. By default an email that names no visit this way is ignored: not stored, never sent
   to a model, so a normal inbox can be read. With EMAIL_REVIEW_UNMATCHED on, the text model picks a visit
   and quotes the words that name it; code checks every quote is really in the email and names that visit.
   No proof means no visit: the email waits under "Unassigned emails" (flag, never invent).
3. The store keeps the email as submissions (the text, then one per attachment), and the same
   SubmissionProcessor as the website and WhatsApp analyses each one.

The mailbox is opened read-only, so emails stay unread in the inbox. Each email is stored once, by its
Message-ID.
"""
from __future__ import annotations

import email
import hashlib
import html
import imaplib
import logging
import re
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date
from email import policy
from email.utils import parseaddr, parsedate_to_datetime
from pathlib import Path
from typing import Any, Protocol

from pydantic import BaseModel

from copilot.api.submissions import MAX_MEDIA_BYTES, MAX_TEXT_BYTES, InvalidSubmission, Submissions, media_type
from copilot.config import Settings
from copilot.llm import load_prompt

log = logging.getLogger(__name__)

MAX_BODY_CHARS = 8000
MAX_ATTACHMENTS = 10
# Words in a visit name that say nothing about which family it is.
NAME_FILLER = re.compile(r"\b(residence|house|home|family|haus|familie|visit)\b", re.IGNORECASE)
# German streets often start with a word people leave out: "Am Mühlbach 3" is written "Mühlbach 3".
STREET_PREFIX = re.compile(r"^(am|an der|an den|im|in der|in den|auf der|auf dem|zum|zur|beim)\s+", re.IGNORECASE)
QUOTE_MARKS = "\"'“”„‟«»‚‘’` "


@dataclass
class ParsedEmail:
    message_id: str
    sender: str
    subject: str
    body: str
    received_at: str | None = None  # the email's Date header, ISO 8601
    attachments: list[tuple[str, str, bytes]] = field(default_factory=list)  # (type, filename, data)
    skipped: list[str] = field(default_factory=list)

    @property
    def searchable(self) -> str:
        """All words a visit can be matched against."""
        return f"{self.sender}\n{self.subject}\n{self.body}"


class EmailMatch(BaseModel):
    visit_id: str | None
    evidence: list[str]


class Profile(Protocol):
    def __getitem__(self, key: str) -> str: ...


def html_to_text(markup: str) -> str:
    markup = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", markup)
    markup = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>", "\n", markup)
    return html.unescape(re.sub(r"<[^>]+>", " ", markup))


def parse_email(raw: bytes) -> ParsedEmail:
    message = email.message_from_bytes(raw, policy=policy.default)
    message_id = str(message.get("Message-ID") or "").strip() or f"sha256:{hashlib.sha256(raw).hexdigest()}"
    # Plain text first; many mail apps send an empty plain part next to the real HTML one.
    body = ""
    for kind in ("plain", "html"):
        part = message.get_body(preferencelist=(kind,))
        if part is not None and (content := part.get_content()).strip():
            body = content if kind == "plain" else html_to_text(content)
            break
    body = re.sub(r"[ \t]+", " ", re.sub(r"\n\s*\n+", "\n\n", body)).strip()[:MAX_BODY_CHARS]
    parsed = ParsedEmail(message_id=message_id[:500], sender=str(message.get("From") or ""),
                         subject=str(message.get("Subject") or "").strip(), body=body,
                         received_at=_date(message.get("Date")))
    for attachment in message.iter_attachments():
        name = Path(attachment.get_filename() or "attachment").name[:255]
        data = attachment.get_payload(decode=True) or b""
        if not data or len(data) > MAX_MEDIA_BYTES or len(parsed.attachments) >= MAX_ATTACHMENTS:
            parsed.skipped.append(name)
            continue
        if attachment.get_content_type() == "text/plain" or name.lower().endswith(".txt"):
            parsed.attachments.append(("text", name, data))
            continue
        try:
            kind, _, _ = media_type(name, data)
        except InvalidSubmission:
            parsed.skipped.append(name)
            continue
        parsed.attachments.append((kind, name, data))
    return parsed


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text.casefold().replace("ß", "ss")).strip()


def contains(text: str, phrase: str) -> bool:
    phrase = normalize(phrase)
    return bool(phrase) and re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", normalize(text)) is not None


def clues(profile: Profile) -> list[str]:
    """The words that name a visit: its family name ("Becker") and its street ("Lindenweg 24")."""
    family = NAME_FILLER.sub(" ", profile["name"]).strip(" ,-")
    street = profile["address"].split(",")[0].strip()
    short_street = STREET_PREFIX.sub("", street)
    return [clue for clue in dict.fromkeys((family, street, short_street)) if len(clue) >= 4]


def match_by_code(parsed: ParsedEmail, profiles: Sequence[Profile]) -> tuple[str, str] | None:
    hits = {}
    for profile in profiles:
        found = [clue for clue in clues(profile) if contains(parsed.searchable, clue)]
        if found:
            hits[profile["page"]] = found
    if len(hits) != 1:
        return None
    page, found = next(iter(hits.items()))
    return page, "The email names " + " and ".join(f"“{clue}”" for clue in found) + "."


def verify_model_match(parsed: ParsedEmail, profiles: Sequence[Profile], answer: EmailMatch) -> tuple[str, str] | None:
    """Accept the model's visit only when every quote is in the email and one of them names that visit."""
    profile = next((p for p in profiles if p["page"] == answer.visit_id), None)
    # Models sometimes wrap a quote in quotation marks; the words inside are what must be in the email.
    quotes = [quote.strip().strip(QUOTE_MARKS) for quote in answer.evidence if quote.strip().strip(QUOTE_MARKS)]
    if profile is None or not quotes or not all(contains(parsed.searchable, quote) for quote in quotes):
        return None
    # The family name or street words, not "residence" or the town alone.
    words = {word for clue in clues(profile) for word in re.findall(r"\w{4,}", normalize(clue))}
    # A quote word may extend a name word: "the Fischers" names the Fischer family.
    quoted = {word for quote in quotes for word in re.findall(r"\w{4,}", normalize(quote))}
    if not any(said.startswith(word) for said in quoted for word in words):
        return None
    return profile["page"], "The text model matched it on " + ", ".join(f"“{quote}”" for quote in quotes) + "."


def match_visit(parsed: ParsedEmail, profiles: Sequence[Profile],
                ask_model: Callable[[dict], EmailMatch] | None) -> tuple[str | None, str]:
    if not profiles:
        return None, "No visits are known yet: open the visits board once."
    if found := match_by_code(parsed, profiles):
        return found
    if ask_model is None:
        return None, "No visit is named in the email."
    payload = {
        "email": {"from": parsed.sender, "subject": parsed.subject, "body": parsed.body[:4000]},
        "visits": [{"id": p["page"], "name": p["name"], "address": p["address"]} for p in profiles],
    }
    try:
        answer = ask_model(payload)
    except Exception as error:  # noqa: BLE001 - a model failure leaves the email for a person, never lost
        log.warning("Email match by the text model failed (%s)", type(error).__name__)
        return None, "The text model could not be asked; pick the visit by hand."
    if answer.visit_id is None:
        return None, "No visit is named in the email."
    return verify_model_match(parsed, profiles, answer) or (
        None, "The text model's choice is not backed by words in the email; pick the visit by hand.")


def email_parts(parsed: ParsedEmail) -> list[tuple[str, str | None, str | None, bytes | None]]:
    """The submissions one email becomes: its text first, then each attachment."""
    parts: list[tuple[str, str | None, str | None, bytes | None]] = []
    text = "\n\n".join(piece for piece in (parsed.subject, parsed.body) if piece)
    if text:
        parts.append(("text", text.encode()[:MAX_TEXT_BYTES].decode(errors="ignore"), None, None))
    for kind, name, data in parsed.attachments:
        if kind == "text":
            note = data.decode("utf-8-sig", errors="replace")[:MAX_TEXT_BYTES]
            parts.append(("text", note, name, data))
        else:
            parts.append((kind, None, name, data))
    return parts


class EmailIntake:
    """Polls the mailbox in a background thread while the API runs."""

    def __init__(self, settings: Settings, store: Submissions, process: Callable[[str], Any],
                 ask_model: Callable[[dict], EmailMatch] | None, *, imap_factory: Callable[..., Any] = imaplib.IMAP4_SSL):
        self.settings = settings
        self.store = store
        self.process = process
        self.ask_model = ask_model
        self.imap_factory = imap_factory
        self.since = date.fromisoformat(settings.email_since) if settings.email_since else date.today()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def enabled(self) -> bool:
        return bool(self.settings.email_imap_user and self.settings.email_imap_password)

    def start(self) -> None:
        if not self.enabled or self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, name="email-intake", daemon=True)
        self._thread.start()
        log.warning("Email intake: reading %s every %s s (emails since %s)",
                    self.settings.email_imap_folder, self.settings.email_poll_seconds, self.since.isoformat())

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.poll_once()
            except (imaplib.IMAP4.error, OSError) as error:
                log.warning("Email intake could not read the mailbox (%s: %s)", type(error).__name__, error)
            self._stop.wait(self.settings.email_poll_seconds)

    def poll_once(self) -> int:
        """Read the mailbox once; returns how many new emails were stored."""
        stored = 0
        imap = self.imap_factory(self.settings.email_imap_host)
        try:
            password = self.settings.email_imap_password
            if "gmail" in self.settings.email_imap_host:
                password = password.replace(" ", "")  # Google shows app passwords in groups of four
            imap.login(self.settings.email_imap_user, password)
            imap.select(self.settings.email_imap_folder, readonly=True)
            criteria = ["SINCE", self.since.strftime("%d-%b-%Y")]
            if subject := self.settings.email_subject_filter.strip():
                # Gmail filters by subject itself, so other emails are never downloaded.
                criteria += ["SUBJECT", '"' + subject.replace('"', "") + '"']
            _, found = imap.uid("SEARCH", None, *criteria)
            for uid in (found[0] or b"").split():
                _, header = imap.uid("FETCH", uid, "(BODY.PEEK[HEADER.FIELDS (MESSAGE-ID)])")
                message_id = _header_value(header)
                if message_id and self.store.email_seen(message_id):
                    continue
                _, data = imap.uid("FETCH", uid, "(BODY.PEEK[])")
                raw = next((item[1] for item in data if isinstance(item, tuple)), None)
                if raw and self.handle(raw):
                    stored += 1
        finally:
            try:
                imap.logout()
            except (imaplib.IMAP4.error, OSError):
                pass
        return stored

    def handle(self, raw: bytes) -> list[str]:
        """Store and analyse one email. Returns its submission ids ([] if it was stored before)."""
        parsed = parse_email(raw)
        if self.store.email_seen(parsed.message_id):
            return []
        wanted = self.settings.email_subject_filter.strip()
        if wanted and normalize(wanted) not in normalize(parsed.subject):
            self.store.ignore_email(parsed.message_id)
            return []
        parts = email_parts(parsed)
        if not parts:
            return []
        review = self.settings.email_review_unmatched
        page, reason = match_visit(parsed, self.store.profiles(), self.ask_model if review else None)
        if page is None and not review:
            self.store.ignore_email(parsed.message_id)
            return []
        if parsed.skipped:
            reason += " Not read: " + ", ".join(parsed.skipped) + "."
        ids = self.store.receive_email(parsed.message_id, page=page, sender=parseaddr(parsed.sender)[1] or parsed.sender,
                                       subject=parsed.subject, reason=reason, parts=parts, received_at=parsed.received_at)
        log.warning("Email stored under %s (%d parts): %s", page or "Unassigned emails", len(ids), reason)
        for submission in ids:
            try:
                self.process(submission)
            except Exception as error:  # noqa: BLE001 - one failed analysis must not stop the other parts
                log.warning("Email part analysis failed (%s)", type(error).__name__)
        return ids


def _date(value: object) -> str | None:
    try:
        return parsedate_to_datetime(str(value)).isoformat() if value else None
    except (TypeError, ValueError):
        return None


def _header_value(response: list) -> str | None:
    for item in response:
        if isinstance(item, tuple):
            value = email.message_from_bytes(item[1], policy=policy.default).get("Message-ID")
            return str(value).strip() if value else None
    return None


def model_matcher(processor: Any) -> Callable[[dict], EmailMatch]:
    """Ask the intake's text model (the same model and budget as submission analysis)."""
    prompt = load_prompt(Path(__file__).with_name("prompts") / "email_match.md")

    def ask(payload: dict) -> EmailMatch:
        result = processor.llm().text_json(stage="email_match", prompt=prompt, payload=payload,
                                           schema=EmailMatch, max_output_tokens=300)
        return result.parsed

    return ask
