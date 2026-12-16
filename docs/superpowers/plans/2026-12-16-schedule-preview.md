# Schedule in Discord Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `/schedule` posts the next 7 days of meetings as a card, and the schedule page's link preview shows the same list.

**Architecture:** A new `events/upcoming.py` builds the "coming up" list from `event_occurrences` and `closed_holiday`, and formats each item as a line. The bot's `/schedule` handler turns the list into an embed. The schedule view puts it into Open Graph tags, through a new `meta` block in the base template.

**Tech Stack:** Django templates, the existing `discord_bot` app (branch `feat/discord-bot`, PR #47).

**Spec:** `docs/superpowers/specs/2026-12-16-schedule-preview-design.md`

## Global Constraints

- Window: from local midnight today for 7 days (today plus the next 6 days). Published events only.
- Line format, exactly: `Tue Nov 24 · 6:00 PM · Club Night` and `Thu Nov 26 · No event (Thanksgiving)`. The separator is ` · ` (U+00B7).
- Absolute URLs come from `settings.SITE_URL`.
- Run tests with `DJANGO_SECRET_KEY=local-dev-only uv run python manage.py test`, and run `uv run ruff format` and `uv run ruff check` before each commit (pre-commit enforces both).
- Shared fixture: the Tuesday/Thursday 6–9pm Eastern `CalendarEntry` from `events/tests.py` `CalendarFeedTests.setUp`, with now frozen at `2026-11-20 12:00 UTC` (a Friday). The window is then Nov 20–26: Club Night on Tue Nov 24, and Thu Nov 26 closed for Thanksgiving.

## Review Focus

1. Two meetings on the same day should be listed in time order. Tested in Task 1.
2. Window edges: a meeting earlier today is still listed, and one exactly 7 days out is not. Tested in Task 1.
3. A published event with no calendar is skipped, without crashing. Tested in Task 1.
4. An announcement with no expiry date: the schedule page hides it, so the card must hide it too. Tested in Task 2.
5. An event name containing `&` or `"` must not break the preview tags. Tested in Task 3.

---

### Task 1: The shared "coming up" list

**Files:**
- Create: `events/upcoming.py`
- Modify: `discord_bot/commands.py` (`_format_meeting` reuses the new formatters), `events/tests.py`

**Interfaces:**
- Produces in `events/upcoming.py`:
  - `WINDOW_DAYS = 7`
  - `@dataclass(frozen=True) class UpcomingItem`, with fields `day: datetime.date`, `start: datetime.datetime | None` (local time, None for closures), `event: Event | None` and `holiday: str | None` (the holiday name; the line reads "No event", never "Closed", so it doesn't suggest the venue is closed)
  - `upcoming(days: int = WINDOW_DAYS) -> list[UpcomingItem]`: published events' occurrences between local midnight today and `days` later, plus one closure item for each `closed_holiday` day in the window. Sorted by day, then start (closures first), then event name.
  - `format_day(day: date) -> str` returns `"Tue Nov 24"`. `format_time(when: datetime) -> str` returns `"6:00 PM"`. Neither uses the non-portable `%-I`.
  - `describe(item: UpcomingItem, link: Callable[[Event], str] | None = None) -> str` returns one line in the Global Constraints format. With `link`, the event name becomes `[Name](link(event))`. A promoted event's name gets a `⭐ ` prefix (`... · ⭐ Club Night`).
  - `next_meeting(event: Event, days: int = 180) -> datetime | None`, moved here unchanged from `discord_bot.commands`. The bot imports it from here.
  - `@dataclass(frozen=True) class FeaturedItem`, with fields `event: Event` and `next: datetime | None`
  - `featured(exclude: Iterable[Event] = ()) -> list[FeaturedItem]`: published, promoted events not in `exclude`, each with its `next_meeting`. Sorted by next date (events with no date last), then name.
  - `describe_featured(item: FeaturedItem, link: Callable[[Event], str] | None = None) -> str` returns `"⭐ Winter Open · next Sat Jan 16"`, or `"⭐ Winter Open"` with no date. `link` works as in `describe`.
- `discord_bot.commands._format_meeting(when)` keeps its output (`"Tue Nov 24, 6:00 PM"`), built as `f"{format_day(when)}, {format_time(when)}"`.

- [ ] **Step 1: Write the failing tests.** Add a new `UpcomingTests(TestCase)` to `events/tests.py`. It uses the shared fixture for a published "Club Night" and patches `django.utils.timezone.now`. Tests:
  - `test_next_seven_days_with_closure`: `[describe(i) for i in upcoming()] == ["Tue Nov 24 · 6:00 PM · Club Night", "Thu Nov 26 · No event (Thanksgiving)"]`.
  - `test_link_formatting`: `describe(first_item, link=lambda e: "https://x/e") == "Tue Nov 24 · 6:00 PM · [Club Night](https://x/e)"`.
  - `test_drafts_and_events_without_calendar_skipped`: add a draft that uses the same calendar, and a published event with `calendar=None`. The list is unchanged.
  - `test_same_day_ordered_by_time`: add a published "Morning Puzzles" with a calendar entry on Tue Nov 24 at 15:00 UTC (10:00 AM Eastern). The first two lines are `"Tue Nov 24 · 10:00 AM · Morning Puzzles"` and `"Tue Nov 24 · 6:00 PM · Club Night"`.
  - `test_window_edges`: with now = `2026-11-24 23:30 UTC` (Tue, 6:30 PM Eastern, after that day's start), the first line is Tue Nov 24's Club Night. With now = `2026-11-17 12:00 UTC`, the lines are exactly Tue Nov 17 and Thu Nov 19 (Tue Nov 24 is excluded).
  - `test_empty`: with no events and now = `2026-06-01 12:00 UTC`, `upcoming() == []`.
  - `test_promoted_in_week_is_starred`: with Club Night promoted, the first line is `"Tue Nov 24 · 6:00 PM · ⭐ Club Night"`.
  - `test_featured_outside_week`: add a promoted, published "Winter Open" whose calendar entry is a single meeting on 2027-01-16 at 15:00 UTC, and a promoted "Simul" with no calendar. With Club Night not promoted, `[describe_featured(i) for i in featured()] == ["⭐ Winter Open · next Sat Jan 16", "⭐ Simul"]`.
  - `test_featured_excludes_events_in_week`: with Club Night promoted, `featured(exclude=[i.event for i in upcoming() if i.event]) == []`. A promoted draft never appears.

- [ ] **Step 2: Run them to make sure they fail.** Run `... manage.py test events.tests.UpcomingTests`. Expected: ImportError for `events.upcoming`.

- [ ] **Step 3: Implement** `events/upcoming.py` per the interfaces, then switch `_format_meeting` to the new formatters.

- [ ] **Step 4: Run the tests.** Expected: `UpcomingTests` OK, and the full suite OK, including `discord_bot`'s `"Tue Nov 24, 6:00 PM"` test.

- [ ] **Step 5: Commit.** `"List the coming week's meetings in one shared place"`

---

### Task 2: `/schedule` posts the week as a card

**Files:**
- Modify: `discord_bot/commands.py`, `discord_bot/tests.py`

**Interfaces:**
- Consumes: `upcoming`, `describe`, `featured`, `describe_featured` (Task 1); `events.models.Announcement`
- Produces: `schedule_embed() -> dict`, with:
  - `title`: `"Coming up at RVA Pieces"`
  - `url`: `site_url("/events/schedule/")`
  - `color`: `EMBED_COLOR`
  - `description`: built from four parts joined by blank lines (`"\n\n"`), leaving out parts 1 and 3 if empty:
    1. Announcements: `"📣 " + content` for each `Announcement` with `expires > now`, in the model's order, one per line.
    2. The week: `describe(item, link=lambda e: site_url(e.get_absolute_url()))` for each item, one per line, or `"Nothing scheduled in the next 7 days."` when the list is empty.
    3. Featured: `"**Featured**"` followed by `describe_featured(item, link=...)` lines for `featured(exclude=<events in the week>)`.
    4. `"[Full schedule](<schedule url>)"`.
- The `schedule` command replies `{"type": 4, "data": {"embeds": [schedule_embed()]}}` (public).

- [ ] **Step 1: Update the tests.** In `CommandTests`, replace `test_schedule_links_schedule` with:
  - `test_schedule_card`: no `flags`. The title and url are as above. The description equals `"Tue Nov 24 · 6:00 PM · [Club Night](https://example.org/events/event/club-night/)\nThu Nov 26 · No event (Thanksgiving)\n\n[Full schedule](https://example.org/events/schedule/)"`.
  - `test_schedule_card_announcements_first`: one `Announcement(content="No meeting Tuesday", expires=NOW + 1 day)` and one with `expires=None`. The description starts with `"📣 No meeting Tuesday\n\nTue Nov 24"`, and `"None"` and the second announcement's text don't appear.
  - `test_schedule_card_featured`: add the promoted "Winter Open" from Task 1. The description contains `"\n\n**Featured**\n⭐ [Winter Open](https://example.org/events/event/winter-open/) · next Sat Jan 16\n\n[Full schedule]"`.
  - `test_schedule_card_empty`: delete all events and patch now to `2026-06-01 12:00 UTC`. The description equals `"Nothing scheduled in the next 7 days.\n\n[Full schedule](https://example.org/events/schedule/)"`.

- [ ] **Step 2: Run them to make sure they fail.** Expected: `KeyError: 'embeds'`, or failures on the description.

- [ ] **Step 3: Implement** `schedule_embed` and switch the `schedule` branch of `handle_command` to it.

- [ ] **Step 4: Run the tests.** Expected: all OK, including the full suite.

- [ ] **Step 5: Commit.** `"Post the coming week when someone runs /schedule"`

---

### Task 3: Link preview for the schedule page

**Files:**
- Create: `helpers/urls.py`
- Modify: `discord_bot/commands.py` (`site_url` becomes `from helpers.urls import absolute_url as site_url`), `templates/template.html`, `templates/events/schedule.html`, `events/views.py`, `events/tests.py`

**Interfaces:**
- Produces: `helpers.urls.absolute_url(path_or_url: str) -> str`, which behaves exactly like today's `site_url`. Moving it there lets the events app use it without importing the bot.
- The `<title>` and description `<meta>` in `templates/template.html` move inside `{% block meta %}...{% endblock meta %}`, keeping today's content as the default.
- The `schedule` view adds `preview_description`: the week's lines, then, if any featured events, a final line `"Featured: Winter Open (Sat Jan 16), Simul"` (names, with the next date in brackets when known, joined by `", "`). The week part is (`"\n".join(describe(i) for i in upcoming())`, or `"Nothing scheduled in the next 7 days."`), `preview_url` (`absolute_url(reverse("schedule"))`) and `preview_image` (`absolute_url(static("images/rvapieces-logo-transparent.png"))`) to the context.
- `schedule.html` overrides `meta` with:
  - `<title>RVA Pieces schedule</title>`
  - `<meta name="description" content="{{ preview_description }}">`
  - `og:type` `website`, `og:site_name` `RVA Pieces`, `og:title` `RVA Pieces schedule`
  - `og:description`, `og:url` and `og:image` from the context

- [ ] **Step 1: Write the failing tests.** Add `SchedulePreviewTests` to `events/tests.py`, using the shared fixture, `@override_settings(SITE_URL="https://example.org")`, `cache.clear()` in `setUp`, and now patched. The schedule page is cached, so clear the cache before each GET. Tests:
  - `test_schedule_has_preview_tags`: the response contains `<meta property="og:title" content="RVA Pieces schedule">`, `og:url` `content="https://example.org/events/schedule/"`, and the text `Tue Nov 24 · 6:00 PM · Club Night`. The `og:image` content starts with `https://example.org/`.
  - `test_names_are_escaped`: rename the event to `Knights & "Rooks"` (published). The response contains `Knights &amp; &quot;Rooks&quot;` inside the `og:description` and doesn't contain `"Rooks""`.
  - `test_other_pages_unchanged`: GET `/` contains `<title>RVA Pieces</title>` and no `og:title`.

- [ ] **Step 2: Run them to make sure they fail.** Expected: the first two fail (no `og:` tags), and the third passes already. It guards against regressions.

- [ ] **Step 3: Implement** the helper move, the template block, the view context and the schedule template's `meta` block.

- [ ] **Step 4: Run the tests.** Expected: all OK, including the full suite.

- [ ] **Step 5: Check the page by eye.** Use the `run-rvapieces` skill to start the site, open `/events/schedule/`, and confirm it looks unchanged and its `<head>` has the tags.

- [ ] **Step 6: Commit.** `"Give the schedule page a link preview of the coming week"`

---

## After the plan

Push `feat/schedule-preview` and deploy it to dev (`gh workflow run deploy.yml --ref feat/schedule-preview`). Then Dan tries `/schedule` and pastes the dev schedule link in the test server. The PR targets `dev` and waits for #47.
