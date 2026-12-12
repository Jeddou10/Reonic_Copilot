"""Email intake: parse, match to a visit (code first, model checked by code), store, assign, poll."""
from __future__ import annotations

import json
from email.message import EmailMessage
from io import BytesIO
from pathlib import Path

import jsonschema
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from copilot.api.email_intake import EmailIntake, EmailMatch, email_parts, match_visit, parse_email
from copilot.api.input_routes import input_router
from copilot.api.submissions import Submissions
from copilot.config import Settings

PROFILES = [
    {"page": "becker", "name": "Becker residence", "address": "Lindenweg 24, Munich"},
    {"page": "fischer", "name": "Fischer residence", "address": "Ahornstraße 7, Freising"},
]


def png() -> bytes:
    buffer = BytesIO()
    Image.new("RGB", (64, 48), (120, 140, 160)).save(buffer, format="PNG")
    return buffer.getvalue()


def make_email(body: str, *, subject: str = "Site visit", message_id: str = "<m1@example.test>",
               html: bool = False, attachments: tuple = ()) -> bytes:
    message = EmailMessage()
    message["From"] = "Homeowner <owner@example.test>"
    message["To"] = "installer@example.test"
    message["Subject"] = subject
    message["Message-ID"] = message_id
    if html:
        message.set_content("")
        message.add_alternative(f"<html><body><p>{body}</p><script>x()</script></body></html>", subtype="html")
    else:
        message.set_content(body)
    for name, data, maintype, subtype in attachments:
        message.add_attachment(data, maintype=maintype, subtype=subtype, filename=name)
    return message.as_bytes()


def settings(tmp_path, **extra) -> Settings:
    return Settings(_env_file=None, copilot_cache_dir=tmp_path / "cache", openai_api_key="", **extra)


def test_parse_reads_text_html_and_only_supported_attachments():
    raw = make_email("Meter cabinet is in the cellar.", attachments=(
        ("meter.png", png(), "image", "png"), ("notes.txt", b"Fuse 63 A", "text", "plain"),
        ("contract.pdf", b"%PDF-1.4 fake", "application", "pdf")))
    parsed = parse_email(raw)
    assert parsed.message_id == "<m1@example.test>"
    assert parsed.body == "Meter cabinet is in the cellar."
    assert [(kind, name) for kind, name, _ in parsed.attachments] == [("image", "meter.png"), ("text", "notes.txt")]
    assert parsed.skipped == ["contract.pdf"]
    assert [part[0] for part in email_parts(parsed)] == ["text", "image", "text"]
    html_only = parse_email(make_email("Heating&nbsp;in the <b>basement</b>", html=True))
    assert "Heating in the basement" in html_only.body.replace("\xa0", " ") and "x()" not in html_only.body


def test_code_match_needs_exactly_one_visit_named():
    becker = parse_email(make_email("Photos from Lindenweg 24 as promised."))
    assert match_visit(becker, PROFILES, None)[0] == "becker"
    # "ß" and "ss" are the same street.
    assert match_visit(parse_email(make_email("We live at Ahornstrasse 7.")), PROFILES, None)[0] == "fischer"
    both = parse_email(make_email("Becker and Fischer both asked about heat pumps."))
    assert match_visit(both, PROFILES, None) == (None, "No visit is named in the email.")
    # A word inside another word does not count ("Beckerstraße" is not the Becker family).
    assert match_visit(parse_email(make_email("Shop on Beckerstraße.")), PROFILES, None)[0] is None


def test_model_match_is_kept_only_with_quotes_that_name_the_visit():
    # "the Fischers" is no exact name match for the code, so the model is asked.
    parsed = parse_email(make_email("Photos from the Fischers' house in Freising."))
    answer = lambda visit, *quotes: (lambda payload: EmailMatch(visit_id=visit, evidence=list(quotes)))
    assert match_visit(parsed, PROFILES, answer("fischer", "the Fischers"))[0] == "fischer"
    # The town alone does not name a family or a street.
    assert match_visit(parsed, PROFILES, answer("fischer", "Freising"))[0] is None
    # A quote that is not in the email is invented: rejected.
    invented = match_visit(parsed, PROFILES, answer("fischer", "Ahornstraße 7"))
    assert invented[0] is None and "not backed" in invented[1]
    assert match_visit(parsed, PROFILES, answer(None))[0] is None
    assert match_visit(parsed, PROFILES, answer("nowhere", "the Fischers"))[0] is None
    assert match_visit(parsed, PROFILES, lambda payload: 1 / 0)[0] is None  # model failure: unassigned


def test_model_is_asked_only_when_the_code_finds_no_single_visit():
    asked = []
    ask = lambda payload: asked.append(payload) or EmailMatch(visit_id=None, evidence=[])
    match_visit(parse_email(make_email("Lindenweg 24, photos attached.")), PROFILES, ask)
    assert asked == []
    match_visit(parse_email(make_email("Becker and Fischer both asked about heat pumps.")), PROFILES, ask)
    assert len(asked) == 1 and [visit["id"] for visit in asked[0]["visits"]] == ["becker", "fischer"]


def test_stored_email_is_visible_on_every_session_and_can_be_assigned(tmp_path):
    store = Submissions(tmp_path)
    intake = EmailIntake(settings(tmp_path, email_since="2026-12-01", email_review_unmatched=True), store,
                         lambda submission: None, None)
    for profile in PROFILES:
        store.save_profile(profile["page"], profile["name"], profile["address"])
    ids = intake.handle(make_email("Becker here: the heating is in the basement.",
                                   attachments=(("cellar.png", png(), "image", "png"),)))
    assert len(ids) == 2
    assert intake.handle(make_email("Becker here: the heating is in the basement.")) == []  # same Message-ID
    for session in ("session-a" * 5, "session-b" * 5):
        rows = store.list(session, "becker")
        assert [(row["channel"], row["type"]) for row in rows] == [("email", "text"), ("email", "image")]
    assert store.private_media("session-a" * 5, "becker", ids[1]) is not None
    # An email that names no visit waits, then moves with all its parts.
    intake.handle(make_email("Here are the photos.", message_id="<m2@example.test>",
                             attachments=(("a.png", png(), "image", "png"),)))
    waiting = store.unassigned_emails()
    assert len(waiting) == 1 and [part["type"] for part in waiting[0]["parts"]] == ["text", "image"]
    assert store.assign_email(waiting[0]["id"], "fischer") == 2
    assert store.unassigned_emails() == []
    assert len(store.list("anyone" * 8, "fischer")) == 2


class FakeImap:
    def __init__(self, messages: dict[bytes, bytes]):
        self.messages = messages
        self.calls = []

    def __call__(self, host):
        self.calls.append(("connect", host))
        return self

    def login(self, user, password):
        self.calls.append(("login", user))

    def select(self, folder, readonly=False):
        self.calls.append(("select", folder, readonly))

    def uid(self, command, *args):
        if command == "SEARCH":
            self.calls.append(("search", *args[1:]))
            return "OK", [b" ".join(self.messages)]
        uid, what = args
        raw = self.messages[uid]
        if "HEADER.FIELDS" in what:
            header = raw.split(b"\n\n", 1)[0].split(b"\r\n\r\n", 1)[0]
            message_id = next(line for line in header.splitlines() if line.lower().startswith(b"message-id"))
            return "OK", [(b"1 (BODY[HEADER] {1}", message_id + b"\r\n\r\n"), b")"]
        return "OK", [(b"1 (BODY[] {1}", raw), b")"]

    def logout(self):
        self.calls.append(("logout",))


def test_poll_reads_the_mailbox_read_only_and_stores_each_email_once(tmp_path):
    store = Submissions(tmp_path)
    store.save_profile("becker", "Becker residence", "Lindenweg 24, Munich")
    analysed = []
    imap = FakeImap({b"1": make_email("Lindenweg 24: meter photo follows."),
                     b"2": make_email("No address here.", message_id="<m2@example.test>")})
    intake = EmailIntake(settings(tmp_path, email_imap_user="me@example.test", email_imap_password="app-password",
                                  email_since="2026-12-12", email_review_unmatched=True), store, analysed.append, None,
                         imap_factory=imap)
    assert intake.enabled
    assert intake.poll_once() == 2
    assert intake.poll_once() == 0
    assert ("select", "INBOX", True) in imap.calls and ("search", "SINCE", "12-Dec-2026") in imap.calls
    assert len(analysed) == 2
    assert len(store.list("x" * 43, "becker")) == 1 and len(store.unassigned_emails()) == 1


def test_routes_save_profiles_list_and_assign_emails(tmp_path):
    store = Submissions(tmp_path)
    config = settings(tmp_path, email_imap_user="me@example.test", email_imap_password="app-password",
                      email_review_unmatched=True)
    app = FastAPI()
    app.include_router(input_router(store, config, lambda submission: ""))
    client = TestClient(app)
    assert client.get("/api/input/email/unassigned").status_code == 401
    assert client.post("/api/input/session").status_code == 204
    assert client.post("/api/input/visits/becker/profile",
                       json={"name": "Becker residence", "address": "Lindenweg 24, Munich"}).status_code == 204
    assert [row["page"] for row in store.profiles()] == ["becker"]
    EmailIntake(config, store, lambda submission: None, None).handle(make_email("Photos attached."))
    listed = client.get("/api/input/email/unassigned").json()
    assert listed["enabled"] is True and len(listed["emails"]) == 1
    schema = Path(__file__).resolve().parents[2] / "contracts" / "email_unassigned.schema.json"
    jsonschema.validate(listed, json.loads(schema.read_text(encoding="utf-8")))
    # Unmatched emails are never served as a visit page.
    assert client.get("/api/input/visits/_unassigned/submissions").status_code == 404
    email_id = listed["emails"][0]["id"]
    assert client.post(f"/api/input/email/{email_id}/assign", json={"page": "becker"}).json()["moved"] == 1
    assert client.post(f"/api/input/email/{email_id}/assign", json={"page": "becker"}).status_code == 404
    assert [row["channel"] for row in client.get("/api/input/visits/becker/submissions").json()["submissions"]] == ["email"]


def test_default_ignores_emails_that_name_no_visit_and_never_asks_the_model(tmp_path):
    store = Submissions(tmp_path)
    store.save_profile("becker", "Becker residence", "Lindenweg 24, Munich")
    asked, analysed = [], []
    imap = FakeImap({b"1": make_email("Lindenweg 24: meter photo follows."),
                     b"2": make_email("Your bank statement is ready.", message_id="<bank@example.test>")})
    intake = EmailIntake(settings(tmp_path, email_imap_user="me@example.test", email_imap_password="app-password"),
                         store, analysed.append, lambda payload: asked.append(payload), imap_factory=imap)
    assert intake.poll_once() == 1
    assert asked == [] and len(analysed) == 1
    assert store.unassigned_emails() == []
    assert intake.poll_once() == 0  # the ignored email is remembered, not read again
    with store.database() as db:
        ignored = db.execute("SELECT * FROM emails WHERE message_id='<bank@example.test>'").fetchone()
    assert ignored["sender"] == "" and ignored["subject"] == ""  # nothing about it is kept


def test_subject_filter_reads_only_reonic_inquiries(tmp_path):
    store = Submissions(tmp_path)
    store.save_profile("becker", "Becker residence", "Lindenweg 24, Munich")
    imap = FakeImap({b"1": make_email("Lindenweg 24: meter photo.", subject="Reonic inquiry - meter"),
                     b"2": make_email("Lindenweg 24 party on Friday!", subject="Party", message_id="<p@example.test>")})
    intake = EmailIntake(settings(tmp_path, email_imap_user="me@example.test", email_imap_password="app-password",
                                  email_subject_filter="Reonic inquiry"), store, lambda submission: None, None,
                         imap_factory=imap)
    # The fake server ignores the search filter, so this also checks the code's own subject check.
    assert intake.poll_once() == 1
    assert ("search", "SINCE", intake.since.strftime("%d-%b-%Y"), "SUBJECT", '"Reonic inquiry"') in imap.calls
    assert [row["text"].split("\n")[0] for row in store.list("x" * 43, "becker")] == ["Reonic inquiry - meter"]


def test_street_without_its_leading_word_and_quoted_model_evidence():
    profiles = PROFILES + [{"page": "hoffmann", "name": "Hoffmann residence", "address": "Am Mühlbach 3, Dachau"}]
    parsed = parse_email(make_email("Roof should be replaced.", subject="Reonic inquiry: photos from Mühlbach 3, Dachau"))
    # "Mühlbach 3" names "Am Mühlbach 3": matched by code, no model call.
    assert match_visit(parsed, profiles, lambda payload: 1 / 0) == ("hoffmann", "The email names “Mühlbach 3”.")
    # The real answer a model gave, with quotation marks around the quote, is accepted.
    renamed = [dict(profiles[0]), dict(profiles[1]), {"page": "hoffmann", "name": "H. residence", "address": "Am Mühlbach 30, Dachau"}]
    answer = EmailMatch(visit_id="hoffmann", evidence=['"Mühlbach 3, Dachau"'])
    assert match_visit(parsed, renamed, lambda payload: answer)[0] == "hoffmann"


def test_received_at_is_the_email_date_header():
    message = EmailMessage()
    message["From"], message["Subject"], message["Message-ID"] = "a@example.test", "Reonic inquiry", "<d@example.test>"
    message["Date"] = "Sat, 12 Dec 2026 20:46:00 +0100"
    message.set_content("Lindenweg 24")
    assert parse_email(message.as_bytes()).received_at == "2026-12-12T20:46:00+01:00"
    assert parse_email(make_email("no date")).received_at is None
