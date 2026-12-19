"""Unit tests for the Resend email provider (interim, pre-SES-production).

No network: a fake transport captures the payload. The Resend API key must
never appear in results, errors, or logs.
"""
from __future__ import annotations

import io
import json
import urllib.error

from django.test import SimpleTestCase, override_settings

from accounts.services.email_provider import (
    PROVIDER_RESEND,
    EmailMessage,
    ResendEmailProvider,
    get_email_provider,
)

TEST_KEY = "re_test_key_0000000000000000"


def _message() -> EmailMessage:
    return EmailMessage(
        to=["asha@example.com"],
        subject="Welcome",
        html="<html><body>Hi</body></html>",
        text="Hi",
        from_email="no-reply@verified.example.com",
        from_name="Infinite Graphix",
    )


class _FakeTransport:
    """Captures (payload, api_key, timeout); returns a canned Resend response."""

    def __init__(self, *, response=None, exc=None):
        self.response = {"id": "resend-msg-1"} if response is None else response
        self.exc = exc
        self.calls = []

    def __call__(self, payload, api_key, timeout):
        self.calls.append({"payload": payload, "api_key": api_key, "timeout": timeout})
        if self.exc is not None:
            raise self.exc
        return self.response


class _FakeResendError(Exception):
    def __init__(self, name, message):
        super().__init__(message)
        self.response = {"name": name, "message": message, "statusCode": 422}


class ResendProviderTests(SimpleTestCase):
    def test_factory_returns_resend_provider(self):
        provider = get_email_provider("resend")
        self.assertIsInstance(provider, ResendEmailProvider)
        self.assertEqual(provider.name, PROVIDER_RESEND)

    def test_send_payload_shape_and_message_id(self):
        transport = _FakeTransport(response={"id": "abc-123"})
        provider = ResendEmailProvider(api_key=TEST_KEY, transport=transport)
        result = provider.send(_message())
        self.assertTrue(result.ok)
        self.assertEqual(result.provider, "resend")
        self.assertEqual(result.provider_message_id, "abc-123")
        self.assertEqual(len(transport.calls), 1)
        call = transport.calls[0]
        self.assertEqual(call["api_key"], TEST_KEY)
        self.assertGreater(call["timeout"], 0)
        payload = call["payload"]
        self.assertEqual(payload["from"], "Infinite Graphix <no-reply@verified.example.com>")
        self.assertEqual(payload["to"], ["asha@example.com"])
        self.assertEqual(payload["subject"], "Welcome")
        self.assertEqual(payload["html"], "<html><body>Hi</body></html>")
        self.assertEqual(payload["text"], "Hi")
        self.assertNotIn("headers", payload)

    def test_api_key_read_from_settings_when_not_injected(self):
        transport = _FakeTransport()
        with override_settings(RESEND_API_KEY=TEST_KEY):
            result = ResendEmailProvider(transport=transport).send(_message())
        self.assertTrue(result.ok)
        self.assertEqual(transport.calls[0]["api_key"], TEST_KEY)

    def test_missing_api_key_never_calls_transport(self):
        transport = _FakeTransport()
        with override_settings(RESEND_API_KEY=""):
            result = ResendEmailProvider(transport=transport).send(_message())
        self.assertFalse(result.ok)
        self.assertEqual(result.error_code, "not_configured")
        self.assertIn("RESEND_API_KEY", result.error_message or "")
        self.assertEqual(transport.calls, [])

    def test_resend_error_maps_to_error_name_and_never_raises(self):
        transport = _FakeTransport(
            exc=_FakeResendError(
                "validation_error",
                "The domain verified.example.com is not verified",
            )
        )
        result = ResendEmailProvider(api_key=TEST_KEY, transport=transport).send(_message())
        self.assertFalse(result.ok)
        self.assertEqual(result.error_code, "validation_error")
        self.assertIsNone(result.provider_message_id)

    def test_api_key_never_leaks_into_error(self):
        transport = _FakeTransport(
            exc=RuntimeError(f"boom api_key={TEST_KEY} password=hunter2")
        )
        result = ResendEmailProvider(api_key=TEST_KEY, transport=transport).send(_message())
        self.assertFalse(result.ok)
        self.assertNotIn(TEST_KEY, result.error_message or "")
        self.assertNotIn("hunter2", result.error_message or "")

    def test_http_error_body_name_and_message_surface(self):
        # Real Resend 403s carry their actionable text in the JSON body, not
        # in str(HTTPError) ("HTTP Error 403: Forbidden").
        body = json.dumps({
            "statusCode": 403,
            "name": "validation_error",
            "message": "The graphixtechcrm.com domain is not verified.",
        }).encode("utf-8")
        exc = urllib.error.HTTPError(
            "https://api.resend.com/emails", 403, "Forbidden", None, io.BytesIO(body)
        )
        transport = _FakeTransport(exc=exc)
        result = ResendEmailProvider(api_key=TEST_KEY, transport=transport).send(_message())
        self.assertFalse(result.ok)
        self.assertEqual(result.error_code, "validation_error")
        self.assertIn("domain is not verified", result.error_message or "")
        self.assertNotIn(TEST_KEY, result.error_message or "")

    def test_http_error_without_json_body_falls_back_to_status_code(self):
        exc = urllib.error.HTTPError(
            "https://api.resend.com/emails", 403, "Forbidden", None, io.BytesIO(b"")
        )
        transport = _FakeTransport(exc=exc)
        result = ResendEmailProvider(api_key=TEST_KEY, transport=transport).send(_message())
        self.assertFalse(result.ok)
        self.assertEqual(result.error_code, "403")

    def test_default_transport_captures_http_error_body(self):
        # End-to-end through the real transport: the JSON error body must be
        # captured while the response stream is open and surface as the
        # provider error — this is the production 403 path.
        from unittest.mock import patch

        body = json.dumps({
            "statusCode": 403,
            "name": "validation_error",
            "message": "The graphixtechcrm.com domain is not verified.",
        }).encode("utf-8")
        err = urllib.error.HTTPError(
            "https://api.resend.com/emails", 403, "Forbidden", None, io.BytesIO(body)
        )
        provider = ResendEmailProvider(api_key=TEST_KEY)  # default transport
        with patch("urllib.request.urlopen", side_effect=err):
            result = provider.send(_message())
        self.assertFalse(result.ok)
        self.assertEqual(result.error_code, "validation_error")
        self.assertIn("domain is not verified", result.error_message or "")

    def test_http_error_body_error_key_variant_surfaces(self):
        # Some Resend 403s use {"error": "...", "statusCode": 403} with no
        # name/message keys (resend-node#538) — the message must still surface.
        body = json.dumps({
            "statusCode": 403,
            "error": "Not authorized to send emails from graphixtechcrm.com",
        }).encode("utf-8")
        exc = urllib.error.HTTPError(
            "https://api.resend.com/emails", 403, "Forbidden", None, io.BytesIO(body)
        )
        transport = _FakeTransport(exc=exc)
        result = ResendEmailProvider(api_key=TEST_KEY, transport=transport).send(_message())
        self.assertFalse(result.ok)
        self.assertEqual(result.error_code, "403")
        self.assertIn("Not authorized to send emails", result.error_message or "")

    def test_default_transport_sends_user_agent_header(self):
        # Resend's edge can 403 requests without a User-Agent (Cloudflare
        # 1010), and urllib's default Python-urllib signature is a trigger.
        from unittest.mock import patch

        captured = {}

        class _FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return b'{"id": "resend-msg-9"}'

        def fake_urlopen(request, timeout=None):
            captured["headers"] = {
                k.lower(): v for k, v in request.header_items()
            }
            return _FakeResponse()

        provider = ResendEmailProvider(api_key=TEST_KEY)  # default transport
        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            result = provider.send(_message())
        self.assertTrue(result.ok)
        self.assertEqual(result.provider_message_id, "resend-msg-9")
        self.assertIn("institute-crm", captured["headers"].get("user-agent", ""))

    def test_missing_message_id_is_not_sent(self):
        transport = _FakeTransport(response={})
        result = ResendEmailProvider(api_key=TEST_KEY, transport=transport).send(_message())
        self.assertFalse(result.ok)
        self.assertEqual(result.error_code, "not_sent")
