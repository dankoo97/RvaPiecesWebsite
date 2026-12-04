from django.contrib import admin

from .models import ProfileLink, UserProfile


class ProfileLinkInline(admin.StackedInline):
    model = ProfileLink
    extra = 0
    fields = (
        ("site_name", "username", "order"),
        "profile_url",
        "icon_url",
        "icon_upload",
    )


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    inlines = [ProfileLinkInline]
