# Event Link Previews Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A pasted event link previews as the event (name, description with the next meeting, picture), not the generic site card.

**Architecture:** The Open Graph tags move from `schedule.html` into a shared include, `templates/preview_tags.html`. `EventView` adds preview values to its context, and `event-details.html` fills `{% block meta %}` with the include.

**Tech Stack:** Django templates; `events.upcoming` (`next_meeting`, formatting); `helpers.urls.absolute_url`.

**Spec:** `docs/superpowers/specs/2026-12-16-event-preview-design.md`

## Global Constraints

- Description extra line, exactly: `Next: Tue Nov 24, 6:00 PM · Hardywood`. Without a date it's just `Hardywood`. With neither a date nor a location, there's no extra line. It's joined to the short description with `"\n"`.
- `twitter:card` is `summary_large_image` when the picture is the event's `image`, and `summary` otherwise. Discord uses this to choose between a large image and a thumbnail.
- Run tests with `DJANGO_SECRET_KEY=local-dev-only uv run python manage.py test`. Run `uv run ruff format`/`check` on the files you change before each commit.
- Test events set `tournament_event_link` so the Chessnut integration stays off, the same as the `test_events` fixtures in `events/tests.py`.

## Review Focus

1. A draft or archived event's link must not produce a preview for anonymous visitors (it should 404). Tested in Task 2.
2. A quote or `&` in the event name or description must not break the tags. Tested in Task 2.
3. The schedule page's preview must render byte-for-byte the same after the refactor. Covered by the existing `SchedulePreviewTests` in Task 1.
4. An event with no image, icon, calendar or location still gets a valid preview (logo, description only). Tested in Task 2.
5. Relative media URLs (local storage) and absolute ones (GCS) must both give an absolute `og:image`. Relative is tested in Task 2. Absolute passes through `absolute_url`, which is already tested.

---

### Task 1: Shared preview include

**Files:**
- Create: `templates/preview_tags.html`
- Modify: `templates/events/schedule.html`, `events/upcoming.py`, `discord_bot/commands.py`

**Interfaces:**
- Produces: `{% include "preview_tags.html" with title=… description=… url=… image=… large=… %}`. It renders `<meta name="description">`, the `og:type` (`website`), `og:site_name` (`RVA Pieces`), `og:title`, `og:description`, `og:url` and `og:image` tags, and `<meta name="twitter:card" content="summary_large_image|summary">`. The `<title>` stays in each page's `meta` block.
- Produces: `events.upcoming.format_meeting(when) -> str`, returning `"Tue Nov 24, 6:00 PM"`. The bot's `_format_meeting` is replaced by it.

- [ ] **Step 1:** Move the tags in `schedule.html` into the include, adding `twitter:card` `summary`.
- [ ] **Step 2:** Move `_format_meeting` from `discord_bot/commands.py` into `events/upcoming.py` as `format_meeting`, and update the bot to use it.
- [ ] **Step 3: Run the full suite.** Expected: OK, with `SchedulePreviewTests` and the bot's `"Tue Nov 24, 6:00 PM"` test unchanged and passing.
- [ ] **Step 4: Commit.** `"Share the link-preview tags between pages"`

---

### Task 2: Event page previews

**Files:**
- Modify: `events/views.py` (`EventView.get_context_data`), `templates/events/event-details.html`, `events/tests.py`

**Interfaces:**
- Consumes: `preview_tags.html`, `format_meeting`, `next_meeting` (Task 1 / `events.upcoming`); `absolute_url`.
- Produces: `event_preview_description(event: Event) -> str` in `events/views.py`. `EventView` context gains `preview_description`, `preview_url` (`absolute_url(event.get_absolute_url())`), `preview_image` and `preview_large`.
- `event-details.html` gets `{% block meta %}<title>{{ event.name }} · RVA Pieces</title>{% include "preview_tags.html" with title=event.name … %}{% endblock meta %}`.

- [ ] **Step 1: Write the failing tests.** Add `EventPreviewTests` to `events/tests.py` with `@override_settings(SITE_URL="https://example.org")`. Create a published "Club Night" with `short_description="Casual chess every week"`, `location="Hardywood"`, the Tuesday/Thursday `weekly_calendar` and `tournament_event_link`. Freeze now at `utc(2026, 11, 20, 12)`, and call `cache.clear()` before each GET. Tests:
  - `test_event_preview_tags`: `<title>Club Night · RVA Pieces</title>`, `og:title` content `Club Night`, `og:url` `https://example.org/events/event/club-night/`. The `og:description` content (read with a regex, as in `SchedulePreviewTests`) is `"Casual chess every week\nNext: Tue Nov 24, 6:00 PM · Hardywood"`.
  - `test_image_is_large`: set `image.name = "media/images/events/big.png"`. `og:image` starts with `https://example.org/` and ends with `big.png`, and `twitter:card` is `summary_large_image`.
  - `test_icon_is_thumbnail`: with only `icon.name = "media/images/events/icon.png"`, `og:image` ends with `icon.png` and `twitter:card` is `summary`.
  - `test_bare_event`: a published event with no calendar, location, image or icon. Its `og:description` is exactly its short description, and `og:image` contains `rvapieces-logo-transparent.png`.
  - `test_location_without_date`: no calendar, but with a location. The description ends with `"\nHardywood"`.
  - `test_names_escaped`: name `Knights & "Rooks"`. The `og:title` content is `Knights &amp; &quot;Rooks&quot;`.
  - `test_draft_has_no_preview`: an anonymous GET of a draft's URL returns 404.
- [ ] **Step 2: Run them to make sure they fail.** Expected: the tag tests fail. `test_draft_has_no_preview` passes already, as a guard on existing behaviour.
- [ ] **Step 3: Implement** the helper, the context values and the template block.
- [ ] **Step 4: Run the full suite.** Expected: OK.
- [ ] **Step 5: Check the page by eye.** Use the `run-rvapieces` skill: create an event with `add-event`, `curl` its page and look at the `<head>` tags, then take a screenshot and confirm the page looks unchanged.
- [ ] **Step 6: Commit.** `"Give event pages their own link preview"`

---

## After the plan

Push the branch and open a PR against `dev`.
