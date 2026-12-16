# Easier Discord setup for events — design

## Intent
Club organizers who aren't technical should be able to connect an event to Discord from the
admin without asking the developer. Today that means hand-typing JSON and digging up a channel
ID with Discord's Developer Mode. First step of a broader "make updating easier" push.

## Goals
- The "shared games" webhook is a single, plainly labelled field that rejects anything that
  isn't a Discord webhook link, with a clear error.
- The channel field accepts a pasted channel link (right-click → Copy Link) or a bare ID, and
  stores the ID.
- Help text under each field says how to get the value.
- A "Send test message" button on the event's admin page confirms the webhook works.
- The game submission page only offers "Share to Discord" when the event has a webhook, and a
  Discord failure after the Lichess upload doesn't turn into an error page.

## Non-goals
- Other webhook kinds (announcements, results). Study only, per Dan.
- Making Discord fields editable on published events (still: edit draft, republish).

## Anti-goals
- Losing any webhook already configured on existing events.
- Breaking the game-input page script when the Discord section isn't rendered.

## Approaches
1. **Dedicated URLField + admin form cleaning (picked).** Replace `discord_webhook_urls`
   (JSON) with `discord_study_webhook_url` (URLField), data-migrate existing `["study"]`
   values; an admin ModelForm validates the webhook and parses channel links. Simple, typed,
   matches what is actually used.
2. Keep the JSON field, render it with a custom widget showing one input per known key.
   Keeps flexibility for future webhook kinds we've decided not to build yet; more code.
3. Help text only. Cheapest, but organizers still type JSON and use Developer Mode.

## Design
- **Model (`events/models.py`):** add `discord_study_webhook_url = URLField(blank=True)`;
  migration copies `discord_webhook_urls.get("study")` into it, then removes
  `discord_webhook_urls`. `publish()` copies the new field. `share_to_discord` uses it.
  Labels/help text live on the model fields.
- **Admin form (`events/admin.py`):** `EventAdminForm`
  - webhook: must match `https://(canary.|ptb.)?discord(app)?.com/api/webhooks/<id>/<token>`;
    otherwise "That doesn't look like a Discord webhook link…".
  - channel: accepts digits, or `https://discord.com/channels/<server>/<channel>[/…]` →
    stores `<channel>`; anything else is an error explaining how to copy the link.
- **Test button:** "Send test message" in the change form submit row (same pattern as
  `_publish`), shown when the event has a webhook. After save, posts a short plain message
  via the webhook (respects `require_external_writes`); success/failure shown as an admin
  message. Works on published events too (it doesn't change fields).
- **Submission page:** `LichessStudyGameSubmissionForm` renders the Discord accordion only if
  the event has a webhook; otherwise the game-orientation choice is rendered on its own so it
  stays available. JS listeners in `static/js/game-input-logic.js` guard for the missing
  element. The view only shares when the study's event has a webhook, and a Discord error is
  logged and shown as a warning ("added to Lichess, but sharing to Discord failed").

## Left to the builder
Exact help-text wording, test-message wording, button styling consistent with the existing
publish button.
