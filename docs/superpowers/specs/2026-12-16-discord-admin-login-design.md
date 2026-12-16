# Discord sign-in for admin users — design

Status: approved 2026-12-16. Build after the channel-link work
(`2026-12-16-discord-admin-setup-design.md`) is merged, on its own branch.

## Intent
Organizers sign in with the Discord account they already use daily instead of managing another
password, and the site knows each organizer's real Discord identity.

## Goals
- "Log in with Discord" on the admin sign-in page, for people who already have a site account.
- A signed-in user connects their Discord once from their admin profile; the profile then shows
  their real Discord name (kept current on each Discord sign-in) instead of a typed handle.
- The shared-game card's "Contact the developer" becomes a real mention of a chosen organizer.

## Non-goals
- Creating site accounts from Discord. An unlinked Discord account sees "Ask an organizer to add
  you"; nothing is created.
- Discord server roles granting site permissions. Groups stay managed in the admin.

## Anti-goals
- Locking anyone out: password sign-in keeps working as the fallback (Matt is the bus-factor
  backup and must always be able to get in).

## Constraints
- OAuth2 needs the Discord application's client ID and **client secret** (separate from the bot
  token): new Secret Manager entry for prod, wired through `deploy/env/prod.yaml`.
- Dev uses a different Discord application; Discord sign-in is simply off on dev unless it gets
  its own client ID/secret and redirect URL.

## Approaches
Settled when planning (e.g. a small hand-written OAuth2 flow with `requests` vs. django-allauth's
Discord provider).
