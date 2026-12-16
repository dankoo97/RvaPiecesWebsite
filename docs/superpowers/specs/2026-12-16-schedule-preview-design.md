# Showing the schedule in Discord (design)

## Intent

When someone asks "what's on this week?" in the club's Discord, the answer should be right
there in chat, without clicking through to the site. Builds on the Discord bot
(`2026-12-16-discord-bot-links-design.md`, PR #47).

## Goals

- **One shared "coming up" list:** meetings in the next 7 days (today included), plus holiday
  closures in that window, in date order. Built from the same rules as the schedule page and
  the calendar feed (`event_occurrences`, `closed_holiday`), so the bot, the preview and the
  page always agree.
- **`/schedule` posts a card** (public, in the channel) instead of a bare link:
  - title "Coming up at RVA Pieces", linking to the full schedule;
  - active announcements at the top;
  - one line per item, e.g. `Tue Dec 22 · 6:00 PM · [Club Night](<event link>)` or
    `Thu Dec 24 · No event (Christmas Eve)`;
  - when the list is empty: "Nothing scheduled in the next 7 days" plus the schedule link;
  - promoted events in the week are marked ⭐;
  - a **Featured** section lists every promoted event not already in the week, e.g.
    `⭐ [Winter Open](<link>) · next Sat Jan 16` (no date if its calendar has none).
- **Link preview for the schedule page:** pasting the schedule URL anywhere shows the title
  "RVA Pieces schedule", the same week's list as plain text, and the club logo, plus a final
  line `Featured: Winter Open (Sat Jan 16)` (Discord may cut it off in a busy week).
- The base template gains a block for preview tags. Other pages keep their current title
  and description.

## Non-goals

- Link previews for event pages (parked, but the template block should make them easy later).
- A rendered calendar image (option B, declined).
- Changing any other page.

## Constraints

- Absolute URLs come from `SITE_URL` (added in PR #47).
- The schedule page is cached until midnight, so the preview text refreshes daily. Discord
  caches a link's preview on its side; older messages may show an older list.

## Approaches

1. **A list of upcoming meetings (chosen):** a card from `/schedule`, and the same list as
   text in the schedule page's preview tags. Readable on phones, links are clickable,
   reuses the existing date logic.
2. **A picture of the month grid:** looks like the site, but can't be clicked, is small on
   phones, and needs server-side image drawing and daily caching. Declined; can be added
   later if people miss the grid.

## Decided

- Window: the next 7 days (my call, since the question went unanswered; easy to change).
- Holidays read "No event (Thanksgiving)", never "Closed": the venue itself isn't closed.
- Promoted events are featured however far away they are.
- Built on top of `feat/discord-bot`; the PR waits until #47 is merged.

## Left to the builder

- Module layout for the shared list, the card's colour, and how many lines the preview text
  shows before cutting off.
