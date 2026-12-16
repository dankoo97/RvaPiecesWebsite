# Discord Bot Link Commands Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Members can type `/schedule` or `/event <name>` in the club's Discord and get a link (or an event card) to the right page on the site.

**Architecture:** A new `discord_bot` Django app exposes one POST endpoint that Discord calls for every interaction (HTTP interactions, no gateway connection). The endpoint verifies Discord's Ed25519 signature, then dispatches to plain functions that build the JSON reply from published events. A management command registers the slash-command definitions with Discord.

**Tech Stack:** Django 5, PyNaCl (signature check), `requests` (already installed, used for registration), existing `events.calendar_feed.event_occurrences` for "next date".

**Spec:** `docs/superpowers/specs/2026-12-16-discord-bot-links-design.md`

## Global Constraints

- Only `Event.objects.public()` events are ever shown, suggested or matched. Never drafts or archived events.
- Command replies are public in the channel. Only the "couldn't find it" / "which event?" replies are ephemeral (`flags: 64`).
- Links are absolute, built from `settings.SITE_URL`, so dev links point at dev.
- Run tests with: `DJANGO_SECRET_KEY=local-dev-only uv run python manage.py test` (no API keys needed).
- Deploy settings change only through `deploy/env/*.yaml`.
- Plan-level call (differs from the spec): only the **public key** is deployed, as a plain env var, because it's public. The bot token and application ID are only needed to register commands, which is run locally, so they stay out of the running site and out of Secret Manager.

## Review Focus

1. A request with missing or garbage signature headers, a non-JSON body, or `DISCORD_PUBLIC_KEY` unset must return 401. It must not crash with a 500, because Discord deliberately sends bad signatures when the endpoint URL is saved. Tested in Task 1.
2. A draft or archived event shares its name and `discord_channel_id` with the published copy (because `publish()` copies them). Typing the draft's slug or name, or running `/event` in a channel that only a draft points to, must not surface the draft. Tested in Tasks 2 and 3.
3. An event with no calendar, or nothing in the next 180 days, must still get a card, just without the "Next" field. Tested in Task 2.
4. Autocomplete with an empty string should list published events (at most 25), not error or return nothing. Tested in Task 3.
5. An event icon stored with a relative URL (local storage) versus an absolute one (GCS) must yield a valid absolute thumbnail URL either way. Tested in Task 2.

---

## File Structure

- `discord_bot/__init__.py`, `discord_bot/apps.py`: app boilerplate (`DiscordBotConfig`).
- `discord_bot/signature.py`: Ed25519 verification only.
- `discord_bot/views.py`: the endpoint. Verify, parse, route by interaction type.
- `discord_bot/commands.py`: command definitions, command and autocomplete handlers, embed building, URL helper.
- `discord_bot/urls.py`: one route.
- `discord_bot/management/commands/register_discord_commands.py`: PUT definitions to Discord.
- `discord_bot/tests.py`: all tests for the app.
- Modify: `RvaPiecesWebsite/settings.py`, `RvaPiecesWebsite/urls.py`, `pyproject.toml` + `uv.lock`, `deploy/env/prod.yaml`, `deploy/env/dev.yaml`, `README.md`.

---

### Task 1: Signed interactions endpoint (PING)

**Files:**
- Create: `discord_bot/__init__.py`, `discord_bot/apps.py`, `discord_bot/signature.py`, `discord_bot/views.py`, `discord_bot/urls.py`, `discord_bot/tests.py`
- Modify: `RvaPiecesWebsite/settings.py`, `RvaPiecesWebsite/urls.py`, `pyproject.toml`, `uv.lock`

**Interfaces:**
- Produces: `verify_signature(public_key_hex: str, signature_hex: str, timestamp: str, body: bytes) -> bool` in `discord_bot/signature.py`
- Produces: URL name `discord_interactions` at path `/discord/interactions/`
- Produces: settings `DISCORD_PUBLIC_KEY` (env, default `""`) and `SITE_URL` (env, default `"http://127.0.0.1:8000"`, trailing `/` stripped)
- Produces: test helpers in `discord_bot/tests.py`: `SIGNING_KEY`, `PUBLIC_KEY`, `post_interaction(client, payload, *, key=SIGNING_KEY, timestamp="1700000000")`

- [ ] **Step 1: Add the dependency.** Run `uv add pynacl`. Expected: `pyproject.toml` and `uv.lock` updated.

- [ ] **Step 2: Write the failing tests** in `discord_bot/tests.py`:

```python
import json
from django.test import TestCase, override_settings
from django.urls import reverse
from nacl.signing import SigningKey

SIGNING_KEY = SigningKey.generate()
PUBLIC_KEY = SIGNING_KEY.verify_key.encode().hex()


def post_interaction(client, payload, *, key=SIGNING_KEY, timestamp="1700000000"):
    body = json.dumps(payload).encode()
    signature = key.sign(timestamp.encode() + body).signature.hex()
    return client.post(
        reverse("discord_interactions"), body, content_type="application/json",
        HTTP_X_SIGNATURE_ED25519=signature, HTTP_X_SIGNATURE_TIMESTAMP=timestamp,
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
        response = self.client.post(reverse("discord_interactions"), "{}", content_type="application/json")
        self.assertEqual(response.status_code, 401)

    def test_garbage_signature_is_rejected(self):
        response = self.client.post(
            reverse("discord_interactions"), "{}", content_type="application/json",
            HTTP_X_SIGNATURE_ED25519="not-hex", HTTP_X_SIGNATURE_TIMESTAMP="1",
        )
        self.assertEqual(response.status_code, 401)

    @override_settings(DISCORD_PUBLIC_KEY="")
    def test_unconfigured_key_rejects_everything(self):
        self.assertEqual(post_interaction(self.client, {"type": 1}).status_code, 401)

    def test_get_not_allowed(self):
        self.assertEqual(self.client.get(reverse("discord_interactions")).status_code, 405)

    def test_unknown_interaction_type_is_bad_request(self):
        self.assertEqual(post_interaction(self.client, {"type": 99}).status_code, 400)
```

- [ ] **Step 3: Run them to make sure they fail.** Run `DJANGO_SECRET_KEY=local-dev-only uv run python manage.py test discord_bot`. Expected: errors (app/module not found).

- [ ] **Step 4: Implement.**
  - `verify_signature`: build `nacl.signing.VerifyKey(bytes.fromhex(public_key_hex))` and verify `timestamp.encode() + body` against `bytes.fromhex(signature_hex)`. Return `False` on `BadSignatureError`, `ValueError` or an empty key. Never raise.
  - `interactions` view in `views.py`: decorated with `@csrf_exempt` and `@require_POST`. Return 401 unless the signature verifies. Return 400 on non-JSON. Type 1 → `JsonResponse({"type": 1})`. Other types → 400 for now (Tasks 2 and 3 add 2 and 4).
  - Add `"discord_bot.apps.DiscordBotConfig"` to `INSTALLED_APPS`, add the two settings, and add `path("discord/", include("discord_bot.urls"))` to the root URLconf.

- [ ] **Step 5: Run the tests.** Same command. Expected: 7 tests OK. Then run the full suite and expect everything OK.

- [ ] **Step 6: Commit.** `git add discord_bot RvaPiecesWebsite/settings.py RvaPiecesWebsite/urls.py pyproject.toml uv.lock && git commit -m "Add a signed endpoint for Discord interactions"`

---

### Task 2: `/schedule` and `/event` commands

**Files:**
- Create: `discord_bot/commands.py`
- Modify: `discord_bot/views.py`, `discord_bot/tests.py`

**Interfaces:**
- Consumes: `post_interaction`, `PUBLIC_KEY` (Task 1); `events.calendar_feed.event_occurrences(event, start, end) -> list[tuple[datetime, datetime | None]]`
- Produces in `discord_bot/commands.py`:
  - `COMMANDS: list[dict]` (exact copy below)
  - `site_url(path_or_url: str) -> str`: returns the input unchanged if it starts with `http`, otherwise `settings.SITE_URL + path`
  - `next_meeting(event) -> datetime | None`: the first occurrence from `timezone.now()` to now + 180 days
  - `event_embed(event) -> dict`
  - `handle_command(interaction: dict) -> dict`: the full response body
  - Constants `NOT_FOUND = "I couldn't find that event. Try /schedule to see everything coming up."` and `WHICH_EVENT = "Which event? Start typing a name, or use /schedule to see everything coming up."`

```python
COMMANDS = [
    {"name": "schedule", "type": 1, "description": "Link to the RVA Pieces schedule"},
    {"name": "event", "type": 1, "description": "Link to an RVA Pieces event",
     "options": [{"name": "name", "type": 3, "description": "Which event",
                  "required": False, "autocomplete": True}]},
]
```

Rules for `handle_command` (type 2, `interaction["data"]["name"]`):
- `schedule` → `{"type": 4, "data": {"content": f"Here's the schedule: {site_url('/events/schedule/')}"}}`
- `event` with option `name` = V → the published event with `slug == V`, falling back to `name__iexact == V`.
- `event` with no name → the published event with `discord_channel_id == interaction["channel_id"]`, using the latest `published_at` if several match. If none matches, reply `WHICH_EVENT`.
- Found → `{"type": 4, "data": {"embeds": [event_embed(event)]}}`. Not found → `{"type": 4, "data": {"content": NOT_FOUND, "flags": 64}}`. Unknown command → the same shape with content `"I don't know that command."`.

The `event_embed` dict has these keys:
- `title`: event name
- `url`: absolute event page link
- `description`: `short_description`
- `fields`:
  - `{"name": "Next", "value": "Tue Nov 24, 6:00 PM", "inline": True}`, only when `next_meeting` returns a date. Format it in local time without platform-specific `%-I`.
  - `{"name": "Location", ...}`, only when the event has a location.
  - `{"name": "Links", "value": "[Pairings](url) · [Standings](url)"}`, only listing links that are set, and only when at least one is set.
- `thumbnail`: `{"url": site_url(event.icon.url)}`, only when the event has an icon.

The colour is the implementer's choice.

- [ ] **Step 1: Write the failing tests** in a new `CommandTests` class with `@override_settings(DISCORD_PUBLIC_KEY=PUBLIC_KEY, SITE_URL="https://example.org")`. In `setUp`, build the "Club Night" event with the same Tuesday/Thursday 6–9pm Eastern `CalendarEntry` as `events/tests.py` `CalendarFeedTests.setUp`, plus `discord_channel_id="111"` and `tournament_pairings_link="https://p.example/x"`. Freeze time with `patch("django.utils.timezone.now", return_value=datetime.datetime(2026, 11, 20, 12, tzinfo=datetime.timezone.utc))`. Add a helper `command(name, channel_id="999", **options)` that posts `{"type": 2, "channel_id": channel_id, "data": {"name": name, "options": [{"name": k, "type": 3, "value": v} for k, v in options.items()]}}`.

  The tests:
  - `test_schedule_links_schedule`: content == `"Here's the schedule: https://example.org/events/schedule/"`, and `"flags"` is not in data.
  - `test_event_by_slug`: `embeds[0]["title"] == "Club Night"`, `url == "https://example.org/events/event/club-night/"`, field `Next` == `"Tue Nov 24, 6:00 PM"`, field `Location` == `"Richmond, VA"`, field `Links` == `"[Pairings](https://p.example/x)"`.
  - `test_event_by_name_case_insensitive`: `name="club night"` finds it.
  - `test_event_without_calendar_has_no_next_field`: no field named `Next`.
  - `test_draft_and_archived_not_found`: create draft `slug="club-night-draft"` and archived `slug="old-night"`. Each slug returns content `NOT_FOUND` with `flags == 64`.
  - `test_event_channel_default`: no options with `channel_id="111"` → Club Night embed.
  - `test_draft_only_channel_asks_which_event`: a draft with `discord_channel_id="222"`, no options with `channel_id="222"` → content `WHICH_EVENT` with `flags == 64`.
  - `test_relative_icon_made_absolute`: set `event.icon.name = "media/images/events/x.png"` and save. The thumbnail url starts with `"https://example.org/"`. Also a unit test that `site_url("https://cdn.example/x.png")` returns it unchanged.

- [ ] **Step 2: Run them to make sure they fail.** Run `... manage.py test discord_bot`. Expected: the new tests fail (type 2 returns 400).

- [ ] **Step 3: Implement** `commands.py` per the Interfaces above, and route type 2 in the view to `JsonResponse(handle_command(payload))`.

- [ ] **Step 4: Run the tests.** Expected: all `discord_bot` tests OK, and the full suite OK.

- [ ] **Step 5: Commit.** `git commit -am "Answer /schedule and /event from Discord"` (add `discord_bot/commands.py` first).

---

### Task 3: Event-name autocomplete

**Files:**
- Modify: `discord_bot/commands.py`, `discord_bot/views.py`, `discord_bot/tests.py`

**Interfaces:**
- Consumes: Task 2's fixtures and helper pattern.
- Produces: `handle_autocomplete(interaction: dict) -> dict`, which returns `{"type": 8, "data": {"choices": [{"name": e.name, "value": e.slug}, ...]}}`. It takes the focused option's value, matches published events with `name__icontains`, orders by `-is_promoted, name`, and caps the list at 25.

- [ ] **Step 1: Write the failing tests** (`AutocompleteTests`, same settings). Post `{"type": 4, "channel_id": "1", "data": {"name": "event", "options": [{"name": "name", "type": 3, "value": V, "focused": True}]}}`.
  - `test_matches_published_by_substring`: V=`"night"` → choices == `[{"name": "Club Night", "value": "club-night"}]`, even though a draft and an archived event also contain "Night".
  - `test_empty_input_lists_published`: V=`""` with 30 published events → exactly 25 choices.

- [ ] **Step 2: Run them to make sure they fail.** Expected: 400 for type 4.

- [ ] **Step 3: Implement** `handle_autocomplete` and route type 4 in the view.

- [ ] **Step 4: Run the tests.** Expected: all OK.

- [ ] **Step 5: Commit.** `git commit -am "Suggest published events as members type /event"`

---

### Task 4: Command registration, deploy settings, docs

**Files:**
- Create: `discord_bot/management/__init__.py`, `discord_bot/management/commands/__init__.py`, `discord_bot/management/commands/register_discord_commands.py`
- Modify: `discord_bot/tests.py`, `deploy/env/prod.yaml`, `deploy/env/dev.yaml`, `README.md`

**Interfaces:**
- Consumes: `COMMANDS` (Task 2).
- Produces: `python manage.py register_discord_commands`. It reads `DISCORD_APPLICATION_ID` and `DISCORD_BOT_TOKEN` from `os.environ`, not from settings, so they never become site settings. It PUTs `COMMANDS` to `https://discord.com/api/v10/applications/{app_id}/commands` with header `Authorization: Bot {token}` and `timeout=10`. It raises `CommandError` if either variable is missing or the response isn't 2xx, and prints the names it registered.

- [ ] **Step 1: Write the failing tests** (`RegisterCommandTests`), patching `requests.put` in the command module:
  - `test_puts_definitions`: with both env vars set via `patch.dict(os.environ, ...)` and `put` returning `status_code=200`, call `call_command("register_discord_commands")`. Assert `put` was called once with the exact URL, `json=COMMANDS` and the `Bot` header.
  - `test_missing_env_raises`: without the env vars → `CommandError`, and `put` is not called.
  - `test_discord_error_raises`: `put` returns `status_code=401` → `CommandError`.

- [ ] **Step 2: Run them to make sure they fail.** Expected: `Unknown command`.

- [ ] **Step 3: Implement** the command.

- [ ] **Step 4: Update the deploy settings.**
  - `prod.yaml` gets `SITE_URL: "https://rvapieces.org"` and `DISCORD_PUBLIC_KEY: "<prod app public key>"`.
  - `dev.yaml` gets `SITE_URL: "https://dev---rva-pieces-website-7er2of6acq-uk.a.run.app"` and `DISCORD_PUBLIC_KEY: "<test app public key>"`.
  - Get both keys from Dan. If he doesn't have them yet, use `""`: the endpoint then rejects everything, which is safe.

- [ ] **Step 5: Add a short "Discord bot" section to `README.md`.** It covers where the endpoint is (`/discord/interactions/`), that `DISCORD_PUBLIC_KEY` lives in `deploy/env`, and how to register commands: `DISCORD_APPLICATION_ID=... DISCORD_BOT_TOKEN=... uv run python manage.py register_discord_commands`. It should also say to rerun registration whenever `COMMANDS` changes.

- [ ] **Step 6: Run the full suite.** Expected: OK.

- [ ] **Step 7: Commit.** `git commit -am "Register Discord slash commands and configure the bot per environment"` (add the new files first).

---

## Rollout (manual, by Dan, after merge to dev)

1. In the Discord Developer Portal, create a test application and add it to a test server. Put its public key in `dev.yaml` if Task 4 left it blank.
2. Once dev is deployed, set the app's **Interactions Endpoint URL** to `https://dev---rva-pieces-website-7er2of6acq-uk.a.run.app/discord/interactions/`. Discord checks the URL when it's saved.
3. Run `register_discord_commands` with the test app's ID and token, then try `/schedule` and `/event` in the test server.
4. Repeat steps 1–3 with the production app and `https://rvapieces.org/discord/interactions/` after the change ships to main.
