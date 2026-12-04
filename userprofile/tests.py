import shutil
import tempfile

from django.contrib.auth.models import Group, User
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse

from userprofile.models import ProfileLink, UserProfile

# A 1x1 transparent GIF.
TINY_GIF = (
    b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01"
    b"\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"
)


class ProfileLinkModelTests(TestCase):
    def setUp(self):
        self.profile = UserProfile.objects.create(
            user=User.objects.create(username="member")
        )
        self.media_root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media_root, ignore_errors=True)

    def test_icon_url_and_upload_together_is_rejected(self):
        link = ProfileLink(
            profile=self.profile,
            site_name="Site",
            username="me",
            icon_url="https://example.com/logo.png",
            icon_upload=SimpleUploadedFile("logo.gif", TINY_GIF),
        )
        with self.assertRaises(ValidationError):
            link.full_clean()

    def test_icon_uses_the_url_when_nothing_is_uploaded(self):
        link = ProfileLink(
            profile=self.profile,
            site_name="Site",
            username="me",
            icon_url="https://example.com/logo.png",
        )
        self.assertEqual(link.icon, "https://example.com/logo.png")

    def test_icon_uses_the_upload(self):
        with override_settings(MEDIA_ROOT=self.media_root):
            link = ProfileLink.objects.create(
                profile=self.profile,
                site_name="Site",
                username="me",
                icon_upload=SimpleUploadedFile("logo.gif", TINY_GIF),
            )
            self.assertIn("link_icons/logo", link.icon)

    def test_no_icon_gives_empty_string(self):
        link = ProfileLink(profile=self.profile, site_name="Site", username="me")
        self.assertEqual(link.icon, "")


class WhoWeAreLinksTests(TestCase):
    def setUp(self):
        cache.clear()
        user = User.objects.create(username="jared", first_name="Jared")
        user.groups.add(Group.objects.create(name="Board"))
        self.profile = UserProfile.objects.create(user=user)

    def test_links_render_in_order_with_icons(self):
        ProfileLink.objects.create(
            profile=self.profile,
            site_name="Second",
            username="second-user",
            order=20,
        )
        ProfileLink.objects.create(
            profile=self.profile,
            site_name="Brand",
            username="brand-user",
            profile_url="https://example.com/brand-user",
            icon_url="https://example.com/brand-logo.svg",
            order=10,
        )

        content = self.client.get(reverse("who_we_are")).content.decode()

        self.assertIn('href="https://example.com/brand-user"', content)
        self.assertIn("url('https://example.com/brand-logo.svg')", content)
        self.assertLess(content.index("brand-user"), content.index("second-user"))
        # A link without a URL still shows its username, just not as a link.
        self.assertNotIn('href=""', content)

    def test_editing_a_link_shows_up_despite_page_cache(self):
        link = ProfileLink.objects.create(
            profile=self.profile, site_name="Site", username="old-name"
        )
        self.client.get(reverse("who_we_are"))  # warm the page cache

        link.username = "new-name"
        link.save()

        self.assertContains(self.client.get(reverse("who_we_are")), "new-name")


class CopyOtherLinksMigrationTests(TransactionTestCase):
    before = ("userprofile", "0006_profilelink")
    after = ("userprofile", "0007_copy_other_links_to_profilelink")

    def migrate_to(self, target):
        executor = MigrationExecutor(connection)
        executor.migrate([target])
        executor.loader.build_graph()
        return executor.loader.project_state([target]).apps

    def tearDown(self):
        # Leave the database at the latest schema for the other tests.
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())

    def test_json_links_become_rows(self):
        old_apps = self.migrate_to(self.before)
        OldUser = old_apps.get_model("auth", "User")
        OldProfile = old_apps.get_model("userprofile", "UserProfile")
        profile = OldProfile.objects.create(
            user=OldUser.objects.create(username="member"),
            other_links={
                "Instagram": {
                    "username": "member_ig",
                    "profile_url": "https://instagram.com/member_ig",
                    "icon": "https://example.com/ig.png",
                },
                "Blog": {"username": "member-blog"},
                "Broken": "not a dict",
            },
        )

        new_apps = self.migrate_to(self.after)
        Link = new_apps.get_model("userprofile", "ProfileLink")
        links = list(
            Link.objects.filter(profile_id=profile.id)
            .order_by("order")
            .values_list("site_name", "username", "profile_url", "icon_url")
        )

        # The old field's encoder saved keys sorted, so the site showed links alphabetically;
        # the copied rows keep that order.
        self.assertEqual(
            links,
            [
                ("Blog", "member-blog", "", ""),
                ("Broken", "Broken", "", ""),
                (
                    "Instagram",
                    "member_ig",
                    "https://instagram.com/member_ig",
                    "https://example.com/ig.png",
                ),
            ],
        )

    def test_migration_reverses(self):
        old_apps = self.migrate_to(self.before)
        OldUser = old_apps.get_model("auth", "User")
        OldProfile = old_apps.get_model("userprofile", "UserProfile")
        links = {
            "Site": {
                "username": "me",
                "profile_url": "https://example.com/me",
                "icon": "https://example.com/i.png",
            }
        }
        profile = OldProfile.objects.create(
            user=OldUser.objects.create(username="member"), other_links=links
        )

        self.migrate_to(self.after)
        restored_apps = self.migrate_to(self.before)

        restored = restored_apps.get_model("userprofile", "UserProfile").objects.get(
            id=profile.id
        )
        self.assertEqual(restored.other_links, links)
