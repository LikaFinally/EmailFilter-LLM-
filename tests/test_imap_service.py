from __future__ import annotations

from email.message import EmailMessage
import unittest
from unittest.mock import patch

from app.services.imap_service import IMAPConfigurationError, IMAPService
from tests.test_helpers import create_test_session


class FakeIMAPClient:
    def __init__(self, messages: dict[bytes, bytes]) -> None:
        self.messages = messages
        self.selected_mailbox: str | None = None
        self.readonly = False

    def login(self, user: str, password: str):
        return "OK", [b"LOGIN completed"]

    def select(self, mailbox: str = "INBOX", readonly: bool = False):
        self.selected_mailbox = mailbox
        self.readonly = readonly
        return "OK", [b"2"]

    def search(self, charset, *criteria):
        return "OK", [b"1 2"]

    def fetch(self, message_id: bytes, query: str):
        return "OK", [(b"RFC822", self.messages[message_id])]

    def logout(self):
        return "BYE", [b"LOGOUT completed"]


class IMAPServiceTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.db = create_test_session()
        self.service = IMAPService()

    def tearDown(self) -> None:
        self.db.close()

    def test_missing_configuration_raises_clear_error(self) -> None:
        with patch.dict("os.environ", {}, clear=True):
            with self.assertRaises(IMAPConfigurationError):
                self.service.fetch_recent_email_items(limit=1)

    def test_import_recent_emails_persists_parsed_messages(self) -> None:
        latest_message = self._build_message(
            subject="Monthly billing reminder",
            sender="billing@example.com",
            receiver="demo@example.com",
            body="Please review the attached monthly statement.",
            attachments=["statement.pdf"],
            date_header="Tue, 16 Apr 2026 09:30:00 +0800",
        )
        older_message = self._build_message(
            subject="Interview invitation",
            sender="hr@example.com",
            receiver="demo@example.com",
            body="We would like to invite you to an interview next week.",
            attachments=[],
            date_header="Mon, 15 Apr 2026 13:20:00 +0800",
        )
        fake_client = FakeIMAPClient(messages={b"1": older_message, b"2": latest_message})

        with patch.dict(
            "os.environ",
            {
                "IMAP_HOST": "imap.example.com",
                "IMAP_PORT": "993",
                "IMAP_USER": "demo@example.com",
                "IMAP_PASSWORD": "secret",
                "IMAP_MAILBOX": "INBOX",
                "IMAP_USE_SSL": "true",
                "EMAIL_ADDRESS": "demo@example.com",
            },
            clear=True,
        ):
            with patch("app.services.imap_service.imaplib.IMAP4_SSL", return_value=fake_client):
                result = self.service.import_recent_emails(self.db, limit=2)

        self.assertEqual(result.mailbox, "INBOX")
        self.assertEqual(result.requested_limit, 2)
        self.assertEqual(len(result.items), 2)
        self.assertEqual(result.items[0].subject, "Monthly billing reminder")
        self.assertEqual(result.items[0].sender, "billing@example.com")
        self.assertEqual(result.items[0].receiver, "demo@example.com")
        self.assertEqual(result.items[0].attachments, ["statement.pdf"])
        self.assertEqual(result.items[0].process_status, "IMPORTED")
        self.assertTrue(fake_client.readonly)

    def _build_message(
        self,
        *,
        subject: str,
        sender: str,
        receiver: str,
        body: str,
        attachments: list[str],
        date_header: str,
    ) -> bytes:
        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = sender
        message["To"] = receiver
        message["Date"] = date_header
        message.set_content(body)

        for attachment_name in attachments:
            message.add_attachment(
                b"attachment-content",
                maintype="application",
                subtype="octet-stream",
                filename=attachment_name,
            )

        return message.as_bytes()


if __name__ == "__main__":
    unittest.main()
