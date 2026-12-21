from routes.admin import admin_bp
from routes.auth import auth_bp
from routes.claims import claims_bp
from routes.dept_admin import dept_admin_bp
from routes.items import items_bp
from routes.matches import matches_bp
from routes.meta import meta_bp
from routes.notifications import notifications_bp

ALL_BLUEPRINTS = [
    meta_bp,
    auth_bp,
    items_bp,
    matches_bp,
    claims_bp,
    notifications_bp,
    admin_bp,
    dept_admin_bp,
]
