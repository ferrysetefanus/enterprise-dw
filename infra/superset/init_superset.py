"""Register the NovaRetail DW PostgreSQL connection idempotently."""
import os
import sys

from superset.app import create_app


def main() -> int:
    database_name = "NovaRetail DW (PostgreSQL)"
    sqlalchemy_uri = os.environ.get(
        "DW_SQLALCHEMY_URI",
        "postgresql+psycopg2://dw_user:dw_pass@pg-dw:5432/novaretail_dw",
    )

    app = create_app()
    with app.app_context():
        from superset import db
        from superset.models.core import Database

        existing = (
            db.session.query(Database)
            .filter(Database.database_name == database_name)
            .one_or_none()
        )
        if existing is None:
            existing = Database(database_name=database_name)
            db.session.add(existing)

        existing.set_sqlalchemy_uri(sqlalchemy_uri)
        existing.expose_in_sqllab = True
        existing.allow_ctas = False
        existing.allow_cvas = False
        existing.allow_dml = False
        existing.allow_run_async = False
        existing.allow_file_upload = False
        db.session.commit()
        print(f"[superset-init] Registered database '{database_name}'")

    return 0


if __name__ == "__main__":
    sys.exit(main())
