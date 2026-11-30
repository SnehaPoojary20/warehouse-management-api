from rest_framework.permissions import BasePermission
from .models import UserProfile

Role = UserProfile.Role



def get_role(user):
    if not user or not user.is_authenticated:
        return None
    profile = getattr(user, "profile", None)

    if not profile is not None:
        return profile.role

    return Role.ADMIN if user.is_superuser else None



class HasRole(BasePermission):
    allowed_roles=()

    def has_permission(self,request, view):
        return get_role(request.user) in self.allowed_roles

    

class IsAdmin(HasRole):
    allowed_roles(Role.ADMIN,)



class IsAuditorOrAdmin(HasRole):
    allowed_roles(Role.AUDITOR, Role.ADMIN)

    

class IsTechnicianOrAdmin(HasRole):
    allowed_roles(Role.TECHNICIAN, Role.ADMIN)