# Discord bot: link commands (design)

## Intent

Members in the club's Discord server should be able to pull up an event's page or the
schedule with a slash command instead of hunting through the site or asking someone.
This is the first piece of a Discord bot integration; later work may add more commands.

## Goals

- `/schedule` replies with a link to the schedule page (`/events/schedule/`).
- `/event <name>` replies with a card for a published event:
  name, short description, next date/time, location, and links to the event page plus
  pairings/standings when those links are set. Event icon as the card thumbnail if present.
- `name` autocompletes from **published** events only (no drafts, no archived events).
- In a channel that matches a published event's `discord_channel_id`, `name` is optional
  and defaults to that event.
- Replies are posted publicly in the channel (not ephemeral).

## Non-goals (this change)

- Link-preview (Open Graph) tags on site pages. Wanted, but a separate change.
- Staff/admin commands, anything that writes to the site, or the bot posting on its own.

## Anti-goals

- Exposing unpublished or archived events through the bot.
- A second deployable service to keep running.

## Constraints

- Hosted on Cloud Run with an always-on instance (min instances set on the service;
  deploys don't override it). Discord requires an interaction response within 3 seconds.
- Database is SQLite synced from a bucket; the bot reads it like any other view does.
- Dev must never affect the real server: dev uses its own Discord application.
- Settings/secrets go through `deploy/env/*.yaml` and Secret Manager, never the console.

## Approaches

1. **Interactions endpoint in Django (chosen).** Discord POSTs each command to a URL on
   the site; the site verifies the Ed25519 signature and replies with JSON. No new hosting,
   ships with the site, reads the same data the pages show. Can only respond to commands.
2. **Separate gateway bot (discord.py).** Always-connected process with full bot powers,
   but needs its own host and deploys, and a new JSON API on the site since it can't read
   the site's SQLite file.

Picked 1: everything in scope is "member asks, bot answers", and it needs no new
infrastructure. A gateway bot can be added later if the bot needs to act on its own.

## Decided how

- New Django app (e.g. `discord_bot`) with one CSRF-exempt POST endpoint for interactions.
- Signature verification with PyNaCl using the application's public key; invalid → 401.
  Handles PING (type 1), application commands (type 2), and autocomplete (type 4).
- A management command registers/updates the slash commands with Discord's API using the
  bot token, so command definitions live in the repo.
- Secrets in Secret Manager: application ID, public key, bot token. Dev overrides them in
  `deploy/env/dev.yaml` to point at a separate test application.

## Left to the builder

- Exact URL path, app name, module layout, and embed styling/colour.
- Computing "next date": reuse the schedule's rrule + `closed_holiday` logic (extract a
  shared helper rather than duplicating it). Omit the line if the event has no upcoming date.
- Autocomplete matching (case-insensitive substring on name, capped at Discord's 25 choices).
- Behaviour when `/event` has no name and the channel isn't an event channel, or the name
  doesn't match: a short, polite reply (may be ephemeral) pointing to `/schedule`.
- Absolute URLs built from a configured site base URL, so dev links point at dev.
- Tests: signature rejection, PING, each command, autocomplete filtering out drafts/archived,
  channel default.
