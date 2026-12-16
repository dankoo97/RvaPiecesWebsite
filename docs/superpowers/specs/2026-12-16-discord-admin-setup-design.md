# Easier Discord setup for events — design

## Intent
Club organizers who aren't technical should be able to connect an event to Discord from the
admin without asking the developer. Today that means creating a webhook by hand, typing JSON,
and digging up a channel ID with Discord's Developer Mode. First step of a broader "make
updating easier" push.

## Goals
- Connecting an event to Discord is one field: paste the channel's link (right-click → Copy
  Link). The site stores the channel ID. A bare ID still works.
- Shared games are posted by the club's bot into that channel. No webhooks.
- Help text under the field says how to get the link.
- A "Send test Discord message" button on the event's admin page confirms the bot can post
  there, with a plain-language reason if it can't.
- The game submission page only offers "Share to Discord" when the event has a channel, and a
  Discord failure after the Lichess upload doesn't turn into an error page.

## Non-goals
- Webhooks of any kind, and other post kinds (announcements, results).
- Making the Discord field editable on published events (still: edit draft, republish).
- A bot token on the dev site: dev has `EXTERNAL_WRITES_ENABLED=False`, so it never posts.

## Anti-goals
- Breaking the slash commands, which already use `discord_channel_id`.
- Breaking the game-input page script when the Discord section isn't rendered.
- The bot token ending up in the repo or in a log line.

## Constraints
- The bot is in the club's server with Send Messages and Embed Links (done by Dan, 2026-12-16).
- The token lives in Secret Manager as `DISCORD_BOT_TOKEN` and reaches the site through
  `deploy/env/prod.yaml` `secrets:`. The secret must exist, with Secret Accessor granted to
  `django-gcs-access@rva-pieces-website.iam.gserviceaccount.com`, before this deploys to prod,
  or the deploy fails.

## Approaches
1. **Bot posts directly to the event's channel (picked).** One field, reused by the slash
   commands; nothing hidden to go stale. Posts show under the bot's name/avatar.
2. Bot creates a webhook in the channel on save, site keeps posting via webhooks. Same one-field
   experience, but needs Manage Webhooks, keeps a second stored secret per event, and can drift
   if someone deletes the webhook in Discord.
3. Keep hand-made webhooks, just validate them and add help text. Least work; organizers still
   have to create webhooks.

## Design
- **Sending (`discord_bot/client.py`, new):** `post_to_channel(channel_id, *, content=None,
  embeds=None)` calls `require_external_writes`, then `POST
  https://discord.com/api/v10/channels/{id}/messages` with `Authorization: Bot <token>`,
  `allowed_mentions: {"parse": []}`, timeout 10. Non-2xx raises `DiscordPostError` with a
  sentence an organizer can act on: missing token → "isn't connected to the Discord bot";
  403 (50001/50013) → bot can't see or post in that channel, check its permissions;
  404 (10003) → no such channel, re-copy the link; else → Discord's status and message.
  Token comes from `settings.DISCORD_BOT_TOKEN` and is never logged.
- **Model (`events/models.py`):** remove `discord_webhook_urls` (migration; existing values are
  dropped — the webhooks stay in Discord until someone deletes them). `discord_channel_id` gets
  a label "Discord channel" and help text. `LichessStudy.share_to_discord` builds the same embed
  as today as a dict and sends it with `post_to_channel(self.event.discord_channel_id, ...)`.
  The `discord-webhook` dependency is removed.
- **Admin form (`events/admin_forms.py`, new):** channel accepts digits, or
  `https://discord.com/channels/<server>/<channel>[/<message>]` → stores `<channel>`; anything
  else is an error explaining how to copy the link.
- **Test button:** "Send test Discord message" in the change form submit row (same pattern as
  `_publish`), shown when the event has a channel. After save, posts a short message; success
  or the `DiscordPostError` text shown as an admin message. Works on published events too.
- **Submission page:** the Discord accordion renders only if the event has a channel; otherwise
  the game-orientation choice renders on its own. JS listeners guard for the missing element.
  The view only shares when the study's event has a channel, and a Discord error becomes a
  warning ("added to Lichess, but sharing to Discord failed").
- **Deploy/docs:** `prod.yaml` gets `secrets: DISCORD_BOT_TOKEN: "DISCORD_BOT_TOKEN:latest"`;
  settings reads it (default `""`); README's Discord section says how to set it up.

## Left to the builder
Exact help-text and test-message wording, button styling consistent with the publish button.
