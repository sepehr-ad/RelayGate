"""Convert legacy provider routes to the generic HTTPS gateway."""

from alembic import op
import sqlalchemy as sa


revision = "0002_generic_provider"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("routes", sa.Column("payload_format", sa.String(20), nullable=False, server_default="json"))
    if op.get_bind().dialect.name != "sqlite":
        op.alter_column("routes", "payload_format", server_default=None)

    bind = op.get_bind()
    legacy_routes = bind.execute(
        sa.text(
            "SELECT r.id, r.operation, r.template, r.sender "
            "FROM routes r JOIN providers p ON p.id = r.provider_id "
            "WHERE p.kind <> 'generic_http'"
        )
    ).mappings().all()

    routes = sa.table(
        "routes",
        sa.column("id", sa.Integer),
        sa.column("operation", sa.String),
        sa.column("path", sa.String),
        sa.column("input_mapping", sa.JSON),
        sa.column("fixed_values", sa.JSON),
        sa.column("payload_format", sa.String),
    )
    for route in legacy_routes:
        if route["operation"] == "verify":
            path = "/v1/{{credential}}/verify/lookup.json"
            mapping = {"receptor": "receptor", "token": "token", "token2": "token2", "token3": "token3", "token10": "token10", "token20": "token20"}
            fixed = {"template": route["template"]}
        else:
            path = "/v1/{{credential}}/sms/send.json"
            mapping = {"receptor": "receptor", "message": "message", "localid": "localid"}
            fixed = {"sender": route["sender"]} if route["sender"] else {}
        bind.execute(
            routes.update().where(routes.c.id == route["id"]).values(
                operation="generic",
                path=path,
                input_mapping=mapping,
                fixed_values=fixed,
                payload_format="form",
            )
        )

    providers = sa.table(
        "providers",
        sa.column("kind", sa.String),
        sa.column("config", sa.JSON),
    )
    bind.execute(
        providers.update().where(providers.c.kind != "generic_http").values(
            kind="generic_http",
            config={"auth_type": "path", "auth_name": "", "auth_prefix": "", "static_headers": {}, "allow_private": False},
        )
    )


def downgrade() -> None:
    op.drop_column("routes", "payload_format")
