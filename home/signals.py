from django.core.cache import cache
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from .models import Faq


@receiver([post_save, post_delete], sender=Faq)
def clear_page_cache(sender, **kwargs):
    """Whole pages are cached for a day, so drop the cache to show FAQ edits right away."""
    cache.clear()
