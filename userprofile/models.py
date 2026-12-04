from django.core.exceptions import ValidationError
from django.db import models
from django_ckeditor_5.fields import CKEditor5Field


# Create your models here.
class BoardManager(models.Manager):
    custom_order_by_group = [
        "President",
        "Treasurer",
        "Secretary",
        "Club Tournament Director",
        "Tournament Director",
        "Photographer",
        "Web Admin",
        "Board",
        "Volunteer",
    ]

    def get_queryset(self):
        return super().get_queryset().filter(user__groups__name="Board")


class UserProfile(models.Model):
    user = models.OneToOneField("auth.User", on_delete=models.CASCADE)
    bio = CKEditor5Field(blank=True)
    coaching_description = CKEditor5Field(blank=True)

    discord = models.CharField(max_length=50, blank=True)
    chess_com = models.CharField(max_length=50, blank=True)
    lichess = models.CharField(max_length=50, blank=True)
    image = models.ImageField(upload_to="media/images/profile_images/", blank=True)

    objects = models.Manager()
    board = BoardManager()

    def __str__(self):
        return f"{self.user.first_name} {self.user.last_name}"


class ProfileLink(models.Model):
    """A link on a member's bio to an account somewhere else (a website, a club, a social site)."""

    profile = models.ForeignKey(
        UserProfile, on_delete=models.CASCADE, related_name="links"
    )
    site_name = models.CharField(
        max_length=100, help_text="The website's name, e.g. Instagram."
    )
    username = models.CharField(
        max_length=100, help_text="Shown next to the icon on the bio."
    )
    profile_url = models.URLField(
        "Profile URL",
        max_length=500,
        blank=True,
        help_text="Where the link goes. Leave empty to show the username without a link.",
    )
    icon_url = models.URLField(
        "Icon URL",
        max_length=500,
        blank=True,
        help_text="Link to the site's official logo, so updates to it show up automatically.",
    )
    icon_upload = models.ImageField(
        "Uploaded icon",
        upload_to="media/images/link_icons/",
        blank=True,
        help_text="Or upload an icon. Use one or the other; with neither, a globe icon is shown.",
    )
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return f"{self.site_name}: {self.username}"

    def clean(self):
        if self.icon_url and self.icon_upload:
            raise ValidationError(
                "Use either an icon URL or an uploaded icon, not both. "
                "Clear one of them and save again."
            )

    @property
    def icon(self):
        if self.icon_upload:
            return self.icon_upload.url
        return self.icon_url
