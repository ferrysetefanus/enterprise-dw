"""Apache Superset configuration for the NovaRetail Enterprise DW course.

The metadata database lives in the ``superset_home`` Docker volume. The
NovaRetail DW PostgreSQL connection is registered by ``bootstrap.sh``.
"""

import os

SECRET_KEY = os.environ.get(
    "SUPERSET_SECRET_KEY", "novaretail-superset-dev-secret-key-change-me"
)

# Metadata database for Superset itself (dashboards, users, datasets, ...).
SQLALCHEMY_DATABASE_URI = "sqlite:////app/superset_home/superset.db"

# The course runs locally behind Docker; disable CSRF for the lab UI so that
# scripted bootstrap/import commands are frictionless.
WTF_CSRF_ENABLED = False
TALISMAN_ENABLED = False
ENABLE_PROXY_FIX = True

# Keep chart payloads small enough for the browser lab.
ROW_LIMIT = 5000
SUPERSET_WEBSERVER_TIMEOUT = 120

# Allow participants to query the local PostgreSQL containers.
PREVENT_UNSAFE_DB_CONNECTIONS = False

FEATURE_FLAGS = {
    "ENABLE_TEMPLATE_PROCESSING": True,
    "DASHBOARD_NATIVE_FILTERS": True,
    "DASHBOARD_CROSS_FILTERS": True,
    "ENABLE_EXPLORE_DRAG_AND_DROP": True,
}

# Stable defaults for the English-language course UI.
BABEL_DEFAULT_LOCALE = "en"
LANGUAGES = {"en": {"flag": "us", "name": "English"}}
