from rest_framework.permissions import BasePermission
from rest_framework.exceptions import PermissionDenied
from accounts.models import Role

#: Roles that run the front desk and the lead pipeline. ``ADMISSION_COUNSELOR`` is kept
#: as a legacy alias so tokens issued before the role transition keep working.
LEAD_DESK_ROLES = (Role.RECEPTIONIST, Role.ADMISSION_COUNSELOR)


class HasRolePermission(BasePermission):
    """
    Custom permission to grant access based on allowed roles.
    Usage: permission_classes = [HasRolePermission(Role.SUPER_ADMIN, Role.BRANCH_ADMIN)]
    """
    def __init__(self, *allowed_roles):
        self.allowed_roles = allowed_roles

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        if request.user.is_superuser:
            return True
        if not request.user.role:
            return False
        return request.user.role.code in self.allowed_roles


class IsSuperAdmin(BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and (
            request.user.is_superuser or (request.user.role and request.user.role.code == Role.SUPER_ADMIN)
        ))

class IsBranchAdmin(BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.role and (
            request.user.role.code in [Role.SUPER_ADMIN, Role.BRANCH_ADMIN]
        ))

class IsAdminOrCounselorReadOnly(BasePermission):
    """
    Full CRUD for SUPER_ADMIN / BRANCH_ADMIN (and superusers).
    Read-only (GET/HEAD/OPTIONS) for RECEPTIONIST (and the legacy ADMISSION_COUNSELOR)
    on published docs.
    All other roles / unauthenticated requests are rejected.
    """

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if user.is_superuser:
            return True
        role_code = getattr(user.role, "code", None) if getattr(user, "role", None) else None
        if role_code in [Role.SUPER_ADMIN, Role.BRANCH_ADMIN]:
            return True
        if role_code in LEAD_DESK_ROLES:
            return request.method in ("GET", "HEAD", "OPTIONS")
        return False


class IsAdmissionCounselor(BasePermission):
    """Legacy name retained for compatibility. Now also admits RECEPTIONIST."""

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.role and (
            request.user.role.code in [Role.SUPER_ADMIN, Role.BRANCH_ADMIN, *LEAD_DESK_ROLES]
        ))


class IsReceptionistOrAdmin(BasePermission):
    """Reception desk, plus the administrative roles that always outrank it."""

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.role and (
            request.user.role.code in [Role.SUPER_ADMIN, Role.BRANCH_ADMIN, *LEAD_DESK_ROLES]
        ))

class IsTeacher(BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.role and (
            request.user.role.code in [Role.SUPER_ADMIN, Role.BRANCH_ADMIN, Role.TEACHER]
        ))

class IsStudent(BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.role and (
            request.user.role.code == Role.STUDENT
        ))

class IsParent(BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.role and (
            request.user.role.code == Role.PARENT
        ))

class IsHR(BasePermission):
    """Human Resources desk. Super admins always pass; branch scope is enforced per-object."""
    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        if request.user.is_superuser:
            return True
        return bool(request.user.role and (
            request.user.role.code in [Role.SUPER_ADMIN, Role.HR]
        ))

class IsAccountant(BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.role and (
            request.user.role.code in [Role.SUPER_ADMIN, Role.BRANCH_ADMIN, Role.ACCOUNTANT]
        ))

class IsReceptionist(BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.role and (
            request.user.role.code in [Role.SUPER_ADMIN, Role.BRANCH_ADMIN, *LEAD_DESK_ROLES]
        ))


class RequirePasswordChangeNotPending(BasePermission):
    """Block a provisioned account until it replaces its temporary password.

    When ``user.must_change_password`` is True (e.g. a newly admitted student
    given a server-generated temporary password), every endpoint is denied
    EXCEPT sign-in (handled separately, unauthenticated), reading own session
    (``auth/me``), replacing the password (``auth/change-password``), using the
    existing recovery flow (``auth/forgot-password`` / ``auth/reset-password``),
    and signing out. Student authentication itself is unaffected: the account
    can still authenticate; it just cannot use protected resources until the
    temporary password is replaced. Unauthenticated requests pass through to
    ``IsAuthenticated``.
    """

    message = 'Password change required: replace your temporary password before continuing.'
    code = 'password_change_required'

    #: Path suffixes reachable while a password change is pending.
    ALLOWED_PATHS = (
        '/api/v1/accounts/auth/change-password/',
        '/api/v1/accounts/auth/me/',
        '/api/v1/accounts/auth/logout/',
        '/api/v1/accounts/auth/forgot-password/',
        '/api/v1/accounts/auth/reset-password/',
    )

    def has_permission(self, request, view):
        user = getattr(request, 'user', None)
        if user is None or not getattr(user, 'is_authenticated', False):
            return True
        if not getattr(user, 'must_change_password', False):
            return True
        path = request.path or ''
        normalized = path if path.endswith('/') else path + '/'
        if any(normalized == allowed for allowed in self.ALLOWED_PATHS):
            return True
        raise PermissionDenied(self.message)
