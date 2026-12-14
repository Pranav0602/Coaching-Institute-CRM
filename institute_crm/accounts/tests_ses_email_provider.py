"""Unit tests for the Amazon SES email provider. No network: fake SES client."""
from __future__ import annotations

from django.test import SimpleTestCase

from accounts.services.email_provider import (
    PROVIDER_SES,
    EmailMessage,
    SESEmailProvider,
    get_email_provider,
)


def _message() -> EmailMessage:
    return EmailMessage(
        to=["asha@example.com"],
        subject="Welcome",
        html="<html><body>Hi</body></html>",
        text="Hi",
        from_email="no-reply@verified.example.com",
        from_name="Infinite Graphix",
    )


class _FakeSESClient:
    def __init__(self, *, message_id="ses-msg-1", exc=None):
        self.message_id = message_id
        self.exc = exc
        self.calls = []

    def send_email(self, **kwargs):
        self.calls.append(kwargs)
        if self.exc is not None:
            raise self.exc
        return {"MessageId": self.message_id}


class _FakeClientError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.response = {"Error": {"Code": code, "Message": message}}


class SESProviderTests(SimpleTestCase):
    def test_factory_returns_ses_provider(self):
        provider = get_email_provider("ses")
        self.assertIsInstance(provider, SESEmailProvider)
        self.assertEqual(provider.name, PROVIDER_SES)

    def test_send_email_request_shape_and_message_id(self):
        client = _FakeSESClient(message_id="abc-123")
        provider = SESEmailProvider(client=client)
        result = provider.send(_message())
        self.assertTrue(result.ok)
        self.assertEqual(result.provider, "ses")
        self.assertEqual(result.provider_message_id, "abc-123")
        self.assertEqual(len(client.calls), 1)
        req = client.calls[0]
        self.assertEqual(req["Source"], "Infinite Graphix <no-reply@verified.example.com>")
        self.assertEqual(req["Destination"], {"ToAddresses": ["asha@example.com"]})
        self.assertEqual(req["Message"]["Subject"]["Data"], "Welcome")
        self.assertEqual(req["Message"]["Body"]["Html"]["Data"], "<html><body>Hi</body></html>")
        self.assertEqual(req["Message"]["Body"]["Text"]["Data"], "Hi")
        for part in (req["Message"]["Subject"], *req["Message"]["Body"].values()):
            self.assertEqual(part["Charset"], "UTF-8")

    def test_ses_client_error_maps_to_error_code_and_never_raises(self):
        client = _FakeSESClient(exc=_FakeClientError(
            "MessageRejected", "Email address is not verified. The users@verified.example.com ...",
        ))
        result = SESEmailProvider(client=client).send(_message())
        self.assertFalse(result.ok)
        self.assertEqual(result.error_code, "MessageRejected")
        self.assertIsNone(result.provider_message_id)

    def test_missing_message_id_is_not_sent(self):
        client = _FakeSESClient(message_id=None)
        result = SESEmailProvider(client=client).send(_message())
        self.assertFalse(result.ok)
        self.assertEqual(result.error_code, "not_sent")
