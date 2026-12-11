"""
actions/gmail_api.py

Thin wrapper over the official Gmail API: list, read, send (with
attachments, replies in-thread), forward, labels, trash, attachments.
"""

import base64
import mimetypes
import re
from email.message import EmailMessage
from email.utils import getaddresses, parseaddr
from pathlib import Path

from bs4 import BeautifulSoup

from actions.google_auth import build_service


def _service(interactive: bool = True):
    service = build_service("gmail", "v1", interactive=interactive)
    if service is None:
        raise RuntimeError("Gmail API is not authorised.")
    return service


def _headers(payload: dict) -> dict[str, str]:
    return {h["name"].lower(): h["value"] for h in payload.get("headers", [])}


def _decode(data: str) -> str:
    return base64.urlsafe_b64decode(data.encode()).decode("utf-8", errors="replace")


def _walk(part: dict):
    yield part
    for child in part.get("parts", []) or []:
        yield from _walk(child)


def _body_text(payload: dict) -> str:
    plain, html = [], []
    for part in _walk(payload):
        mime = part.get("mimeType", "")
        data = part.get("body", {}).get("data")
        if not data or part.get("filename"):
            continue
        if mime == "text/plain":
            plain.append(_decode(data))
        elif mime == "text/html":
            html.append(_decode(data))
    if plain:
        return "\n".join(plain).strip()
    if html:
        return BeautifulSoup("\n".join(html), "html.parser").get_text("\n").strip()
    return ""


def list_messages(query: str, max_results: int = 10, interactive: bool = True) -> list[dict]:
    service = _service(interactive)
    response = service.users().messages().list(
        userId="me", q=query, maxResults=max_results
    ).execute()
    rows = []
    for ref in response.get("messages", []):
        msg = service.users().messages().get(
            userId="me", id=ref["id"], format="metadata",
            metadataHeaders=["From", "Subject", "Date"],
        ).execute()
        headers = _headers(msg.get("payload", {}))
        name, email = parseaddr(headers.get("from", ""))
        rows.append({
            "id": msg["id"],
            "threadId": msg.get("threadId"),
            "sender": name or email,
            "email": email,
            "subject": headers.get("subject", "(no subject)"),
            "date": headers.get("date", ""),
            "snippet": msg.get("snippet", ""),
            "unread": "UNREAD" in msg.get("labelIds", []),
        })
    return rows


def get_message(message_id: str, mark_read: bool = True) -> dict:
    service = _service()
    msg = service.users().messages().get(userId="me", id=message_id, format="full").execute()
    payload = msg.get("payload", {})
    headers = _headers(payload)
    attachments = [
        {
            "filename": part["filename"],
            "attachmentId": part.get("body", {}).get("attachmentId"),
            "size": part.get("body", {}).get("size", 0),
            "mimeType": part.get("mimeType", ""),
        }
        for part in _walk(payload)
        if part.get("filename") and part.get("body", {}).get("attachmentId")
    ]
    if mark_read and "UNREAD" in msg.get("labelIds", []):
        modify(message_id, remove=["UNREAD"])
    name, email = parseaddr(headers.get("from", ""))
    return {
        "id": msg["id"],
        "threadId": msg.get("threadId"),
        "sender": name or email,
        "email": email,
        "reply_to": headers.get("reply-to", ""),
        "to": headers.get("to", ""),
        "cc": headers.get("cc", ""),
        "subject": headers.get("subject", "(no subject)"),
        "date": headers.get("date", ""),
        "message_id": headers.get("message-id", ""),
        "references": headers.get("references", ""),
        "body": _body_text(payload),
        "attachments": attachments,
        "labels": msg.get("labelIds", []),
    }


def build_message(
    to: list[str],
    subject: str,
    body: str,
    cc: list[str] | None = None,
    attachments: list[str | Path] | None = None,
    in_reply_to: str = "",
    references: str = "",
) -> EmailMessage:
    message = EmailMessage()
    message["To"] = ", ".join(to)
    if cc:
        message["Cc"] = ", ".join(cc)
    message["Subject"] = subject
    if in_reply_to:
        message["In-Reply-To"] = in_reply_to
        message["References"] = f"{references} {in_reply_to}".strip()
    message.set_content(body)
    for item in attachments or []:
        path = Path(item)
        mime, _ = mimetypes.guess_type(path.name)
        maintype, subtype = (mime or "application/octet-stream").split("/", 1)
        message.add_attachment(
            path.read_bytes(), maintype=maintype, subtype=subtype, filename=path.name
        )
    return message


def send(message: EmailMessage, thread_id: str | None = None) -> dict:
    raw = base64.urlsafe_b64encode(message.as_bytes()).decode()
    body = {"raw": raw}
    if thread_id:
        body["threadId"] = thread_id
    return _service().users().messages().send(userId="me", body=body).execute()


def _label_ids(names: list[str], create: bool) -> list[str]:
    system = {
        "inbox": "INBOX", "unread": "UNREAD", "starred": "STARRED",
        "important": "IMPORTANT", "spam": "SPAM", "trash": "TRASH",
    }
    service = _service()
    existing = service.users().labels().list(userId="me").execute().get("labels", [])
    by_name = {label["name"].lower(): label["id"] for label in existing}
    ids = []
    for name in names:
        key = name.strip().lower()
        if key in system:
            ids.append(system[key])
        elif key in by_name:
            ids.append(by_name[key])
        elif create:
            label = service.users().labels().create(
                userId="me", body={"name": name.strip()}
            ).execute()
            ids.append(label["id"])
    return ids


def modify(message_id: str, add: list[str] | None = None, remove: list[str] | None = None) -> None:
    add_ids = _label_ids(add or [], create=True) if add else []
    remove_ids = _label_ids(remove or [], create=False) if remove else []
    # System label IDs passed directly (e.g. "UNREAD") also work.
    _service().users().messages().modify(
        userId="me", id=message_id,
        body={"addLabelIds": add_ids, "removeLabelIds": remove_ids},
    ).execute()


def trash(message_id: str) -> None:
    _service().users().messages().trash(userId="me", id=message_id).execute()


def list_labels() -> list[str]:
    labels = _service().users().labels().list(userId="me").execute().get("labels", [])
    return sorted(l["name"] for l in labels if l.get("type") == "user")


def download_attachments(message: dict, folder: Path) -> list[Path]:
    service = _service()
    folder.mkdir(parents=True, exist_ok=True)
    saved = []
    for att in message.get("attachments", []):
        data = service.users().messages().attachments().get(
            userId="me", messageId=message["id"], id=att["attachmentId"]
        ).execute()["data"]
        name = re.sub(r'[<>:"/\\|?*]', "_", att["filename"]) or "attachment"
        path = folder / name
        path.write_bytes(base64.urlsafe_b64decode(data.encode()))
        saved.append(path)
    return saved


def addresses(header_value: str) -> list[str]:
    return [email for _, email in getaddresses([header_value]) if email]
