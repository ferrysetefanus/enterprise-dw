"""Apache Superset configuration for the NovaRetail local development stack."""
import os

SECRET_KEY = os.environ.get(
    "SUPERSET_SECRET_KEY", "novaretail-dev-secret-key-change-me"
)

# Superset metadata is kept in SQLite inside the superset-home volume so the
# stack remains a single Docker Compose deployment without a third database.
SQLALCHEMY_DATABASE_URI = os.environ.get(
    "SUPERSET_METADATA_DB_URI", "sqlite:////app/superset_home/superset.db"
)
SQLALCHEMY_TRACK_MODIFICATIONS = False

# Local course environment: plain HTTP on localhost:8088.
WTF_CSRF_ENABLED = True
TALISMAN_ENABLED = False
SESSION_COOKIE_SECURE = False
ENABLE_PROXY_FIX = True

# SQL Lab is the main teaching surface. Learners may query the DW through the
# pre-registered read/write development account.
PREVENT_UNSAFE_DB_CONNECTIONS = False
FEATURE_FLAGS = {
    "ENABLE_TEMPLATE_PROCESSING": True,
    "DASHBOARD_RBAC": True,
    "EMBEDDED_SUPERSET": False,
}
ROW_LIMIT = 5000
SUPERSET_WEBSERVER_TIMEOUT = 120

# Keep startup deterministic for health checks.
SUPERSET_LOAD_EXAMPLES = False
