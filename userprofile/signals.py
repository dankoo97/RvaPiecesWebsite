from django.core.cache import cache
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from .models import ProfileLink, UserProfile


@receiver([post_save, post_delete], sender=UserProfile)
@receiver([post_save, post_delete], sender=ProfileLink)
def clear_page_cache(sender, **kwargs):
    """Whole pages are cached for a day, so drop the cache to show profile edits right away."""
    cache.clear()
