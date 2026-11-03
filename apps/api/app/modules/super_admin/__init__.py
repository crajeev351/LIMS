"""Super Admin Administration Module."""

from app.modules.super_admin.auth import SuperAdminAuthService
from app.modules.super_admin.permissions import get_current_super_admin, require_permission
from app.modules.super_admin.router import auth_router

__all__ = [
    "SuperAdminAuthService",
    "auth_router",
    "get_current_super_admin",
    "require_permission",
]
