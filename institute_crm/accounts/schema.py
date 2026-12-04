"""drf-spectacular schema extensions for ``accounts``.

Registered automatically: defining an ``OpenApiAuthenticationExtension``
subclass appends it to drf-spectacular's registry. Imported from
``AccountsConfig.ready`` when ``drf_spectacular`` is installed (it is optional;
see ``institute_crm.settings.HAS_SPECTACULAR``).

This only affects OpenAPI *documentation* - it does not touch runtime
authentication. ``PasswordChangeGateJWTAuthentication`` is unchanged; it is a
drop-in ``JWTAuthentication`` whose extra first-login gate is invisible to
schema generation. The security scheme therefore matches SimpleJWT's: an HTTP
bearer token in ``Authorization: Bearer <JWT>``.
"""
from __future__ import annotations

from drf_spectacular.extensions import OpenApiAuthenticationExtension
from drf_spectacular.plumbing import build_bearer_security_scheme_object


class PasswordChangeGateJWTAuthenticationScheme(OpenApiAuthenticationExtension):
    """OpenAPI security scheme for ``PasswordChangeGateJWTAuthentication``.

    Resolves ``drf_spectacular.W001`` ("no OpenApiAuthenticationExtension
    registered"). ``target_class`` is a dotted string so registration order
    relative to app loading does not matter. Runtime behaviour of the
    authenticator is not modified.
    """

    target_class = "accounts.authentication.PasswordChangeGateJWTAuthentication"
    name = "jwtAuth"

    def get_security_definition(self, auto_schema):
        # Match SimpleJWT defaults: AUTH_HEADER_TYPES=("Bearer",), header
        # "Authorization". `rest_framework_simplejwt` reads `SIMPLE_JWT`.
        try:
            from rest_framework_simplejwt.settings import api_settings

            header_name = getattr(api_settings, "AUTH_HEADER_NAME", "HTTP_AUTHORIZATION")
            token_prefix = api_settings.AUTH_HEADER_TYPES[0] if api_settings.AUTH_HEADER_TYPES else "Bearer"
        except Exception:  # pragma: no cover - defensive; SimpleJWT is a hard dep
            header_name = "HTTP_AUTHORIZATION"
            token_prefix = "Bearer"

        scheme = build_bearer_security_scheme_object(
            header_name=header_name,
            token_prefix=token_prefix,
            bearer_format="JWT",
        )
        scheme["description"] = (
            "JWT bearer token (SimpleJWT). Send `Authorization: Bearer <access-token>`. "
            "This authenticator additionally blocks users with "
            "`must_change_password=true` from all endpoints except "
            "`auth/me`, `auth/change-password`, `auth/forgot-password`, "
            "`auth/reset-password`, and `auth/logout` until the temporary "
            "password is replaced (HTTP 403 `password_change_required`)."
        )
        return scheme
