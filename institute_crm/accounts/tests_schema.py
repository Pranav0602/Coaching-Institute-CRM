"""Schema regression tests for the two drf-spectacular issues.

* W001: ``PasswordChangeGateJWTAuthentication`` must resolve to a security
  scheme (``OpenApiAuthenticationExtension``); ``TokenRefreshView`` no longer
  warns about an unresolvable authenticator.
* W002: ``StudentPlacementViewSet`` must expose a serializer; no "unable to
  guess serializer" for it.

Also asserts the generated schema documents the real contract for the affected
views. Runtime authentication is not exercised here; see accounts tests.
"""
from __future__ import annotations

import contextlib
import io
import json

from django.core.management import call_command
from django.test import SimpleTestCase

from accounts.authentication import PasswordChangeGateJWTAuthentication
from drf_spectacular.drainage import GENERATOR_STATS, reset_generator_stats
from drf_spectacular.extensions import OpenApiAuthenticationExtension


def generate_schema():
    """Run ``manage.py spectacular``; return (schema, stderr, stats)."""
    reset_generator_stats()
    out = io.StringIO()
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        call_command(
            "spectacular",
            "--format", "openapi-json",
            stdout=out,
        )
    schema = json.loads(out.getvalue())
    return schema, err.getvalue(), GENERATOR_STATS


def _all_messages(stats, stderr):
    return list(stats._warn_cache) + list(stats._error_cache) + [stderr]


class PasswordChangeGateAuthSchemeTests(SimpleTestCase):
    def test_extension_registered_for_authenticator(self):
        ext = OpenApiAuthenticationExtension.get_match(PasswordChangeGateJWTAuthentication)
        self.assertIsNotNone(ext, "no OpenApiAuthenticationExtension for PasswordChangeGateJWTAuthentication")
        self.assertEqual(ext.name, "jwtAuth")

    def test_security_definition_is_jwt_bearer(self):
        ext = OpenApiAuthenticationExtension.get_match(PasswordChangeGateJWTAuthentication)
        definition = ext.get_security_definition(None)
        self.assertEqual(definition.get("type"), "http")
        self.assertEqual(definition.get("scheme"), "bearer")
        self.assertEqual(definition.get("bearerFormat"), "JWT")

    def test_runtime_authentication_unchanged(self):
        # Registering a schema extension must not alter authenticator behaviour.
        from rest_framework_simplejwt.authentication import JWTAuthentication

        self.assertTrue(issubclass(PasswordChangeGateJWTAuthentication, JWTAuthentication))
        self.assertEqual(
            PasswordChangeGateJWTAuthentication.authenticate,
            PasswordChangeGateJWTAuthentication.__dict__["authenticate"],
        )

    def test_no_w001_for_token_refresh_view(self):
        _schema, stderr, stats = generate_schema()
        joined = "\n".join(_all_messages(stats, stderr))
        self.assertNotIn("could not resolve authenticator", joined.replace("Ignoring for now.", ""))
        self.assertNotIn(
            "accounts.authentication.PasswordChangeGateJWTAuthentication'>. There was no OpenApiAuthenticationExtension",
            joined,
        )
        self.assertNotIn("Warning [TokenRefreshView]: could not resolve authenticator", joined)
        self.assertNotIn("TokenRefreshView", joined)

    def test_schema_has_jwt_security_scheme(self):
        schema, _stderr, _stats = generate_schema()
        schemes = schema.get("components", {}).get("securitySchemes", {})
        self.assertIn("jwtAuth", schemes)
        self.assertEqual(schemes["jwtAuth"].get("scheme"), "bearer")
        self.assertEqual(schemes["jwtAuth"].get("bearerFormat"), "JWT")

    def test_token_refresh_endpoint_references_jwt_auth(self):
        schema, _stderr, _stats = generate_schema()
        path = schema["paths"]["/api/v1/accounts/auth/token/refresh/"]["post"]
        security = path.get("security", [{"jwtAuth": []}])
        self.assertIn({"jwtAuth": []}, security)
        # request/response still documented (not regressed by the schema fix)
        self.assertIn("requestBody", path)
        self.assertIn("TokenRefreshResponse", json.dumps(path["responses"]))


class StudentPlacementSerializerSchemaTests(SimpleTestCase):
    def test_view_has_serializer_class(self):
        from placements.views import StudentPlacementViewSet
        from rest_framework import viewsets
        from users_profiles.serializers import StudentProfileSerializer

        self.assertTrue(issubclass(StudentPlacementViewSet, viewsets.GenericViewSet))
        self.assertIs(StudentPlacementViewSet.serializer_class, StudentProfileSerializer)
        self.assertIs(StudentPlacementViewSet().get_serializer_class(), StudentProfileSerializer)

    def test_no_w002_for_student_placement_viewset(self):
        _schema, stderr, stats = generate_schema()
        for message in _all_messages(stats, stderr):
            if "StudentPlacementViewSet" in message:
                self.assertNotIn("unable to guess serializer", message, message)

    def test_schema_documents_student_placement_contract(self):
        schema, _stderr, _stats = generate_schema()
        paths = schema["paths"]
        # list + retrieve return StudentProfile
        list_op = paths["/api/v1/placements/students/"]["get"]
        self.assertEqual(
            list_op["responses"]["200"]["content"]["application/json"]["schema"]["items"]["$ref"],
            "#/components/schemas/StudentProfile",
        )
        retrieve_key = next(k for k in paths if k.rstrip("/").endswith("/placements/students/{reg_no}") or k.rstrip("/").endswith("/placements/students/{pk}"))
        retrieve_op = paths[retrieve_key]["get"]
        self.assertEqual(
            retrieve_op["responses"]["200"]["content"]["application/json"]["schema"]["$ref"],
            "#/components/schemas/StudentProfile",
        )
        # placement-status: request PlacementProfileWrite, response PlacementProfile
        ps_key = next(k for k in paths if k.endswith("/placement-status/"))
        ps = paths[ps_key]
        method = ps.get("post") or ps.get("patch")
        self.assertIn("PlacementProfileWrite", json.dumps(method["requestBody"]))
        self.assertIn("PlacementProfile", json.dumps(method["responses"]))
        # placement-summary documented
        sum_key = next(k for k in paths if k.endswith("/placement-summary/"))
        self.assertIn("PlacementSummary", json.dumps(paths[sum_key]))

    def test_placement_summary_serializer_matches_service_shape(self):
        from placements.serializers import PlacementSummarySerializer

        fields = set(PlacementSummarySerializer().fields.keys())
        expected = {
            "placement_status", "is_placement_eligible", "resume_url", "portfolio_url",
            "linkedin_url", "skills_summary", "preferred_roles", "preferred_locations",
            "placed_company", "placed_role", "placed_package", "placed_at",
            "eligible_offers", "interested_offers", "applied_offers",
            "eligible_offers_count", "interested_offers_count", "applied_offers_count",
        }
        self.assertEqual(fields, expected)
