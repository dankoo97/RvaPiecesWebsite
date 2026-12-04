from django.db import migrations


def copy_json_links_to_rows(apps, schema_editor):
    UserProfile = apps.get_model("userprofile", "UserProfile")
    ProfileLink = apps.get_model("userprofile", "ProfileLink")

    links = []
    for profile in UserProfile.objects.exclude(other_links={}):
        if not isinstance(profile.other_links, dict):
            continue
        for position, (site_name, value) in enumerate(profile.other_links.items()):
            value = value if isinstance(value, dict) else {}
            links.append(
                ProfileLink(
                    profile=profile,
                    site_name=str(site_name)[:100],
                    username=str(value.get("username") or site_name)[:100],
                    profile_url=str(value.get("profile_url") or "")[:500],
                    icon_url=str(value.get("icon") or "")[:500],
                    order=(position + 1) * 10,
                )
            )
    ProfileLink.objects.bulk_create(links)


def copy_rows_back_to_json(apps, schema_editor):
    UserProfile = apps.get_model("userprofile", "UserProfile")
    ProfileLink = apps.get_model("userprofile", "ProfileLink")

    for profile in UserProfile.objects.all():
        rows = ProfileLink.objects.filter(profile=profile).order_by("order", "id")
        profile.other_links = {
            link.site_name: {
                "username": link.username,
                "profile_url": link.profile_url,
                # Uploaded icons have no place in the old JSON; only URLs carry over.
                "icon": link.icon_url,
            }
            for link in rows
        }
        profile.save(update_fields=["other_links"])
    ProfileLink.objects.all().delete()


class Migration(migrations.Migration):
    dependencies = [("userprofile", "0006_profilelink")]

    operations = [
        migrations.RunPython(copy_json_links_to_rows, copy_rows_back_to_json),
    ]
