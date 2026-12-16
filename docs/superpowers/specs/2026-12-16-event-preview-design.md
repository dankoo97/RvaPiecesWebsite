# Event link previews (design)

## Intent

When someone pastes an event's link into Discord (or anywhere), it should show that event
rather than the site's generic card. This picks up the parked item from
`2026-12-16-schedule-preview-design.md`.

## Goals

- **Title:** the event's name. The browser tab title becomes "<name> · RVA Pieces".
- **Description:** the event's short description, then one more line:
  - with an upcoming meeting: `Next: Thu Dec 17, 7:00 PM · Hardywood` (the location part only if set);
  - with no upcoming meeting: just the location, if set; otherwise no extra line.
- **Picture:** the event's `image` as a large preview; otherwise its `icon` as a small
  thumbnail; otherwise the club logo.
- The preview tags live in one shared include used by both the schedule and event pages.

## Non-goals

- Previews for other pages (home, about, coaching).

## Constraints

- Only published events are visible to anonymous visitors (`EventView.get_queryset`), and
  Discord fetches previews anonymously, so drafts and archived events can't leak.
- Event pages are cached until midnight, which keeps the "Next" date current.
- Absolute URLs come from `SITE_URL` via `helpers.urls.absolute_url`.

## Approaches

Only one sensible way: fill the existing `{% block meta %}` from the event page, using the
same "next meeting" logic as the bot and schedule (`events.upcoming.next_meeting`). Anything
else (e.g. a separate preview endpoint) would be a URL nobody pastes.

## Left to the builder

- The include's file name and parameters.
