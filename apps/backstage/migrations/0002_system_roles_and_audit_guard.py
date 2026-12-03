"""System roles (Dono, Editor, Revisor, Analista) and the database guard of the audit log.

The roles come from `permissions.SYSTEM_ROLES`; a test keeps the rows equal to it, so changing a
system role's grants means a new data migration, reviewed like any other.

The trigger makes the audit table append-only below the ORM too: UPDATE and DELETE raise, except
the one update Django itself issues when a user account is deleted (`actor` → NULL, every other
column untouched), so removing a person keeps the trail with their username at that moment.
TRUNCATE (test database teardown) does not fire row triggers.
"""

from django.db import migrations

GUARD = """
CREATE OR REPLACE FUNCTION backstage_auditlog_append_only() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'UPDATE'
       AND NEW.actor_id IS NULL
       AND (to_jsonb(NEW) - 'actor_id') = (to_jsonb(OLD) - 'actor_id') THEN
        RETURN NEW;
    END IF;
    RAISE EXCEPTION 'backstage_auditlog is append-only';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER backstage_auditlog_append_only
BEFORE UPDATE OR DELETE ON backstage_auditlog
FOR EACH ROW EXECUTE FUNCTION backstage_auditlog_append_only();
"""

UNGUARD = """
DROP TRIGGER IF EXISTS backstage_auditlog_append_only ON backstage_auditlog;
DROP FUNCTION IF EXISTS backstage_auditlog_append_only();
"""


def catalog_at_this_point(Role) -> set[str]:
    """The codenames the database accepts at this migration: the frozen list of 0001's constraint.

    `SYSTEM_ROLES` is read live, so a codename added to the catalog later (with its own migration,
    which grants it) must not reach a fresh database here, before the constraint knows it.
    """
    for constraint in Role._meta.constraints:
        if constraint.name == "backstage_role_permissions_in_catalog":
            return set(dict(constraint.condition.children)["permissions__contained_by"])
    raise LookupError("backstage_role_permissions_in_catalog")


def create_roles(apps, schema_editor):
    from apps.backstage.permissions import SYSTEM_ROLES

    Role = apps.get_model("backstage", "Role")
    allowed = catalog_at_this_point(Role)
    for role in SYSTEM_ROLES:
        Role.objects.update_or_create(
            slug=role["slug"],
            defaults={
                "name": role["name"],
                "rank": role["rank"],
                "description": role["description"],
                "permissions": [code for code in role["permissions"] if code in allowed],
                "is_system": True,
            },
        )


def drop_roles(apps, schema_editor):
    Role = apps.get_model("backstage", "Role")
    Role.objects.filter(is_system=True, memberships__isnull=True).delete()


class Migration(migrations.Migration):
    dependencies = [("backstage", "0001_initial")]

    operations = [
        migrations.RunSQL(GUARD, UNGUARD),
        migrations.RunPython(create_roles, drop_roles),
    ]
