"""Durable intake shared by the website, WhatsApp and email."""
from __future__ import annotations

import hashlib
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from threading import Lock

import av

from copilot.ingest.photos import check_bytes

MAX_TEXT_BYTES = 64 * 1024
MAX_MEDIA_BYTES = 16 * 1024 * 1024
TOKEN_TTL = 30 * 60
CONNECTED = "Visit connected. You can now send photos, voice notes or text messages."
UNLINKED = "Please start the conversation using the WhatsApp link on the visit page."
INVALID_LINK = "Invalid or expired visit link."
ANALYSIS_FAILED = "Your submission was uploaded, but automatic analysis failed."
# Emails have no browser session: they are kept under one mailbox owner and shown on every session's
# page for their visit. An email that matches no visit waits under the unassigned page.
EMAIL_OWNER = "mailbox"
UNASSIGNED = "_unassigned"

IMAGE_FORMATS = {"jpeg": (".jpg", "image/jpeg"), "png": (".png", "image/png"), "webp": (".webp", "image/webp")}
AUDIO_FORMATS = {
    "ogg": (".ogg", "audio/ogg"), "wav": (".wav", "audio/wav"), "mp3": (".mp3", "audio/mpeg"),
    "flac": (".flac", "audio/flac"), "mov": (".m4a", "audio/mp4"), "matroska": (".webm", "audio/webm"),
}
START_VISIT = re.compile(r"start\s+visit\b", re.IGNORECASE)
VISIT_COMMAND = re.compile(r"start\s+visit\s+([A-Za-z0-9_-]{32})", re.IGNORECASE)
SCHEMA = """
CREATE TABLE IF NOT EXISTS visits (
    id TEXT PRIMARY KEY, owner TEXT NOT NULL, page TEXT NOT NULL,
    token TEXT UNIQUE, token_expires INTEGER,
    UNIQUE (owner, page)
);
CREATE TABLE IF NOT EXISTS senders (
    sender TEXT PRIMARY KEY, visit_id TEXT NOT NULL REFERENCES visits(id)
);
CREATE TABLE IF NOT EXISTS whatsapp_messages (id TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS submissions (
    id TEXT PRIMARY KEY, visit_id TEXT NOT NULL REFERENCES visits(id),
    channel TEXT NOT NULL, type TEXT NOT NULL, text TEXT, media_id TEXT,
    whatsapp_id TEXT UNIQUE REFERENCES whatsapp_messages(id), sender TEXT,
    filename TEXT, extension TEXT, mime TEXT,
    transcript TEXT, analysis TEXT, error TEXT,
    status TEXT NOT NULL DEFAULT 'uploaded', created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS submissions_visit ON submissions(visit_id, created_at);
CREATE TABLE IF NOT EXISTS profiles (
    page TEXT PRIMARY KEY, name TEXT NOT NULL, address TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS emails (
    message_id TEXT PRIMARY KEY, sender TEXT, subject TEXT, received_at TEXT NOT NULL, reason TEXT
);
CREATE TABLE IF NOT EXISTS email_parts (
    submission TEXT PRIMARY KEY REFERENCES submissions(id), message_id TEXT NOT NULL REFERENCES emails(message_id)
);
"""


class InvalidSubmission(ValueError):
    """A submission cannot be accepted."""


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


def audio_container(data: bytes) -> str | None:
    if data.startswith(b"OggS"):
        return "ogg"
    if data.startswith(b"RIFF") and data[8:12] == b"WAVE":
        return "wav"
    if data.startswith(b"fLaC"):
        return "flac"
    if data[4:8] == b"ftyp":
        return "mov"
    if data.startswith(b"\x1a\x45\xdf\xa3") and b"webm" in data[:128]:
        return "matroska"
    if data.startswith(b"ID3") or (len(data) >= 2 and data[0] == 0xFF and data[1] & 0xE0 == 0xE0):
        return "mp3"
    return None


def media_type(name: str, data: bytes, kind: str | None = None) -> tuple[str, str, str]:
    # Validate by content. For a known declared type, do not silently reinterpret invalid bytes.
    if kind != "voice":
        image, reason = check_bytes(data, name)
        if image in IMAGE_FORMATS:
            return "image", *IMAGE_FORMATS[image]
        if kind == "image" or Path(name).suffix.lower() in {".jpg", ".jpeg", ".png", ".webp", ".heic", ".avif"}:
            raise InvalidSubmission(reason or "The photo could not be decoded.")
    if audio_format := audio_container(data):
        try:
            with av.open(BytesIO(data), format=audio_format) as container:
                if container.streams.audio and not container.streams.video:
                    return "voice", *AUDIO_FORMATS[audio_format]
        except (av.FFmpegError, OSError):
            pass
    raise InvalidSubmission("Use a JPEG, PNG or WebP photo, or a supported audio file.")


class Submissions:
    def __init__(self, root: Path, max_bytes: int = MAX_MEDIA_BYTES):
        self.root = root
        self.max_bytes = min(max_bytes, MAX_MEDIA_BYTES)
        self._initialized = False
        self._initialize_lock = Lock()

    @contextmanager
    def database(self, *, write: bool = False):
        with self._initialize_lock:
            if not self._initialized:
                self.root.mkdir(parents=True, exist_ok=True)
                with sqlite3.connect(self.root / "submissions.db") as setup:
                    setup.executescript(SCHEMA)
                    setup.execute(
                        "UPDATE submissions SET status='failed', error=? WHERE status IN ('uploaded','processing')",
                        ("Processing was interrupted. The original is available if it was received.",),
                    )
                setup.close()
                self._initialized = True
        db = sqlite3.connect(self.root / "submissions.db")
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            with db:
                if write:
                    db.execute("BEGIN IMMEDIATE")
                yield db
        finally:
            db.close()

    @staticmethod
    def visit(db: sqlite3.Connection, owner: str, page: str) -> str:
        owner_hash = digest(owner)
        db.execute(
            "INSERT INTO visits (id, owner, page) VALUES (?, ?, ?) ON CONFLICT (owner, page) DO NOTHING",
            (secrets.token_hex(16), owner_hash, page),
        )
        return db.execute("SELECT id FROM visits WHERE owner=? AND page=?", (owner_hash, page)).fetchone()["id"]

    def issue_link(self, owner: str, page: str) -> tuple[str, datetime]:
        token = secrets.token_urlsafe(24)
        expires = int(time.time()) + TOKEN_TTL
        with self.database(write=True) as db:
            visit = self.visit(db, owner, page)
            db.execute("UPDATE visits SET token=?, token_expires=? WHERE id=?", (digest(token), expires, visit))
        return token, datetime.fromtimestamp(expires, tz=UTC)

    def receive_whatsapp(self, message_id: str, sender: str, kind: str, *, text: str | None = None,
                         media_id: str | None = None) -> tuple[str | None, str | None]:
        sender = digest(sender)
        with self.database(write=True) as db:
            if not db.execute("INSERT OR IGNORE INTO whatsapp_messages VALUES (?)", (message_id,)).rowcount:
                return None, None
            note = (text or "").strip()
            if kind == "text" and START_VISIT.match(note):
                command = VISIT_COMMAND.fullmatch(note)
                link = db.execute(
                    "SELECT id FROM visits WHERE token=? AND token_expires>?",
                    (digest(command[1]), int(time.time())),
                ).fetchone() if command else None
                if link is None:
                    return None, INVALID_LINK
                db.execute("UPDATE visits SET token=NULL, token_expires=NULL WHERE id=?", (link["id"],))
                db.execute("INSERT INTO senders VALUES (?, ?) ON CONFLICT (sender) DO UPDATE SET visit_id=excluded.visit_id",
                           (sender, link["id"]))
                return None, CONNECTED
            active = db.execute("SELECT visit_id FROM senders WHERE sender=?", (sender,)).fetchone()
            if active is None:
                return None, UNLINKED
            submission = self.insert(db, active["visit_id"], "whatsapp", kind, text, media_id, message_id, sender)
        return submission, None

    @staticmethod
    def insert(db, visit, channel, kind, text, media_id=None, message_id=None, sender=None) -> str:
        submission = secrets.token_hex(16)
        db.execute("""INSERT INTO submissions (id, visit_id, channel, type, text, media_id, whatsapp_id, sender, created_at)
                      VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                   (submission, visit, channel, kind, text, media_id, message_id, sender, utc_now()))
        return submission

    def add_website(self, owner: str, page: str, *, text: str | None, filename: str | None,
                    data: bytes | None) -> str:
        kind = "text"
        media = None
        if data is not None:
            filename = (filename or "upload").replace("\\", "/").rsplit("/", 1)[-1][:255]
            self.check_size(data)
            if filename.lower().endswith(".txt"):
                try:
                    text = data.decode("utf-8-sig")
                except UnicodeDecodeError as exc:
                    raise InvalidSubmission("Save the text note as UTF-8.") from exc
                media = (filename, ".txt", "text/plain", data)
            else:
                kind, ext, mime = media_type(filename, data)
                media = (filename, ext, mime, data)
        if kind == "text" and (not text or not text.strip() or len(text.encode()) > MAX_TEXT_BYTES):
            raise InvalidSubmission("Enter a nonempty note of at most 64 KiB.")
        with self.database(write=True) as db:
            submission = self.insert(db, self.visit(db, owner, page), "website", kind, text)
            if media:
                self.write_media(db, submission, *media)
        return submission

    def check_size(self, data: bytes) -> None:
        if not data or len(data) > self.max_bytes:
            raise InvalidSubmission("The media is empty or exceeds the file size limit.")

    def save_media(self, submission: str, filename: str, data: bytes) -> None:
        self.check_size(data)
        row = self.get(submission)
        _, ext, mime = media_type(filename, data, row["type"])
        with self.database(write=True) as db:
            self.write_media(db, submission, filename, ext, mime, data)

    def write_media(self, db: sqlite3.Connection, submission: str, filename: str,
                    ext: str, mime: str, data: bytes) -> None:
        target = self.root / (submission + ext)
        temporary = target.with_suffix(".tmp")
        temporary.write_bytes(data)
        temporary.replace(target)
        db.execute("UPDATE submissions SET filename=?, extension=?, mime=? WHERE id=?",
                   (filename, ext, mime, submission))

    def get(self, submission: str) -> sqlite3.Row | None:
        with self.database() as db:
            return db.execute("SELECT * FROM submissions WHERE id=?", (submission,)).fetchone()

    def list(self, owner: str, page: str) -> list[sqlite3.Row]:
        with self.database() as db:
            return db.execute("""SELECT s.* FROM submissions s JOIN visits v ON s.visit_id=v.id
                                 WHERE v.page=? AND v.owner IN (?, ?) ORDER BY s.created_at, s.rowid""",
                              (page, digest(owner), digest(EMAIL_OWNER))).fetchall()

    def media_path(self, row: sqlite3.Row) -> Path | None:
        return self.root / (row["id"] + row["extension"]) if row["extension"] else None

    def private_media(self, owner: str, page: str, submission: str) -> sqlite3.Row | None:
        with self.database() as db:
            return db.execute("""SELECT s.* FROM submissions s JOIN visits v ON s.visit_id=v.id
                                 WHERE v.owner IN (?, ?) AND v.page=? AND s.id=? AND s.extension IS NOT NULL""",
                              (digest(owner), digest(EMAIL_OWNER), page, submission)).fetchone()

    def start(self, submission: str) -> bool:
        with self.database(write=True) as db:
            return bool(db.execute(
                "UPDATE submissions SET status='processing' WHERE id=? AND status='uploaded'", (submission,),
            ).rowcount)

    def save_transcript(self, submission: str, transcript: str) -> None:
        with self.database(write=True) as db:
            db.execute("UPDATE submissions SET transcript=? WHERE id=?", (transcript, submission))

    def finish(self, submission: str, analysis: str) -> None:
        with self.database(write=True) as db:
            db.execute("UPDATE submissions SET status='ready', analysis=? WHERE id=?", (analysis, submission))

    def fail(self, submission: str, reason: str) -> None:
        with self.database(write=True) as db:
            db.execute("UPDATE submissions SET status='failed', error=? WHERE id=?", (reason, submission))

    # ---- email ----

    def save_profile(self, page: str, name: str, address: str) -> None:
        """Remember a visit's name and address, so an email can be matched to it."""
        with self.database(write=True) as db:
            db.execute("""INSERT INTO profiles VALUES (?, ?, ?, ?) ON CONFLICT (page) DO UPDATE
                          SET name=excluded.name, address=excluded.address, updated_at=excluded.updated_at""",
                       (page, name[:200], address[:300], utc_now()))

    def profiles(self) -> list[sqlite3.Row]:
        with self.database() as db:
            return db.execute("SELECT page, name, address FROM profiles ORDER BY page").fetchall()

    def email_seen(self, message_id: str) -> bool:
        with self.database() as db:
            return db.execute("SELECT 1 FROM emails WHERE message_id=?", (message_id,)).fetchone() is not None

    def ignore_email(self, message_id: str) -> None:
        """Remember an email that named no visit, so it is not read again. Nothing else is kept."""
        with self.database(write=True) as db:
            db.execute("INSERT OR IGNORE INTO emails VALUES (?, '', '', ?, 'ignored')", (message_id, utc_now()))

    def receive_email(self, message_id: str, *, page: str | None, sender: str, subject: str, reason: str,
                      parts: list[tuple[str, str | None, str | None, bytes | None]],
                      received_at: str | None = None) -> list[str]:
        """Store one email as submissions: parts are (type, text, filename, data). Returns their ids,
        or [] when this email was stored before. page None keeps it for manual assignment."""
        ids = []
        with self.database(write=True) as db:
            if not db.execute("INSERT OR IGNORE INTO emails VALUES (?, ?, ?, ?, ?)",
                              (message_id, sender[:300], subject[:300], received_at or utc_now(), reason[:500])).rowcount:
                return []
            visit = self.visit(db, EMAIL_OWNER, page or UNASSIGNED)
            for kind, text, filename, data in parts:
                submission = self.insert(db, visit, "email", kind, text)
                db.execute("INSERT INTO email_parts VALUES (?, ?)", (submission, message_id))
                if data is not None:
                    if kind == "text":
                        ext, mime = ".txt", "text/plain"
                    else:
                        _, ext, mime = media_type(filename or "attachment", data, kind)
                    self.write_media(db, submission, filename or "attachment", ext, mime, data)
                ids.append(submission)
        return ids

    def unassigned_emails(self) -> list[dict]:
        """Emails that matched no visit, newest first, with their parts."""
        with self.database() as db:
            rows = db.execute("""SELECT e.*, s.id AS part, s.type, s.text, s.filename FROM emails e
                                 JOIN email_parts p ON p.message_id=e.message_id
                                 JOIN submissions s ON s.id=p.submission JOIN visits v ON s.visit_id=v.id
                                 WHERE v.owner=? AND v.page=? ORDER BY e.received_at DESC, s.rowid""",
                              (digest(EMAIL_OWNER), UNASSIGNED)).fetchall()
        emails: dict[str, dict] = {}
        for row in rows:
            email = emails.setdefault(row["message_id"], {
                "id": digest(row["message_id"])[:32], "sender": row["sender"], "subject": row["subject"],
                "received_at": row["received_at"], "reason": row["reason"], "parts": []})
            email["parts"].append({"type": row["type"], "text": row["text"], "filename": row["filename"]})
        return list(emails.values())

    def assign_email(self, email_id: str, page: str) -> int:
        """Move an unassigned email (id from unassigned_emails) to a visit. Returns the parts moved."""
        with self.database(write=True) as db:
            message = next((row["message_id"] for row in db.execute("SELECT message_id FROM emails")
                            if digest(row["message_id"])[:32] == email_id), None)
            if message is None:
                return 0
            visit = self.visit(db, EMAIL_OWNER, page)
            unassigned = self.visit(db, EMAIL_OWNER, UNASSIGNED)
            moved = db.execute("""UPDATE submissions SET visit_id=? WHERE visit_id=? AND id IN
                                  (SELECT submission FROM email_parts WHERE message_id=?)""",
                               (visit, unassigned, message)).rowcount
            db.execute("UPDATE emails SET reason=? WHERE message_id=?", (f"Assigned by hand to {page}.", message))
            return moved
