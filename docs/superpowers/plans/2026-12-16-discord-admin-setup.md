# Easier Discord Setup Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Organizers connect an event to Discord from the admin by pasting links, can test the webhook, and game submission never crashes on missing/broken Discord setup.

**Architecture:** Replace the `Event.discord_webhook_urls` JSON field with a typed `discord_study_webhook_url` URLField (data migration keeps existing values). An `EventAdminForm` validates the webhook and turns a pasted channel link into an ID. A "Send test message" admin button posts via the webhook. The game submission form/view only offer and attempt sharing when a webhook exists.

**Tech Stack:** Django, django-crispy-forms, `discord-webhook` package, Bootstrap 5 JS.

**Spec:** `docs/superpowers/specs/2026-12-16-discord-admin-setup-design.md`

## Global Constraints

- Only the "study" (shared games) webhook. No other webhook kinds.
- Existing `discord_webhook_urls["study"]` values must survive the migration.
- All Discord posts go through `require_external_writes(...)` (`helpers/external_writes.py`).
- Run tests: `DJANGO_SECRET_KEY=local-dev-only uv run python manage.py test` (never with `agent_settings`).
- Webhook pattern: `^https://(?:(?:canary|ptb)\.)?discord(?:app)?\.com/api/webhooks/\d+/[\w-]+/?$`
- Channel link pattern: `^https://(?:(?:canary|ptb)\.)?discord(?:app)?\.com/channels/(?:\d+|@me)/(\d+)(?:/\d+)?/?$`

## Review Focus

1. Pasted values with surrounding whitespace (common when copying) → accepted after stripping. Test in Task 2.
2. Existing event whose JSON has no `"study"` key, is `null`, or is `{}` → migration leaves the new field blank, no crash. Test in Task 1.
3. Channel link to a specific message (`…/channels/<server>/<channel>/<message>`) → stores the channel ID, not the message ID. Test in Task 2.
4. Discord rejects the post (bad/deleted webhook) after the Lichess upload succeeded → user is redirected with a warning, the game counts as added. Test in Task 4.
5. Event with no webhook → submission page JS still runs (no null `addEventListener`). Covered by the guard in Task 4; checked manually in Task 5.

---

### Task 1: Typed webhook field + data migration

**Files:**
- Modify: `events/models.py` (field at line ~110, `publish()` ~179, `share_to_discord` ~508)
- Create: `events/migrations/0025_event_discord_study_webhook_url.py` (add field, RunPython copy, remove old field — one migration, three operations)
- Test: `events/tests.py` (new `DiscordWebhookFieldTests`), `helpers/tests.py` (update line ~41 mock usage if it relied on the JSON)

**Interfaces:**
- Produces: `Event.discord_study_webhook_url: URLField(blank=True, max_length=300, verbose_name="Discord webhook for shared games", help_text=…)`; `Event.discord_channel_id` gets `verbose_name="Discord channel"` and help text (field type unchanged). `Event.discord_webhook_urls` is removed.
- Produces: `migrations/0025` exposes module-level `copy_study_webhook(apps, schema_editor)` so it can be tested directly.

- [ ] **Step 1: Write failing tests**

```python
class DiscordWebhookFieldTests(TestCase):
    URL = "https://discord.com/api/webhooks/123/abc-DEF"

    def test_publish_copies_webhook(self):
        draft = Event.objects.create(name="Club Night", discord_study_webhook_url=self.URL)
        self.assertEqual(draft.publish().discord_study_webhook_url, self.URL)

    def test_migration_copies_study_webhook(self):
        mig = importlib.import_module("events.migrations.0025_event_discord_study_webhook_url")
        # fake apps: an object whose get_model returns a stand-in exposing the rows below
        rows = [SimpleNamespace(discord_webhook_urls={"study": f" {self.URL} "}, discord_study_webhook_url="", save=Mock()),
                SimpleNamespace(discord_webhook_urls={}, discord_study_webhook_url="", save=Mock()),
                SimpleNamespace(discord_webhook_urls=None, discord_study_webhook_url="", save=Mock()),
                SimpleNamespace(discord_webhook_urls=[], discord_study_webhook_url="", save=Mock())]
        # ... call mig.copy_study_webhook(fake_apps, None)
        self.assertEqual(rows[0].discord_study_webhook_url, self.URL)
        for r in rows[1:]:
            self.assertEqual(r.discord_study_webhook_url, "")
```

(Old migration 0013 defaulted to `list`, so `[]` rows can exist.)

- [ ] **Step 2: Run, expect FAIL** — `uv run python manage.py test events.tests.DiscordWebhookFieldTests` → field/module missing.

- [ ] **Step 3: Implement.** Model field + help text:
  - webhook: "In Discord: channel settings → Integrations → Webhooks → New Webhook → Copy Webhook URL. Games people share will be posted there."
  - channel: "Right-click the event's channel in Discord → Copy Link, and paste it here. Lets the bot's slash commands know which event this channel is for."
  Migration: AddField, `RunPython(copy_study_webhook, migrations.RunPython.noop)` (strip value, only if dict with truthy `"study"`; save with `update_fields`), RemoveField. Update `publish()` and `share_to_discord` to use the new field. Update `events/admin.py` fieldset to `("discord_study_webhook_url", "discord_channel_id")` so the admin still loads.

- [ ] **Step 4: Run full suite, expect PASS** (`makemigrations --check --dry-run` reports no changes).

- [ ] **Step 5: Commit** — "Replace Discord webhook JSON with a plain webhook link field".

### Task 2: Admin form validation and channel-link parsing

**Files:**
- Create: `events/admin_forms.py`
- Modify: `events/admin.py` (`form = EventAdminForm`)
- Test: `events/tests.py` (new `EventAdminFormTests`)

**Interfaces:**
- Consumes: Task 1 field names.
- Produces: `class EventAdminForm(forms.ModelForm)` with `clean_discord_study_webhook_url() -> str` and `clean_discord_channel_id() -> str | None`; module-level `parse_channel_id(value: str) -> str | None` (returns ID or `None` for blank; raises `ValidationError` otherwise).

- [ ] **Step 1: Write failing tests**

```python
class EventAdminFormTests(SimpleTestCase):
    def test_channel_link_becomes_id(self):
        self.assertEqual(parse_channel_id("https://discord.com/channels/111/222"), "222")
    def test_message_link_gives_channel(self):
        self.assertEqual(parse_channel_id("https://discord.com/channels/111/222/333"), "222")
    def test_bare_id_and_whitespace(self):
        self.assertEqual(parse_channel_id("  222 "), "222")
    def test_blank_channel_is_none(self):
        self.assertIsNone(parse_channel_id(""))
    def test_bad_channel_explains(self):
        with self.assertRaisesMessage(ValidationError, "Copy Link"):
            parse_channel_id("#general")
```

Plus form-level (`TestCase`, bind `EventAdminForm(data={...minimum required Event fields...})`):
- valid webhook with surrounding spaces → `cleaned_data` is stripped URL;
- `"https://example.com/hook"` → error on `discord_study_webhook_url` containing "Discord webhook link";
- blank webhook → valid, `""`.

- [ ] **Step 2: Run, expect FAIL** (import error).
- [ ] **Step 3: Implement** using the Global Constraints patterns. Error copy: webhook — "That doesn't look like a Discord webhook link. It should start with https://discord.com/api/webhooks/"; channel — "Paste the channel's link (right-click the channel in Discord → Copy Link) or its ID."
- [ ] **Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit** — "Validate the Discord webhook and accept channel links in the event admin".

### Task 3: "Send test message" admin button

**Files:**
- Modify: `events/models.py` (new `Event.send_discord_test_message(self) -> None`)
- Modify: `events/admin.py` (`changeform_view` sets `extra_context["show_test_discord"] = bool(obj and obj.discord_study_webhook_url)`; `response_change` handles `"_test_discord"`)
- Modify: `templates/admin/events/submit_line.html` (input `name="_test_discord"`, value "Send test Discord message", after Archive)
- Test: `events/tests.py` (new `DiscordTestMessageTests`)

**Interfaces:**
- Consumes: `Event.discord_study_webhook_url`.
- Produces: `Event.send_discord_test_message()` — calls `require_external_writes("Sending a Discord test message")`, posts `DiscordWebhook(url=..., content=f"✅ Test from rvapieces.org: shared games for {self.name} will appear here.").execute()`, raises `RuntimeError` with Discord's status if the response is not 2xx.

- [ ] **Step 1: Write failing tests** (log in a superuser, POST to `reverse("admin:events_event_change", args=[draft.pk])` with the draft's form data plus `_test_discord=1`, patch `events.models.DiscordWebhook`, `override_settings` to enable external writes the same way `helpers/tests.py` does):
  - success → webhook constructed with the event's URL, `execute` called once, redirect back to the change page, message contains "Test message sent".
  - `execute` returns a response with `status_code=404` → message contains "Discord didn't accept" and the page still redirects (no 500).
  - external writes disabled → warning message with the `ExternalWritesDisabled` text, webhook not constructed.
  - change page for an event without a webhook doesn't contain `name="_test_discord"`; with one, it does.
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement.** In `response_change`, catch `ExternalWritesDisabled` → `messages.WARNING`; other exceptions → `logger.exception` + `messages.ERROR` "Discord didn't accept the test message ({e}). Check the webhook link."; always `redirect(request.path)`.
- [ ] **Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit** — "Add a Send test Discord message button to the event admin".

### Task 4: Submission page only shares when a webhook exists

**Files:**
- Modify: `events/forms.py` (`LichessStudyGameSubmissionForm.__init__` stores `self.event`; layout uses the accordion only if `event.discord_study_webhook_url`, else plain `Field("discord_game_orientation")`)
- Modify: `events/views.py` (share block ~295)
- Modify: `static/js/game-input-logic.js` (lines 346–356: look up the accordion once; attach listeners only if it exists)
- Test: `events/tests.py` (extend `UploadGameErrorTests`)

**Interfaces:**
- Consumes: `Event.discord_study_webhook_url`, `LichessStudy.share_to_discord(...)` (unchanged signature).

- [ ] **Step 1: Write failing tests** (patch `LichessStudy.add_chapters` to return `[{"id": "c1"}]`):
  - no webhook, `share_to_discord="True"` posted → `share_to_discord` not called, redirect to event page with success message.
  - no webhook → GET of upload page doesn't contain `share-to-discord-accordion` but does contain `discord_game_orientation`.
  - webhook set → GET contains `share-to-discord-accordion`.
  - webhook set, `share_to_discord` raises `requests.RequestException("boom")` → redirect (302), messages include "added to Lichess" success and a warning containing "sharing to Discord failed".
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement.** View: share only `if share_to_discord and study.event.discord_study_webhook_url`; wrap the loop in `try/except Exception` → `logger.exception` + `messages.warning(request, "Your game was added to Lichess, but sharing to Discord failed. An organizer can check the event's Discord webhook.")`. JS guard: `const discordAccordion = document.getElementById('share-to-discord-accordion'); if (discordAccordion) { …existing two listeners… }`.
- [ ] **Step 4: Run full suite, expect PASS.**
- [ ] **Step 5: Commit** — "Only offer Share to Discord when the event has a webhook".

### Task 5: Check it in the running app

- [ ] Use the `run-rvapieces` skill: start the site, log into admin, open a draft event.
- [ ] Paste a channel link → saved value is the channel ID; paste `https://example.com` as webhook → friendly error shown; help text visible.
- [ ] With a webhook set, "Send test Discord message" shows (external writes are off locally, so expect the warning message, not a crash).
- [ ] Open the event's game upload page with and without a webhook: no JS console errors, board still works, orientation selectable.
- [ ] Screenshot the Discord admin section for the PR.
