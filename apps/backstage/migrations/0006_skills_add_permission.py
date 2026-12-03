"""`skills.add` joins the catalog: the check constraints are regenerated and the system roles that
should hold it (Owner, Editor) get it. The grant is frozen here, not read from `permissions.py`, so
this migration means the same thing whatever the catalog becomes later.
"""

from django.conf import settings
from django.db import migrations, models

GRANTED_TO = ("owner", "editor")
CODENAME = "skills.add"


def grant(apps, schema_editor):
    Role = apps.get_model("backstage", "Role")
    for role in Role.objects.filter(slug__in=GRANTED_TO, is_system=True):
        if CODENAME not in role.permissions:
            # Keep catalog order: right after "skills.view".
            codes = list(role.permissions)
            index = codes.index("skills.view") + 1 if "skills.view" in codes else len(codes)
            codes.insert(index, CODENAME)
            role.permissions = codes
            role.save(update_fields=["permissions"])


def revoke(apps, schema_editor):
    Role = apps.get_model("backstage", "Role")
    Membership = apps.get_model("backstage", "Membership")
    for role in Role.objects.all():
        if CODENAME in role.permissions:
            role.permissions = [code for code in role.permissions if code != CODENAME]
            role.save(update_fields=["permissions"])
    for member in Membership.objects.all():
        extra = [code for code in member.extra_permissions if code != CODENAME]
        revoked = [code for code in member.revoked_permissions if code != CODENAME]
        if extra != member.extra_permissions or revoked != member.revoked_permissions:
            member.extra_permissions, member.revoked_permissions = extra, revoked
            member.save(update_fields=["extra_permissions", "revoked_permissions"])


class Migration(migrations.Migration):
    dependencies = [
        ("backstage", "0005_totp_sealed_secret"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="membership",
            name="backstage_membership_extra_in_catalog",
        ),
        migrations.RemoveConstraint(
            model_name="membership",
            name="backstage_membership_revoked_in_catalog",
        ),
        migrations.RemoveConstraint(
            model_name="role",
            name="backstage_role_permissions_in_catalog",
        ),
        migrations.AddConstraint(
            model_name="membership",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    (
                        "extra_permissions__contained_by",
                        [
                            "projects.view",
                            "projects.add",
                            "projects.edit",
                            "projects.publish",
                            "projects.delete",
                            "media.view",
                            "media.upload",
                            "media.delete",
                            "skills.view",
                            "skills.add",
                            "skills.edit",
                            "profile.view",
                            "profile.edit",
                            "legal.view",
                            "legal.edit",
                            "legal.publish",
                            "analytics.view",
                            "consent.view",
                            "consent.export",
                            "team.view",
                            "team.manage",
                            "audit.view",
                        ],
                    )
                ),
                name="backstage_membership_extra_in_catalog",
            ),
        ),
        migrations.AddConstraint(
            model_name="membership",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    (
                        "revoked_permissions__contained_by",
                        [
                            "projects.view",
                            "projects.add",
                            "projects.edit",
                            "projects.publish",
                            "projects.delete",
                            "media.view",
                            "media.upload",
                            "media.delete",
                            "skills.view",
                            "skills.add",
                            "skills.edit",
                            "profile.view",
                            "profile.edit",
                            "legal.view",
                            "legal.edit",
                            "legal.publish",
                            "analytics.view",
                            "consent.view",
                            "consent.export",
                            "team.view",
                            "team.manage",
                            "audit.view",
                        ],
                    )
                ),
                name="backstage_membership_revoked_in_catalog",
            ),
        ),
        migrations.AddConstraint(
            model_name="role",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    (
                        "permissions__contained_by",
                        [
                            "projects.view",
                            "projects.add",
                            "projects.edit",
                            "projects.publish",
                            "projects.delete",
                            "media.view",
                            "media.upload",
                            "media.delete",
                            "skills.view",
                            "skills.add",
                            "skills.edit",
                            "profile.view",
                            "profile.edit",
                            "legal.view",
                            "legal.edit",
                            "legal.publish",
                            "analytics.view",
                            "consent.view",
                            "consent.export",
                            "team.view",
                            "team.manage",
                            "audit.view",
                        ],
                    )
                ),
                name="backstage_role_permissions_in_catalog",
            ),
        ),
        migrations.RunPython(grant, revoke),
    ]
