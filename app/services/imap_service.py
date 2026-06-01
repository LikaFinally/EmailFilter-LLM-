from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from email import policy
from email.header import decode_header, make_header
from email.message import Message
from email.parser import BytesParser
from email.utils import getaddresses, parsedate_to_datetime, parseaddr
import html
import imaplib
import re

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.constants import ProcessStatus
from app.schemas.email import EmailImportBatch, EmailImportItem
from app.services import email_service


class IMAPServiceError(RuntimeError):
    """Raised when the IMAP import flow cannot complete."""


class IMAPConfigurationError(IMAPServiceError):
    """Raised when required IMAP configuration is missing."""


@dataclass(slots=True)
class IMAPImportResult:
    mailbox: str
    requested_limit: int
    items: list


class IMAPService:
    """Read recent emails from IMAP and persist them without mutating the mailbox."""

    _html_break_pattern = re.compile(r"</?(?:br|p|div|li|tr|td|h[1-6])[^>]*>", flags=re.IGNORECASE)
    _html_tag_pattern = re.compile(r"<[^>]+>")
    _space_pattern = re.compile(r"[ \t\r\f\v]+")
    _blank_line_pattern = re.compile(r"\n{3,}")

    def import_recent_emails(self, db: Session, limit: int) -> IMAPImportResult:
        """Fetch recent IMAP messages and reuse the existing email import path."""
        items = self.fetch_recent_email_items(limit=limit)
        if not items:
            return IMAPImportResult(
                mailbox=settings.imap_mailbox,
                requested_limit=limit,
                items=[],
            )
        imported_emails = email_service.import_emails(
            db=db,
            payload=EmailImportBatch(emails=items),
        )
        return IMAPImportResult(
            mailbox=settings.imap_mailbox,
            requested_limit=limit,
            items=imported_emails,
        )

    def fetch_recent_email_items(self, limit: int) -> list[EmailImportItem]:
        """Read the latest N messages from the configured IMAP mailbox."""
        self._validate_configuration()
        mailbox = settings.imap_mailbox
        client = self._create_client()
        try:
            self._expect_ok(client.login(settings.imap_user, settings.imap_password), "IMAP login failed")
            self._expect_ok(
                client.select(mailbox=mailbox, readonly=True),
                f"Unable to open mailbox '{mailbox}'",
            )
            status, data = client.search(None, "ALL")
            self._expect_ok((status, data), "Unable to search mailbox")

            message_ids = self._extract_message_ids(data)
            selected_ids = list(reversed(message_ids[-limit:]))

            items: list[EmailImportItem] = []
            for message_id in selected_ids:
                status, fetched_data = client.fetch(message_id, "(RFC822)")
                self._expect_ok((status, fetched_data), f"Unable to fetch message {message_id.decode('utf-8', errors='ignore')}")
                raw_message = self._extract_raw_message(fetched_data)
                items.append(self._parse_message(raw_message))
            return items
        except imaplib.IMAP4.error as exc:
            raise IMAPServiceError(f"IMAP server rejected the request: {exc}") from exc
        finally:
            self._safe_logout(client)

    def _validate_configuration(self) -> None:
        missing_fields = [
            key
            for key, value in {
                "IMAP_HOST": settings.imap_host,
                "IMAP_USER": settings.imap_user,
                "IMAP_PASSWORD": settings.imap_password,
            }.items()
            if not value
        ]
        if missing_fields:
            missing_text = ", ".join(missing_fields)
            raise IMAPConfigurationError(
                f"IMAP configuration is incomplete. Missing fields: {missing_text}"
            )

    def _create_client(self) -> imaplib.IMAP4:
        try:
            if settings.imap_use_ssl:
                return imaplib.IMAP4_SSL(settings.imap_host, settings.imap_port)
            return imaplib.IMAP4(settings.imap_host, settings.imap_port)
        except Exception as exc:  # noqa: BLE001
            raise IMAPServiceError(f"Unable to connect to IMAP server: {exc}") from exc

    def _expect_ok(self, result: tuple[str, list[bytes]], message: str) -> None:
        status, _ = result
        if status != "OK":
            raise IMAPServiceError(message)

    def _extract_message_ids(self, data: list[bytes]) -> list[bytes]:
        if not data or not data[0]:
            return []
        return data[0].split()

    def _extract_raw_message(self, fetched_data: list) -> bytes:
        for item in fetched_data:
            if isinstance(item, tuple) and len(item) >= 2 and isinstance(item[1], bytes):
                return item[1]
        raise IMAPServiceError("IMAP fetch response did not contain raw message bytes")

    def _parse_message(self, raw_message: bytes) -> EmailImportItem:
        message = BytesParser(policy=policy.default).parsebytes(raw_message)
        subject = self._decode_header_value(message.get("Subject")) or "(no subject)"
        sender = self._parse_sender(message.get("From")) or "(unknown sender)"
        receiver = self._parse_receivers(message.get("To")) or settings.email_address or "(unknown receiver)"
        body = self._extract_body_text(message) or "No readable body content found."
        attachments = self._extract_attachment_names(message)
        received_at = self._parse_received_at(message.get("Date"))

        return EmailImportItem(
            subject=subject[:255],
            sender=sender[:255],
            receiver=receiver[:255],
            body=body,
            attachments=attachments,
            ground_truth_category=None,
            received_at=received_at,
            process_status=ProcessStatus.IMPORTED,
        )

    def _parse_sender(self, raw_value: str | None) -> str:
        decoded = self._decode_header_value(raw_value)
        name, address = parseaddr(decoded)
        if address:
            return address
        return decoded

    def _parse_receivers(self, raw_value: str | None) -> str:
        decoded = self._decode_header_value(raw_value)
        addresses = [address for _, address in getaddresses([decoded]) if address]
        if addresses:
            return ", ".join(addresses)
        return decoded

    def _decode_header_value(self, raw_value: str | None) -> str:
        if not raw_value:
            return ""
        try:
            return str(make_header(decode_header(raw_value))).strip()
        except Exception:  # noqa: BLE001
            return raw_value.strip()

    def _extract_body_text(self, message: Message) -> str:
        if message.is_multipart():
            plain_parts: list[str] = []
            html_parts: list[str] = []
            for part in message.walk():
                if part.is_multipart():
                    continue
                content_disposition = (part.get_content_disposition() or "").lower()
                if content_disposition == "attachment":
                    continue
                content_type = part.get_content_type()
                payload = self._decode_part_payload(part)
                if not payload:
                    continue
                if content_type == "text/plain":
                    plain_parts.append(payload)
                elif content_type == "text/html":
                    html_parts.append(self._html_to_text(payload))

            if plain_parts:
                return self._normalize_text("\n".join(plain_parts))
            if html_parts:
                return self._normalize_text("\n".join(html_parts))
            return ""

        payload = self._decode_part_payload(message)
        if message.get_content_type() == "text/html":
            payload = self._html_to_text(payload)
        return self._normalize_text(payload)

    def _decode_part_payload(self, part: Message) -> str:
        try:
            payload = part.get_payload(decode=True)
            if payload is None:
                raw_payload = part.get_payload()
                return raw_payload if isinstance(raw_payload, str) else ""

            charset = part.get_content_charset() or "utf-8"
            return payload.decode(charset, errors="replace")
        except Exception:  # noqa: BLE001
            return ""

    def _extract_attachment_names(self, message: Message) -> list[str]:
        attachments: list[str] = []
        for part in message.walk():
            if (part.get_content_disposition() or "").lower() != "attachment":
                continue
            filename = self._decode_header_value(part.get_filename())
            if filename:
                attachments.append(filename)
        return attachments

    def _parse_received_at(self, raw_date: str | None) -> datetime:
        if not raw_date:
            return datetime.utcnow()
        try:
            parsed = parsedate_to_datetime(raw_date)
        except (TypeError, ValueError, IndexError, OverflowError):
            return datetime.utcnow()

        if parsed.tzinfo is not None:
            return parsed.astimezone(UTC).replace(tzinfo=None)
        return parsed

    def _html_to_text(self, html_content: str) -> str:
        with_breaks = self._html_break_pattern.sub("\n", html_content)
        stripped = self._html_tag_pattern.sub(" ", with_breaks)
        return html.unescape(stripped)

    def _normalize_text(self, text: str) -> str:
        normalized = text.replace("\r\n", "\n").replace("\r", "\n")
        normalized = self._space_pattern.sub(" ", normalized)
        normalized = re.sub(r" *\n *", "\n", normalized)
        normalized = self._blank_line_pattern.sub("\n\n", normalized)
        return normalized.strip()

    def _safe_logout(self, client: imaplib.IMAP4) -> None:
        try:
            client.logout()
        except Exception:  # noqa: BLE001
            return
