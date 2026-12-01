from rest_framework.permissions import BasePermission

from .models import UserProfile

Role = UserProfile.Role


def get_role(user):
    """Return 'admin' / 'auditor' / 'technician' (lowercase, as stored), or None."""
    if not user or not user.is_authenticated:
        return None
    profile = getattr(user, "profile", None)  # None when no profile row exists
    if profile is not None:
        return profile.role
    # A superuser made with `createsuperuser` has no profile: treat as admin.
    return Role.ADMIN if user.is_superuser else None


class HasRole(BasePermission):
    """Allow only users whose role is in `allowed_roles`."""

    allowed_roles = ()

    def has_permission(self, request, view):
        return get_role(request.user) in self.allowed_roles


class IsAdmin(HasRole):  # user administration
    allowed_roles = (Role.ADMIN,)


class IsAuditorOrAdmin(HasRole):  # dashboard
    allowed_roles = (Role.AUDITOR, Role.ADMIN)


class IsTechnicianOrAdmin(HasRole):  # load / unload
    allowed_roles = (Role.TECHNICIAN, Role.ADMIN)