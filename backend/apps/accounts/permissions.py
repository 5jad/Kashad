from ninja.security import SessionAuth

from apps.core.errors import ApiError


class RoleAuth(SessionAuth):
    """Session auth (with CSRF on unsafe methods) that also requires one of `roles`.

    No session → 401. Logged in without the role → 403.
    """

    def __init__(self, *roles: str):
        super().__init__(csrf=True)
        self.roles = set(roles)

    def authenticate(self, request, key):
        user = super().authenticate(request, key)
        if user is None:
            return None
        if not user.is_active:
            return None
        if self.roles and not self.roles.intersection(user.roles):
            raise ApiError(
                403, "forbidden", "ما عندك صلاحية لهذا الإجراء.", {"required_roles": sorted(self.roles)}
            )
        return user


authenticated = RoleAuth()
admin_only = RoleAuth("admin")
