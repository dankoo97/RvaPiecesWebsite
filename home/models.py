from django.db import models
from django_ckeditor_5.fields import CKEditor5Field


class FaqQuerySet(models.QuerySet):
    def published(self):
        return self.filter(is_published=True)


class Faq(models.Model):
    question = models.CharField(max_length=255)
    answer = CKEditor5Field()
    order = models.PositiveIntegerField(
        default=0, help_text="Lower numbers are shown first."
    )
    is_published = models.BooleanField(
        default=True, help_text="Uncheck to hide this question from the FAQ page."
    )

    objects = FaqQuerySet.as_manager()

    class Meta:
        ordering = ["order", "id"]
        verbose_name = "FAQ"
        verbose_name_plural = "FAQs"

    def __str__(self):
        return self.question
