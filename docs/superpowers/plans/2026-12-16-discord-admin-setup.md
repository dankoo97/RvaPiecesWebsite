# Easier Discord Setup Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Organizers connect an event to Discord by pasting a channel link; the club bot posts shared games there; a test button confirms it works; game submission never crashes on missing/broken Discord setup.

**Architecture:** A small `discord_bot/client.py` sends messages as the bot via Discord's REST API and turns failures into organizer-readable `DiscordPostError`s. Webhooks (`Event.discord_webhook_urls`, `discord-webhook` package) are removed. An `EventAdminForm` turns a pasted channel link into the ID. The admin gets a test button; the submission form/view only share when a channel is set.

**Tech Stack:** Django, `requests`, django-crispy-forms, Bootstrap 5 JS, Cloud Run + Secret Manager.

**Spec:** `docs/superpowers/specs/2026-12-16-discord-admin-setup-design.md`

## Global Constraints

- Discord API base: `https://discord.com/api/v10`; header `Authorization: Bot {token}`; `timeout=10`.
- Every post: `allowed_mentions: {"parse": []}`.
- All posts go through `require_external_writes(...)` (`helpers/external_writes.py`) before any network call.
- The token is read from `settings.DISCORD_BOT_TOKEN` (env `DISCORD_BOT_TOKEN`, default `""`) and never appears in logs or messages.
- Channel link pattern: `^https://(?:(?:canary|ptb)\.)?discord(?:app)?\.com/channels/(?:\d+|@me)/(\d+)(?:/\d+)?/?$`
- Run tests: `DJANGO_SECRET_KEY=local-dev-only uv run python manage.py test` (never with `agent_settings`).

## Review Focus

1. Pasted channel value with surrounding whitespace → accepted after stripping. Test in Task 2.
2. Channel link to a specific message (`…/channels/<server>/<channel>/<message>`) → stores the channel ID, not the message ID. Test in Task 2.
3. Bot removed from the server / lacks permission (Discord 403) → organizer sees "can't post in that channel" advice, not a stack trace. Test in Task 1 (client) and Task 3 (button).
4. Discord rejects the post after the Lichess upload succeeded → redirect with a warning; game counts as added. Test in Task 4.
5. Event with no channel → submission page JS still runs (no null `addEventListener`). Guard in Task 4; checked manually in Task 5.

---

### Task 1: Bot message client; drop webhooks

**Files:**
- Create: `discord_bot/client.py`
- Modify: `RvaPiecesWebsite/settings.py` (`DISCORD_BOT_TOKEN` next to `DISCORD_PUBLIC_KEY`, line ~177)
- Modify: `events/models.py` (remove `discord_webhook_urls` field ~110 and its copy in `publish()` ~179; label/help text on `discord_channel_id`; rewrite `LichessStudy.share_to_discord` ~493 to use the client; drop the `discord_webhook` import)
- Modify: `events/admin.py` fieldset → `("discord_channel_id",)`
- Create: `events/migrations/0025_remove_event_discord_webhook_urls_and_more.py` (via `makemigrations`)
- Modify: `pyproject.toml`/`uv.lock` (`uv remove discord-webhook`)
- Modify: `helpers/tests.py` (~line 30–45: patch target changes from the webhook class to `discord_bot.client.requests.post`)
- Test: `discord_bot/tests.py` (new `PostToChannelTests`), `events/tests.py` (new `ShareToDiscordTests`)

**Interfaces:**
- Produces: `class DiscordPostError(Exception)` — `str(e)` is a sentence fit to show an organizer.
- Produces: `post_to_channel(channel_id: str, *, content: str | None = None, embeds: list[dict] | None = None) -> None`.
- Produces: `Event.discord_channel_id` with `verbose_name="Discord channel"`, help text: "Right-click the event's channel in Discord → Copy Link, and paste it here. Shared games are posted there, and the bot's slash commands know this channel is for this event."
- `LichessStudy.share_to_discord(game, lichess_chapter_id, white_player_discord=None, black_player_discord=None)` — signature unchanged; raises `DiscordPostError` / `ExternalWritesDisabled`.

- [ ] **Step 1: Write failing tests** (`@override_settings(DISCORD_BOT_TOKEN="tok")`, external writes enabled the way `helpers/tests.py` does it, `patch("discord_bot.client.requests.post")`):
  - success (`status_code=200`) → posted once to `https://discord.com/api/v10/channels/222/messages`, headers `{"Authorization": "Bot tok"}`, json has `content`, `embeds`, `allowed_mentions == {"parse": []}`, `timeout=10`.
  - `DISCORD_BOT_TOKEN=""` → `DiscordPostError` containing "isn't connected to the Discord bot"; `post` not called.
  - 403 with json `{"code": 50013}` → message contains "permission"; 403 `{"code": 50001}` → same advice; 404 `{"code": 10003}` → contains "Copy Link"; 500 with non-JSON body → contains "500".
  - `requests.ConnectionError` → `DiscordPostError` containing "couldn't reach Discord".
  - no error message contains `"tok"`.
  - external writes disabled → `ExternalWritesDisabled`, `post` not called.
  - `ShareToDiscordTests`: `study.share_to_discord(game, "c1")` with event channel `"222"` calls `post_to_channel("222", embeds=[embed])` where `embed["url"] == f"{study.study_url}/c1"`, `embed["image"]["url"]` ends with `/c1.gif`, title `"A vs B"` from PGN headers.
- [ ] **Step 2: Run, expect FAIL** (module missing).
- [ ] **Step 3: Implement.** Keep today's embed content (description, footer "This game was submitted via rvapieces.org", color `0x9246E3`, ISO timestamp). Remove field + webhook dep, run `uv run python manage.py makemigrations events`.
- [ ] **Step 4: Run full suite, expect PASS**; `makemigrations --check --dry-run` → "No changes detected".
- [ ] **Step 5: Commit** — "Post shared games as the Discord bot instead of through webhooks".

### Task 2: Admin form accepts a channel link

**Files:**
- Create: `events/admin_forms.py`
- Modify: `events/admin.py` (`form = EventAdminForm`)
- Test: `events/tests.py` (new `ChannelLinkTests`)

**Interfaces:**
- Produces: `parse_channel_id(value: str | None) -> str | None` (ID, or `None` for blank; raises `ValidationError` otherwise) and `class EventAdminForm(forms.ModelForm)` whose `clean_discord_channel_id` uses it.

- [ ] **Step 1: Write failing tests**

```python
class ChannelLinkTests(SimpleTestCase):
    def test_channel_link_becomes_id(self):
        self.assertEqual(parse_channel_id("https://discord.com/channels/111/222"), "222")
    def test_message_link_gives_channel(self):
        self.assertEqual(parse_channel_id("https://discord.com/channels/111/222/333"), "222")
    def test_bare_id_and_whitespace(self):
        self.assertEqual(parse_channel_id("  222 "), "222")
    def test_blank_is_none(self):
        self.assertIsNone(parse_channel_id(""))
        self.assertIsNone(parse_channel_id(None))
    def test_bad_value_explains(self):
        with self.assertRaisesMessage(ValidationError, "Copy Link"):
            parse_channel_id("#general")
```

  Plus one `TestCase` binding `EventAdminForm` with minimal valid Event data and a channel link → `form.is_valid()` and `cleaned_data["discord_channel_id"] == "222"`.
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement.** Error copy: "Paste the channel's link (right-click the channel in Discord → Copy Link) or its ID."
- [ ] **Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit** — "Accept a pasted Discord channel link in the event admin".

### Task 3: "Send test Discord message" admin button

**Files:**
- Modify: `events/models.py` (`Event.send_discord_test_message(self) -> None`)
- Modify: `events/admin.py` (`changeform_view`: `extra_context["show_test_discord"] = bool(obj and obj.discord_channel_id)`; `response_change` handles `"_test_discord"`)
- Modify: `templates/admin/events/submit_line.html` (input `name="_test_discord"`, value "Send test Discord message", after Archive)
- Test: `events/tests.py` (new `DiscordTestMessageTests`)

**Interfaces:**
- Consumes: `post_to_channel`, `DiscordPostError` (Task 1).
- Produces: `Event.send_discord_test_message()` → `post_to_channel(self.discord_channel_id, content=f"✅ Test from rvapieces.org: games shared for {self.name} will be posted here.")`.

- [ ] **Step 1: Write failing tests** (superuser logged in; POST the draft's change form data plus `_test_discord=1` to `reverse("admin:events_event_change", args=[pk])`; patch `events.models.post_to_channel`):
  - success → called with the event's channel ID, redirect to the same change page, message contains "Test message sent".
  - `DiscordPostError("The bot doesn't have permission…")` → redirect (no 500), error message contains that text.
  - `ExternalWritesDisabled` → warning message with its text.
  - change page without a channel lacks `name="_test_discord"`; with one, has it.
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement.** `response_change`: `DiscordPostError` → `messages.ERROR` with `str(e)`; `ExternalWritesDisabled` → `messages.WARNING`; always `redirect(request.path)`.
- [ ] **Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit** — "Add a Send test Discord message button to the event admin".

### Task 4: Submission page only shares when a channel is set

**Files:**
- Modify: `events/forms.py` (`LichessStudyGameSubmissionForm.__init__` ~215: layout uses the accordion only if `event.discord_channel_id`, else plain `Field("discord_game_orientation")`)
- Modify: `events/views.py` (share block ~295)
- Modify: `static/js/game-input-logic.js` (lines 346–356: look up the accordion once; attach listeners only if it exists)
- Test: `events/tests.py` (extend `UploadGameErrorTests`)

**Interfaces:**
- Consumes: `LichessStudy.share_to_discord` and `DiscordPostError` (Task 1).

- [ ] **Step 1: Write failing tests** (patch `LichessStudy.add_chapters` → `[{"id": "c1"}]`):
  - no channel, `share_to_discord="True"` → `share_to_discord` not called; redirect with success message.
  - no channel → upload page lacks `share-to-discord-accordion`, contains `discord_game_orientation`.
  - channel set → page contains `share-to-discord-accordion`.
  - channel set, `share_to_discord` raises `DiscordPostError("x")` → 302; messages include the Lichess success and a warning containing "sharing to Discord failed".
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement.** View: share only `if share_to_discord and study.event.discord_channel_id`; catch `(DiscordPostError, ExternalWritesDisabled)` → `logger.warning` + `messages.warning(request, "Your game was added to Lichess, but sharing to Discord failed. An organizer can use the event's \"Send test Discord message\" button to see why.")`.
- [ ] **Step 4: Run full suite, expect PASS.**
- [ ] **Step 5: Commit** — "Only offer Share to Discord when the event has a channel".

### Task 5: Deploy config, docs, and a check in the running app

**Files:**
- Modify: `deploy/env/prod.yaml` (add `secrets:` → `DISCORD_BOT_TOKEN: "DISCORD_BOT_TOKEN:latest"`, with a comment that dev doesn't need it because external writes are off there)
- Modify: `README.md` Discord section: the token's Secret Manager name, the Secret Accessor grant, the bot's needed permissions (Send Messages, Embed Links), and that organizers just paste the channel link.

- [ ] **Step 1:** Edit both files; confirm the merge renders: `yq eval-all '. as $f ireduce ({}; . * $f)' deploy/env/common.yaml deploy/env/prod.yaml | yq '.secrets'` lists `DISCORD_BOT_TOKEN` alongside the existing ones (skip if `yq` isn't installed and say so).
- [ ] **Step 2:** Use the `run-rvapieces` skill: start the site, log into admin, open a draft event. Paste a channel link → saved value is the ID; paste `#general` → friendly error; help text visible; test button appears (expect the external-writes warning locally, not a crash).
- [ ] **Step 3:** Open the event's game upload page with and without a channel: no JS console errors, board works, orientation selectable. Screenshot the admin Discord section.
- [ ] **Step 4: Commit** — "Give production the Discord bot token and document the setup".
