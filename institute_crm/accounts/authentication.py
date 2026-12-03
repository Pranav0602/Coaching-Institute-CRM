"""
Custom DRF authentication: JWT + first-login password-change gate.

``PasswordChangeGateJWTAuthentication`` is a drop-in replacement for SimpleJWT's
``JWTAuthentication``. It delegates all token verification to the parent class
(so authentication, role/branch resolution and token lifetimes are unchanged)
and then, for an authenticated user whose ``must_change_password`` flag is set
(e.g. a newly admitted student holding a server-generated temporary password),
denies access to everything except:

* reading own session            ``auth/me``
* replacing the password         ``auth/change-password``
* existing recovery flow         ``auth/forgot-password`` / ``auth/reset-password``
* signing out                    ``auth/logout``

Student authentication itself is not weakened: the account can still obtain a
token; it simply cannot use protected resources until the temporary password is
replaced. Unauthenticated requests are unaffected (parent returns ``None`` and
``IsAuthenticated`` handles them); ``AllowAny`` views are unaffected.
"""
from __future__ import annotations

from rest_framework_simplejwt.authentication import JWTAuthentication

from institute_crm.exceptions import PermissionDeniedError

#: Paths reachable while ``must_change_password`` is pending (normalized, trailing slash).
ALLOWED_WHILE_PASSWORD_CHANGE_PENDING = frozenset(
    {
        "/api/v1/accounts/auth/change-password/",
        "/api/v1/accounts/auth/me/",
        "/api/v1/accounts/auth/logout/",
        "/api/v1/accounts/auth/forgot-password/",
        "/api/v1/accounts/auth/reset-password/",
    }
)

PASSWORD_CHANGE_REQUIRED = (
    "Password change required: replace your temporary password before continuing."
)


def password_change_pending_allowed(path: str) -> bool:
    normalized = path if path.endswith("/") else path + "/"
    return normalized in ALLOWED_WHILE_PASSWORD_CHANGE_PENDING


class PasswordChangeGateJWTAuthentication(JWTAuthentication):
    def authenticate(self, request):
        result = super().authenticate(request)
        if result is None:
            return None
        user, validated_token = result
        if getattr(user, "must_change_password", False):
            if not password_change_pending_allowed(request.path or ""):
                raise PermissionDeniedError(PASSWORD_CHANGE_REQUIRED, code="password_change_required")
        return user, validated_token
