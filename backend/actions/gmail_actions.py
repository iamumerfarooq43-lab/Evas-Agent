"""
actions/gmail_actions.py

Gmail through the web app in the agent's Chrome window:
  * list inbox / unread / starred / sent / important / drafts / spam
  * search mail with Gmail search syntax
  * open and read an email by its number in the last list
  * compose an email (to, cc, subject, body) — it is only SENT after the user
    confirms by voice or text ("yes, send it").

Sign in to Gmail once in the agent's Chrome window; the session is remembered.
The agent never types your password.
"""

import json
import re
from urllib.parse import quote_plus, urlencode

from playwright.sync_api import Error as PlaywrightError, Page

from pathlib import Path

from actions import confirmation, gmail_api, google_auth
from actions.browser_session import get_page, goto
from config import settings
from utils.helpers import truncate
from utils.logger import logger

TAB = "gmail"
_EMAIL_RE = re.compile(r"^[\w.+'-]+@[\w-]+(?:\.[\w-]+)+$")
_FOLDERS = {
    "inbox": "#inbox",
    "unread": "#search/is%3Aunread+in%3Ainbox",
    "starred": "#starred",
    "sent": "#sent",
    "important": "#imp",
    "drafts": "#drafts",
    "spam": "#spam",
    "all": "#all",
}

_ROWS_JS = """
(limit) => {
  const rows = [...document.querySelectorAll('tr.zA')].filter(r => r.offsetParent !== null);
  return rows.slice(0, limit).map(r => {
    const sender = r.querySelector('.yW span[email], .yW span[name], .yX span[email]');
    const subject = r.querySelector('.bog, .bqe');
    const snippet = r.querySelector('.y2');
    const date = r.querySelector('td.xW span[title], td.xW span');
    return {
      unread: r.classList.contains('zE'),
      sender: sender ? (sender.getAttribute('name') || sender.innerText).trim() : '',
      email: sender ? (sender.getAttribute('email') || '') : '',
      subject: subject ? subject.innerText.trim() : '(no subject)',
      snippet: snippet ? snippet.innerText.replace(/^\\s*[-–]\\s*/, '').trim() : '',
      date: date ? (date.getAttribute('title') || date.innerText).trim() : '',
    };
  });
}
"""
_OPEN_EMAIL_JS = """
() => {
  const visible = sel => [...document.querySelectorAll(sel)].filter(e => e.offsetParent !== null);
  const subject = visible('h2.hP')[0];
  const senders = visible('span.gD');
  const bodies = visible('div.a3s');
  const dates = visible('span.g3');
  const s = senders[senders.length - 1];
  const d = dates[dates.length - 1];
  return {
    subject: subject ? subject.innerText.trim() : '',
    sender: s ? (s.getAttribute('name') || s.innerText).trim() : '',
    email: s ? (s.getAttribute('email') || '') : '',
    date: d ? (d.getAttribute('title') || d.innerText).trim() : '',
    body: bodies.length ? bodies[bodies.length - 1].innerText.trim() : '',
    messages: bodies.length,
  };
}
"""

_last_list_url: str | None = None
_last_rows: list[dict] = []


def _base() -> str:
    return f"https://mail.google.com/mail/u/{settings.GMAIL_ACCOUNT_INDEX}/"


def _signed_out(page: Page) -> bool:
    return "mail.google.com" not in page.url


def _login_message() -> str:
    return (
        "Gmail needs you to sign in. Please log in once in the Gmail tab of the "
        "agent's Chrome window; I'll remember the session after that. "
        "I never type your password."
    )


# ── Contacts ──────────────────────────────────────────────────────────────────

def _load_contacts() -> dict[str, str]:
    try:
        data = json.loads(settings.CONTACTS_FILE.read_text(encoding="utf-8"))
        return {str(k).lower().strip(): str(v).strip() for k, v in data.items()}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, AttributeError) as exc:
        logger.warning(f"[gmail] Could not read contacts file: {exc}")
        return {}


def resolve_recipients(raw: str | list | None) -> tuple[list[str], list[str]]:
    """Return (valid addresses, names/values that couldn't be resolved)."""
    if not raw:
        return [], []
    items = raw if isinstance(raw, list) else re.split(r"[,;]", str(raw))
    contacts = _load_contacts()
    valid, unknown = [], []
    for item in items:
        value = str(item).strip()
        if not value:
            continue
        address = value if _EMAIL_RE.match(value) else contacts.get(value.lower(), "")
        (valid if _EMAIL_RE.match(address) else unknown).append(address or value)
    return valid, unknown


def compose_url(to: list[str], cc: list[str], subject: str, body: str) -> str:
    params = {"view": "cm", "fs": "1", "tf": "1", "to": ",".join(to), "su": subject, "body": body}
    if cc:
        params["cc"] = ",".join(cc)
    return f"{_base()}?{urlencode(params)}"


# ── Reading ───────────────────────────────────────────────────────────────────

def _list(page: Page, folder: str = "inbox", query: str = "", limit: int = 10) -> str:
    global _last_list_url, _last_rows
    if query:
        url, label = _base() + "#search/" + quote_plus(query), f"matching “{query}”"
    else:
        folder = folder if folder in _FOLDERS else "inbox"
        url, label = _base() + _FOLDERS[folder], f"in {folder}"

    goto(page, url)
    if _signed_out(page):
        return _login_message()
    page.wait_for_timeout(1500)   # let Gmail swap to the requested view
    try:
        page.wait_for_selector("tr.zA", state="visible", timeout=15000)
    except PlaywrightError:
        _last_rows = []
        return f"No emails {label}."
    rows = page.evaluate(_ROWS_JS, limit)
    _last_list_url, _last_rows = url, rows
    if not rows:
        return f"No emails {label}."

    unread = sum(1 for r in rows if r["unread"])
    lines = [
        f"{i}. {'[UNREAD] ' if r['unread'] else ''}{r['sender']} — {r['subject']}"
        f" ({r['date']})\n   {truncate(r['snippet'], 120)}"
        for i, r in enumerate(rows, 1)
    ]
    return (
        f"Latest {len(rows)} emails {label} ({unread} unread on this page):\n\n"
        + "\n".join(lines)
        + "\n\nSay “read email 2” to open one."
    )


def _read(page: Page, index: int, folder: str | None = None) -> str:
    folder_url = _base() + _FOLDERS.get(folder or "", "") if folder in _FOLDERS else None
    # Re-list only when there's no list yet or a *different* folder was asked for;
    # otherwise numbers refer to the list the user was shown (opening an unread
    # email marks it read, which would shift a fresh "unread" list).
    if not _last_list_url or not _last_rows or (folder_url and folder_url != _last_list_url):
        listing = _list(page, folder or "inbox")
        if not _last_rows:
            return listing
    if index > len(_last_rows):
        return f"There are only {len(_last_rows)} emails in the list."

    target = _last_rows[index - 1]
    goto(page, _last_list_url)
    page.wait_for_timeout(1500)
    rows = page.locator("tr.zA:visible").filter(has_text=target["subject"])
    if rows.count() == 0:
        sender = f" from:{target['email']}" if target["email"] else ""
        goto(page, _base() + "#search/" + quote_plus(f'subject:"{target["subject"]}"{sender}'))
        page.wait_for_timeout(1500)
        rows = page.locator("tr.zA:visible")
        if rows.count() == 0:
            return "I couldn't find that email anymore. Try listing your inbox again."
    rows.first.click()
    try:
        page.wait_for_selector("h2.hP", state="visible", timeout=10000)
    except PlaywrightError:
        return "The email didn't open. Check the Gmail tab."
    email = page.evaluate(_OPEN_EMAIL_JS)
    thread = f" (thread of {email['messages']} messages, showing the latest)" if email["messages"] > 1 else ""
    return (
        f"From: {email['sender']} <{email['email']}>\nDate: {email['date']}\n"
        f"Subject: {email['subject']}{thread}\n\n{truncate(email['body'], 3000)}"
    )


# ── Composing & sending ───────────────────────────────────────────────────────

def _send(page: Page, summary: str) -> str:
    if page.is_closed() or page.locator('input[name="subjectbox"]').count() == 0:
        return "The draft window is no longer open, so nothing was sent."
    send_button = page.locator('div[role="button"][data-tooltip^="Send"]')
    if send_button.count():
        send_button.first.click()
    else:
        page.locator('div[aria-label="Message Body"]').first.click()
        page.keyboard.press("Control+Enter")
    try:
        page.get_by_text(
            re.compile(r"Message sent|message has been sent", re.IGNORECASE)
        ).first.wait_for(timeout=15000)
        return f"Email sent: {summary}."
    except PlaywrightError:
        return (
            "I clicked Send, but Gmail didn't show a confirmation. "
            "Please check your Sent folder."
        )


def _compose(page: Page, args: dict) -> str:
    to, unknown_to = resolve_recipients(args.get("to"))
    cc, unknown_cc = resolve_recipients(args.get("cc"))
    unknown = unknown_to + unknown_cc
    if unknown:
        return (
            f"I don't have an email address for {', '.join(unknown)}. Tell me the "
            "address, or add the name to config/contacts.json."
        )
    if not to:
        return "Who should I send the email to?"
    subject = str(args.get("subject") or "").strip()
    body = str(args.get("body") or "").strip()
    if not body:
        return "What should the email say?"

    goto(page, compose_url(to, cc, subject, body))
    if _signed_out(page):
        return _login_message()
    try:
        page.wait_for_selector('input[name="subjectbox"]', state="visible", timeout=20000)
    except PlaywrightError:
        return "Gmail's compose window didn't open. Check the Gmail tab."

    recipients = ", ".join(to) + (f" (cc {', '.join(cc)})" if cc else "")
    summary = f"to {recipients}, subject “{subject or '(no subject)'}”"
    question = confirmation.request(
        f"I've drafted an email {summary}. Shall I send it?",
        execute=lambda: _send(page, summary),
        on_cancel=lambda: "Okay, not sent. The draft is still open in Gmail.",
    )
    return f"{question}\n\n--- Draft ---\nTo: {recipients}\nSubject: {subject}\n\n{body}"


# ── Gmail API mode (reply, forward, labels, attachments) ──────────────────────

_API_QUERIES = {
    "inbox": "in:inbox",
    "unread": "is:unread in:inbox",
    "starred": "is:starred",
    "sent": "in:sent",
    "important": "is:important",
    "drafts": "in:drafts",
    "spam": "in:spam",
    "all": "",
}
_api_rows: list[dict] = []
_current: dict | None = None      # last email opened via the API


def _use_api() -> bool:
    return google_auth.is_configured()


def _format_rows(rows: list[dict], label: str) -> str:
    if not rows:
        return f"No emails {label}."
    unread = sum(1 for r in rows if r["unread"])
    lines = [
        f"{i}. {'[UNREAD] ' if r['unread'] else ''}{r['sender']} — {r['subject']}"
        f" ({r['date']})\n   {truncate(r['snippet'], 120)}"
        for i, r in enumerate(rows, 1)
    ]
    return (
        f"Latest {len(rows)} emails {label} ({unread} unread):\n\n" + "\n".join(lines)
        + "\n\nSay “read email 2” to open one."
    )


def _api_list(folder: str = "inbox", query: str = "", limit: int = 10) -> str:
    global _api_rows
    if query:
        q, label = query, f"matching “{query}”"
    else:
        folder = folder if folder in _API_QUERIES else "inbox"
        q, label = _API_QUERIES[folder], f"in {folder}"
    _api_rows = gmail_api.list_messages(q, max_results=limit)
    return _format_rows(_api_rows, label)


def _api_target(args: dict) -> dict | None:
    """The email an action refers to: by list number, else the one last opened."""
    global _current
    index = args.get("index")
    if index not in (None, "", 0):
        try:
            number = int(index)
        except (TypeError, ValueError):
            number = 0
        if not _api_rows:
            _api_list(str(args.get("folder") or "inbox").lower())
        if 1 <= number <= len(_api_rows):
            _current = gmail_api.get_message(_api_rows[number - 1]["id"])
            return _current
        return None
    return _current


def _describe(email: dict) -> str:
    attachments = ", ".join(a["filename"] for a in email["attachments"])
    return (
        f"From: {email['sender']} <{email['email']}>\nTo: {email['to']}\n"
        f"Date: {email['date']}\nSubject: {email['subject']}\n"
        + (f"Attachments: {attachments}\n" if attachments else "")
        + f"\n{truncate(email['body'], 3000)}"
    )


def _resolve_attachments(raw) -> tuple[list[Path], list[str]]:
    from actions.file_actions import find_file

    items = raw if isinstance(raw, list) else ([raw] if raw else [])
    found, missing = [], []
    for item in items:
        path = find_file(str(item))
        if path:
            found.append(path)
        else:
            missing.append(str(item))
    return found, missing


def _confirm_send(message, summary: str, thread_id: str | None = None, preview: str = "") -> str:
    def _do_send() -> str:
        gmail_api.send(message, thread_id=thread_id)
        return f"Email sent: {summary}."

    question = confirmation.request(
        f"I've prepared an email {summary}. Shall I send it?",
        execute=_do_send,
        on_cancel=lambda: "Okay, not sent.",
    )
    return f"{question}\n\n--- Draft (NOT SENT YET — awaiting your confirmation) ---\n{preview}"


def _api_compose(args: dict) -> str:
    to, unknown_to = resolve_recipients(args.get("to"))
    cc, unknown_cc = resolve_recipients(args.get("cc"))
    if unknown_to + unknown_cc:
        return (
            f"I don't have an email address for {', '.join(unknown_to + unknown_cc)}. "
            "Tell me the address, or add the name to config/contacts.json."
        )
    if not to:
        return "Who should I send the email to?"
    subject = str(args.get("subject") or "").strip()
    body = str(args.get("body") or "").strip()
    if not body:
        return "What should the email say?"
    files, missing = _resolve_attachments(args.get("attachments"))
    if missing:
        return f"I couldn't find these attachments: {', '.join(missing)}."

    message = gmail_api.build_message(to, subject, body, cc=cc, attachments=files)
    recipients = ", ".join(to) + (f" (cc {', '.join(cc)})" if cc else "")
    attach_note = f", with {len(files)} attachment(s)" if files else ""
    summary = f"to {recipients}, subject “{subject or '(no subject)'}”{attach_note}"
    preview = (
        f"To: {recipients}\nSubject: {subject}\n"
        + (f"Attachments: {', '.join(p.name for p in files)}\n" if files else "")
        + f"\n{body}"
    )
    return _confirm_send(message, summary, preview=preview)


def _api_reply(args: dict) -> str:
    email = _api_target(args)
    if email is None:
        return "Open or list an email first, then tell me which one to reply to."
    body = str(args.get("body") or "").strip()
    if not body:
        return "What should the reply say?"
    reply_to = gmail_api.addresses(email["reply_to"]) or [email["email"]]
    cc: list[str] = []
    if args.get("reply_all"):
        own = {r.lower() for r in reply_to}
        cc = [
            a for a in gmail_api.addresses(f"{email['to']}, {email['cc']}")
            if a.lower() not in own
        ]
    subject = email["subject"]
    if not subject.lower().startswith("re:"):
        subject = f"Re: {subject}"
    message = gmail_api.build_message(
        reply_to, subject, body, cc=cc,
        in_reply_to=email["message_id"], references=email["references"],
    )
    who = ", ".join(reply_to) + (f" (cc {', '.join(cc)})" if cc else "")
    return _confirm_send(
        message, f"replying to {who}, “{subject}”", thread_id=email["threadId"],
        preview=f"To: {who}\nSubject: {subject}\n\n{body}",
    )


def _api_forward(args: dict) -> str:
    email = _api_target(args)
    if email is None:
        return "Open or list an email first, then tell me which one to forward."
    to, unknown = resolve_recipients(args.get("to"))
    if unknown:
        return f"I don't have an email address for {', '.join(unknown)}."
    if not to:
        return "Who should I forward it to?"
    note = str(args.get("body") or "").strip()
    folder = settings.OUTPUT_DIR / "forward_tmp" / email["id"]
    files = gmail_api.download_attachments(email, folder) if email["attachments"] else []
    body = (
        f"{note}\n\n---------- Forwarded message ----------\n"
        f"From: {email['sender']} <{email['email']}>\nDate: {email['date']}\n"
        f"Subject: {email['subject']}\nTo: {email['to']}\n\n{email['body']}"
    ).strip()
    subject = email["subject"]
    if not subject.lower().startswith("fwd:"):
        subject = f"Fwd: {subject}"
    message = gmail_api.build_message(to, subject, body, attachments=files)
    return _confirm_send(
        message, f"forwarding “{email['subject']}” to {', '.join(to)}",
        preview=f"To: {', '.join(to)}\nSubject: {subject}\n\n{truncate(body, 800)}",
    )


def _api_organise(action: str, args: dict) -> str:
    email = _api_target(args)
    if email is None:
        return "Open or list an email first, then tell me which one."
    subject = email["subject"]
    if action == "archive":
        gmail_api.modify(email["id"], remove=["INBOX"])
        return f"Archived “{subject}”."
    if action == "mark_read":
        gmail_api.modify(email["id"], remove=["UNREAD"])
        return f"Marked “{subject}” as read."
    if action == "mark_unread":
        gmail_api.modify(email["id"], add=["UNREAD"])
        return f"Marked “{subject}” as unread."
    if action == "star":
        gmail_api.modify(email["id"], add=["STARRED"])
        return f"Starred “{subject}”."
    if action == "unstar":
        gmail_api.modify(email["id"], remove=["STARRED"])
        return f"Removed the star from “{subject}”."
    if action == "label":
        add = [str(x) for x in (args.get("labels_add") or [])]
        remove = [str(x) for x in (args.get("labels_remove") or [])]
        if not add and not remove:
            return "Which label should I add or remove?"
        gmail_api.modify(email["id"], add=add, remove=remove)
        parts = ([f"added {', '.join(add)}"] if add else []) + (
            [f"removed {', '.join(remove)}"] if remove else []
        )
        return f"Labels updated on “{subject}”: {'; '.join(parts)}."
    if action in {"trash", "delete"}:
        def _do_trash() -> str:
            gmail_api.trash(email["id"])
            return f"Moved “{subject}” to trash."

        return confirmation.request(
            f"Move the email “{subject}” from {email['sender']} to the trash?",
            execute=_do_trash,
            on_cancel=lambda: "Okay, I kept it.",
        )
    if action in {"attachments", "download_attachments"}:
        if not email["attachments"]:
            return f"“{subject}” has no attachments."
        folder = settings.OUTPUT_DIR / "attachments" / re.sub(r"[^\w-]", "_", subject)[:60]
        saved = gmail_api.download_attachments(email, folder)
        return "Saved attachments:\n" + "\n".join(f"• {p}" for p in saved)
    return f"I don't know the Gmail action “{action}”."


def _api_action(action: str, args: dict) -> str:
    if action in {"list", "inbox", "unread", "check"}:
        folder = str(args.get("folder") or ("unread" if action == "unread" else "inbox"))
        return _api_list(folder.lower())
    if action == "search":
        query = str(args.get("query") or "").strip()
        return _api_list(query=query) if query else "What should I search for in Gmail?"
    if action == "read":
        if args.get("index") in (None, "", 0):
            args = {**args, "index": 1}
        email = _api_target(args)
        return _describe(email) if email else "I couldn't find that email in the last list."
    if action in {"compose", "write", "send"}:
        return _api_compose(args)
    if action == "reply":
        return _api_reply(args)
    if action == "forward":
        return _api_forward(args)
    if action == "labels":
        labels = gmail_api.list_labels()
        return "Your labels: " + (", ".join(labels) if labels else "(none)")
    return _api_organise(action, args)


def unread_summary(limit: int = 5) -> tuple[int, list[dict]] | None:
    """For the morning briefing (background thread, no browser prompts)."""
    if not _use_api():
        return None
    rows = gmail_api.list_messages("is:unread in:inbox", max_results=limit, interactive=False)
    return len(rows), rows


# ── Entry point ───────────────────────────────────────────────────────────────

_API_ONLY = {
    "reply", "forward", "archive", "mark_read", "mark_unread", "star", "unstar",
    "label", "labels", "trash", "delete", "attachments", "download_attachments",
}


def gmail_action(args: dict) -> str:
    """
    args:
      action: open | list | read | search | compose | reply | forward | archive |
              mark_read | mark_unread | star | unstar | label | labels | trash |
              attachments
      folder: inbox | unread | starred | sent | important | drafts | spam
      query:  Gmail search terms, e.g. "from:ali invoice"
      index:  email number in the last list (1 = newest); omit = last opened
      to, cc, subject, body, attachments (file paths), reply_all,
      labels_add, labels_remove
    """
    action = str(args.get("action") or "list").lower().strip().replace(" ", "_")

    if action != "open" and _use_api():
        try:
            return _api_action(action, args)
        except Exception as exc:
            logger.exception(f"[gmail] API action failed: {exc}")
            return f"Gmail API action failed: {exc}"

    if action in _API_ONLY:
        return (
            "Replying, forwarding, labels and attachments need the Gmail API. "
            + google_auth.SETUP_HELP
        )

    try:
        page = get_page(TAB)

        if action == "open":
            goto(page, _base() + "#inbox")
            return _login_message() if _signed_out(page) else "Opened Gmail."

        if action in {"list", "inbox", "unread", "check"}:
            folder = str(args.get("folder") or ("unread" if action == "unread" else "inbox"))
            return _list(page, folder.lower())

        if action == "search":
            query = str(args.get("query") or "").strip()
            return _list(page, query=query) if query else "What should I search for in Gmail?"

        if action == "read":
            try:
                index = max(1, int(args.get("index") or 1))
            except (TypeError, ValueError):
                index = 1
            folder = args.get("folder")
            return _read(page, index, str(folder).lower() if folder else None)

        if action in {"compose", "write", "send"}:
            if args.get("attachments"):
                return "Attachments need the Gmail API. " + google_auth.SETUP_HELP
            return _compose(page, args)

        return f"I don't know the Gmail action “{action}”."
    except PlaywrightError as exc:
        logger.exception(f"[gmail] Action failed: {exc}")
        return f"Gmail action failed: {exc}"
