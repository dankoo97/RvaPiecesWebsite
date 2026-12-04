import importlib
import re

from django.core.cache import cache
from django.test import TestCase
from django.urls import resolve, reverse

from home.models import Faq

seed = importlib.import_module("home.migrations.0002_seed_faqs")


class FaqPageTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_shows_seeded_faqs_in_order(self):
        response = self.client.get(reverse("faq"))

        self.assertEqual(response.status_code, 200)
        questions = [faq.question for faq in response.context["faqs"]]
        self.assertEqual(questions, [question for question, _ in seed.FAQS])

    def test_hides_unpublished_faqs(self):
        faq = Faq.objects.first()
        faq.is_published = False
        faq.save()

        response = self.client.get(reverse("faq"))

        self.assertNotContains(response, faq.question)

    def test_edit_shows_up_despite_page_cache(self):
        self.client.get(reverse("faq"))  # warm the page cache

        faq = Faq.objects.first()
        faq.question = "A brand new question?"
        faq.save()

        self.assertContains(self.client.get(reverse("faq")), "A brand new question?")

    def test_seeded_internal_links_resolve(self):
        for _, answer in seed.FAQS:
            for href in re.findall(r'href="(/[^"#]*)', answer):
                with self.subTest(href=href):
                    resolve(href)
