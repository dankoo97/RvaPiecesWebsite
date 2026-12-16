import json

from django.test import TestCase, override_settings
from django.urls import reverse
from nacl.signing import SigningKey

SIGNING_KEY = SigningKey.generate()
PUBLIC_KEY = SIGNING_KEY.verify_key.encode().hex()


def post_interaction(client, payload, *, key=SIGNING_KEY, timestamp="1700000000"):
    """POST `payload` to the interactions endpoint, signed the way Discord signs it."""
    body = json.dumps(payload).encode()
    signature = key.sign(timestamp.encode() + body).signature.hex()
    return client.post(
        reverse("discord_interactions"),
        body,
        content_type="application/json",
        HTTP_X_SIGNATURE_ED25519=signature,
        HTTP_X_SIGNATURE_TIMESTAMP=timestamp,
    )


@override_settings(DISCORD_PUBLIC_KEY=PUBLIC_KEY)
class InteractionEndpointTests(TestCase):
    def test_ping_gets_pong(self):
        response = post_interaction(self.client, {"type": 1})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"type": 1})

    def test_wrong_key_is_rejected(self):
        response = post_interaction(self.client, {"type": 1}, key=SigningKey.generate())
        self.assertEqual(response.status_code, 401)

    def test_missing_headers_are_rejected(self):
        response = self.client.post(
            reverse("discord_interactions"), "{}", content_type="application/json"
        )
        self.assertEqual(response.status_code, 401)

    def test_garbage_signature_is_rejected(self):
        response = self.client.post(
            reverse("discord_interactions"),
            "{}",
            content_type="application/json",
            HTTP_X_SIGNATURE_ED25519="not-hex",
            HTTP_X_SIGNATURE_TIMESTAMP="1",
        )
        self.assertEqual(response.status_code, 401)

    @override_settings(DISCORD_PUBLIC_KEY="")
    def test_unconfigured_key_rejects_everything(self):
        self.assertEqual(post_interaction(self.client, {"type": 1}).status_code, 401)

    def test_get_not_allowed(self):
        self.assertEqual(
            self.client.get(reverse("discord_interactions")).status_code, 405
        )

    def test_unknown_interaction_type_is_bad_request(self):
        self.assertEqual(post_interaction(self.client, {"type": 99}).status_code, 400)
