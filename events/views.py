import datetime
import calendar
import json
import logging
import re
from collections import defaultdict
from io import StringIO
from typing import Any
from urllib.parse import quote

import chess.pgn
from berserk.exceptions import ApiError, BerserkError
from django.contrib import messages
from django.http import HttpResponseForbidden, HttpResponse, JsonResponse
from django.shortcuts import render, redirect
from django.templatetags.static import static
from django.urls import reverse
from django.utils import timezone
from django.utils.cache import patch_cache_control
from django.views import generic
from django.views.decorators.cache import cache_control
from django.views.generic.detail import SingleObjectMixin

from events.chessnut import Chessnut
from events.calendar_feed import CALENDAR_NAME, build_calendar
from events.holidays import HOLIDAY_ICONS, closed_holiday
from events.forms import LichessStudyForm, LichessStudyGameSubmissionForm, ChessnutForm
from events.models import Event, Announcement, LichessStudy
from events.upcoming import (
    describe,
    featured,
    format_day,
    format_meeting,
    next_meeting,
    upcoming,
)
from discord_bot.client import DiscordPostError
from helpers.external_writes import ExternalWritesDisabled
from helpers.urls import absolute_url

logger = logging.getLogger(__name__)


# Create your views here.
class ListEventsView(generic.ListView):
    model = Event
    template_name = "events/list.html"


class EventView(generic.DetailView):
    model = Event
    template_name = "events/event-details.html"

    def post(self, request, *args, **kwargs):
        if not (request.user.is_staff or request.user.is_superuser):
            return HttpResponseForbidden()

        self.object = self.get_object()
        if "_publish" in request.POST:
            try:
                published_event = self.object.publish()
            except Exception as e:
                logger.exception("Failed to publish event %s", self.object.pk)
                messages.error(request, f"Failed to publish {self.object}: {e}")
                return redirect(self.object.get_absolute_url())
            return redirect(published_event.get_absolute_url())
        if "_archive" in request.POST:
            self.object.archive()
            return redirect("schedule")
        if "_study" in request.POST:
            study_form = LichessStudyForm(self.object, request.POST)
            if study_form.is_valid():
                study = study_form.save(commit=False)
                created_on_lichess = False
                if not study.study_id:
                    # The name didn't match an existing study, so make a new one on Lichess
                    try:
                        study.study_id = LichessStudy.create_lichess_study(
                            name=study.name
                        )
                    except ExternalWritesDisabled as e:
                        study_form.add_error(None, str(e))
                    except (BerserkError, ValueError) as e:
                        logger.exception(
                            "Failed to create Lichess study %r", study.name
                        )
                        study_form.add_error(
                            None, f"Couldn't create the study on Lichess: {e}"
                        )
                    else:
                        if study.study_id:
                            created_on_lichess = True
                        else:
                            study_form.add_error(
                                None, "Lichess didn't return an id for the new study."
                            )
                if not study_form.errors:
                    study.event = self.object
                    study.save()
                    verb = "Created" if created_on_lichess else "Added"
                    messages.success(
                        request, f"{verb} Lichess study {study.name}: {study.study_url}"
                    )
                    return redirect(self.object.get_absolute_url())
            context = self.get_context_data()
            context["lichess_form"] = study_form
            return self.render_to_response(context)
        if "_chessnut" in request.POST:
            chessnut_event_id = request.POST["chessnut_event"]
            expires = request.POST["expires"]
            chessnut_event = Chessnut().get_chessnut_event_by_id(chessnut_event_id)
            chessnut_event["expires"] = expires
            self.object.chessnut_events["events"].append(chessnut_event)
            self.object.save()

        return redirect(self.object.get_absolute_url())

    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = {
            "event": self.object,
            "chessnut_form": ChessnutForm,
            **kwargs,
        }
        user = self.request.user
        if user.is_staff or user.is_superuser:
            # Only staff see the study form, and building it lists studies from Lichess
            if "lichess_form" not in context:
                context["lichess_form"] = LichessStudyForm(self.object)
            # Admin edits go through the draft; a published event's draft points at it
            context["editable_event"] = (
                self.object
                if not self.object.is_published
                else Event.objects.filter(published_version=self.object).first()
            )
        if self.object.calendar:
            # Recalculate the calendar
            self.object.calendar.save()
            context["event_obj"] = self.object.calendar.events.first()
            if self.object.is_published:
                context["calendar_links"] = calendar_feed_links(
                    self.request, [self.object.slug]
                )

        today = datetime.date.today()
        active_events = []
        removed_expired_event = False
        for chessnut_event in self.object.chessnut_events["events"]:
            expires = chessnut_event.get("expires")
            if expires:
                expiry = datetime.date.fromisoformat(str(expires)[:10])
                if expiry < today:
                    removed_expired_event = True
                    continue
            active_events.append(chessnut_event)

        if removed_expired_event:
            self.object.chessnut_events["events"] = active_events
            self.object.save()

        self.object.sync_magic_chessnut_events()
        context["magic_handler_config"] = self.object.chessnut_handler
        context["open_chessnut_event_ids"] = self.chessnut_event_ids_to_open(today)
        context.update(event_preview(self.object))

        return context

    def chessnut_event_ids_to_open(self, today):
        """IDs of the Chessnut events whose accordions start open.

        Every event running today opens, plus the next upcoming one (all of them if
        several share that next start date).
        """
        open_ids = []
        upcoming = []  # (start_date, id)
        for chessnut_event in self.object.chessnut_events.get("events", []):
            start_date = chessnut_event.get("start_date")
            # One-day Chessnut events can have "end_date": null
            end_date = chessnut_event.get("end_date") or start_date
            try:
                start_date = datetime.date.fromisoformat(str(start_date)[:10])
                end_date = datetime.date.fromisoformat(str(end_date)[:10])
            except (TypeError, ValueError):
                continue
            if start_date <= today <= end_date:
                open_ids.append(chessnut_event.get("id"))
            elif start_date > today:
                upcoming.append((start_date, chessnut_event.get("id")))

        if upcoming:
            next_start = min(start for start, _ in upcoming)
            open_ids += [
                event_id for start, event_id in upcoming if start == next_start
            ]
        return open_ids

    def get_queryset(self):
        if self.request.user.is_staff or self.request.user.is_superuser:
            return Event.objects.all()
        return Event.objects.public()

    def render_to_response(
        self, context: dict[str, Any], **response_kwargs: Any
    ) -> HttpResponse:
        response = super().render_to_response(context, **response_kwargs)
        response.set_cookie(
            "chessnut_json",
            quote(json.dumps(self.object.chessnut_events), safe=""),
            httponly=False,
            samesite="Lax",
        )
        return response


class UploadGameView(SingleObjectMixin, generic.FormView):
    form_class = LichessStudyGameSubmissionForm
    template_name = "events/forms/submit_game_form.html"
    success_url = "/"
    queryset = Event.objects.public()

    def get(self, request, *args, **kwargs):
        self.object = self.get_object()
        return super().get(request, *args, **kwargs)

    def get_form(self, form_class=...):
        chessnut_event_id = self.request.GET.get("chessnut_event_id")
        form = LichessStudyGameSubmissionForm(
            self.get_object(),
            chessnut_event_id=chessnut_event_id,
        )
        form.initial["chessnut_event_id"] = chessnut_event_id
        study_id = self.request.GET.get("study_id")
        if (
            study_id
            and form.fields["study"].queryset.filter(study_id=study_id).exists()
        ):
            form.initial["study"] = study_id
        return form

    def get_context_data(self, **kwargs):
        success = self.request.GET.get("success", "not_found").lower()
        if success == "true":
            study_id = self.request.GET.get("study_id")
            kwargs["success"] = True
            kwargs["chapter_ids"] = self.request.GET.getlist("chapters")
            kwargs["study"] = LichessStudy.objects.get(study_id=study_id)

        return super().get_context_data(**kwargs)

    def post(self, request, *args, **kwargs):
        self.object = self.get_object()
        form = LichessStudyGameSubmissionForm(
            self.object,
            chessnut_event_id=request.POST.get("chessnut_event_id"),
            data=request.POST,
        )
        if form.is_valid():
            pgn_text = form.cleaned_data["pgn"]
            share_to_discord = form.cleaned_data["share_to_discord"]
            game = chess.pgn.read_game(StringIO(pgn_text))
            if game is None:
                messages.error(
                    request,
                    "That game couldn't be read. Please check it and try again.",
                )
                return self.render_to_response(
                    self.get_context_data(form=form), status=400
                )

            white_player_discord = form.cleaned_data["discord_white_player"] or None
            black_player_discord = form.cleaned_data["discord_black_player"] or None
            orientation = (
                form.cleaned_data["discord_game_orientation"].lower() or "white"
            )

            study = form.cleaned_data["study"]
            # TODO: Setup email server to send confirmation message?
            try:
                chapters = study.add_chapters(str(game), orientation=orientation)
            except ExternalWritesDisabled as e:
                messages.warning(request, str(e))
                return redirect(reverse("event", kwargs={"slug": study.event.slug}))
            except (ApiError, BerserkError) as e:
                logger.warning("Adding game to study %s failed: %s", study.study_id, e)
                messages.error(
                    request,
                    f"Lichess didn't accept the game ({e}). Your game is still below, so you can try again.",
                )
                # Send the form back with the game filled in rather than an empty error page.
                return self.render_to_response(
                    self.get_context_data(form=form), status=502
                )
            else:
                messages.success(
                    request, f"Game added successfully to study! {study.study_url}"
                )
                if share_to_discord and study.event.discord_channel_id:
                    try:
                        for chapter in chapters:
                            study.share_to_discord(
                                game,
                                chapter["id"],
                                white_player_discord,
                                black_player_discord,
                            )
                    except (DiscordPostError, ExternalWritesDisabled) as e:
                        logger.warning(
                            "Sharing to Discord failed for study %s: %s",
                            study.study_id,
                            e,
                        )
                        messages.warning(
                            request,
                            "Your game was added to Lichess, but sharing to Discord failed. "
                            'An organizer can use the event\'s "Send test Discord message" '
                            "button to see why.",
                        )
                return redirect(reverse("event", kwargs={"slug": study.event.slug}))
        # The PGN is a hidden field, so its errors wouldn't show next to it; list every error in the message.
        problems = "; ".join(
            f"{form.fields[name].label if name in form.fields else 'Form'}: {' '.join(errors)}"
            for name, errors in form.errors.items()
        )
        messages.error(request, f"The game wasn't submitted. {problems}")
        return self.render_to_response(self.get_context_data(form=form), status=400)


class ChessnutAPI(generic.View):
    slug_field = "event"
    slug_url_kwarg = "event"

    def post(self, request, *args, **kwargs):
        if not (request.user.is_staff or request.user.is_superuser):
            return HttpResponseForbidden()
        if "_update" in request.POST:
            logger.debug("POST data: %s", request.POST)
            event = Event.objects.get(slug=kwargs["event"])
            removed_ids = json.loads(request.POST.get("removedIds", "[]"))
            event.update_chessnut_json(
                json.loads(request.POST["newJson"]),
                removed_event_ids=removed_ids,
            )
            return JsonResponse({"success": True})
        if "_magic_update" in request.POST:
            event = Event.objects.get(slug=kwargs["event"])
            handler = event.chessnut_handler or {}
            try:
                handler.update(
                    {
                        "enabled": request.POST.get("enabled") == "true",
                        "title_regex": request.POST["title_regex"],
                        "days_before_start": int(request.POST["days_before_start"]),
                        "days_after_end": int(request.POST["days_after_end"]),
                    }
                )
                re.compile(handler["title_regex"])
            except (KeyError, TypeError, ValueError, re.error) as error:
                return JsonResponse({"error": str(error)}, status=400)

            event.chessnut_handler = handler
            event.save()
            event.sync_magic_chessnut_events(refresh=True)
            return JsonResponse({"success": True})
        if "_magic_clear_ignored" in request.POST:
            event = Event.objects.get(slug=kwargs["event"])
            handler = event.chessnut_handler or {}
            handler["ignored_event_ids"] = []
            event.chessnut_handler = handler
            event.save()
            event.sync_magic_chessnut_events(refresh=True)
            return JsonResponse({"success": True})
        return HttpResponse(status=400)


def calendar_feed_links(request, slugs=()):
    """URLs for subscribing to the calendar feed, limited to the events in `slugs` if given."""
    feed_url = request.build_absolute_uri(reverse("calendar_feed"))
    if slugs:
        feed_url += "?events=" + ",".join(slugs)
    webcal_url = "webcal://" + feed_url.split("://", 1)[1]
    return {
        "feed": feed_url,
        "webcal": webcal_url,
        "google": "https://calendar.google.com/calendar/r?cid="
        + quote(webcal_url, safe=""),
    }


@cache_control(max_age=60 * 60)
def calendar_feed(request):
    """
    The schedule as an .ics file that calendar apps can subscribe to.

    `?events=slug-a,slug-b` limits it to those events. Unknown slugs are ignored rather
    than failing, so an existing subscription keeps working if an event goes away.
    """
    events = Event.objects.public().select_related("calendar")
    name = CALENDAR_NAME
    slugs = [slug for slug in request.GET.get("events", "").split(",") if slug]
    if slugs:
        events = events.filter(slug__in=slugs)
        if len(slugs) == 1 and events:
            name = f"{CALENDAR_NAME}: {events[0].name}"
    response = HttpResponse(
        build_calendar(events, request.build_absolute_uri, name=name),
        content_type="text/calendar; charset=utf-8",
    )
    response["Content-Disposition"] = 'inline; filename="rvapieces.ics"'
    return response


def event_preview_description(event):
    """The event's short description, then its next meeting and/or location."""
    when = next_meeting(event)
    details = [f"Next: {format_meeting(when)}"] if when else []
    if event.location:
        details.append(event.location)
    lines = [event.short_description]
    if details:
        lines.append(" · ".join(details))
    return "\n".join(lines)


def event_preview(event):
    """Link-preview values for an event page: its image (large), else icon, else the logo."""
    if event.image:
        image, large = event.image.url, True
    elif event.icon:
        image, large = event.icon.url, False
    else:
        image, large = static("images/rvapieces-logo-transparent.png"), False
    return {
        "preview_description": event_preview_description(event),
        "preview_url": absolute_url(event.get_absolute_url()),
        "preview_image": absolute_url(image),
        "preview_large": large,
    }


def schedule_preview_description():
    """The coming week as plain text for the schedule's link preview, then featured events."""
    week = upcoming()
    lines = [describe(item) for item in week] or [
        "Nothing scheduled in the next 7 days."
    ]
    featured_items = featured(exclude=[item.event for item in week if item.event])
    if featured_items:
        names = [
            f"{item.event.name} ({format_day(item.next)})"
            if item.next
            else item.event.name
            for item in featured_items
        ]
        lines.append("Featured: " + ", ".join(names))
    return "\n".join(lines)


def schedule(request):
    current_tz = timezone.get_current_timezone()
    curr_datetime = timezone.localtime(timezone.now(), current_tz)
    month_start = datetime.datetime(
        year=curr_datetime.year,
        month=curr_datetime.month,
        day=1,
        tzinfo=current_tz,
    )
    month = calendar.Calendar()
    month.setfirstweekday(calendar.SUNDAY)

    events = Event.objects.public().order_by("-is_promoted")

    event_instances = defaultdict(list)
    for event in events:
        if event.calendar:
            instances = event.calendar.to_rruleset().between(
                month_start, month_start + datetime.timedelta(days=70), inc=True
            )

            for instance in instances:
                if timezone.is_naive(instance):
                    instance = timezone.make_aware(instance, current_tz)
                else:
                    instance = timezone.localtime(instance, current_tz)

                if closed_holiday(instance.date()):
                    continue

                event_instances[instance.date()].append(
                    {
                        "event": event,
                        "start_time": instance.timetz(),
                    }
                )

    closed_days = {}
    for offset in range(-7, 77):
        day = month_start.date() + datetime.timedelta(days=offset)
        if holiday := closed_holiday(day):
            closed_days[day] = {"name": holiday, "icon": HOLIDAY_ICONS.get(holiday)}

    context = {
        "calendar_links": calendar_feed_links(request),
        "event_instances": event_instances,
        "closed_days": closed_days,
        "events": events,
        "curr_day": curr_datetime.date(),
        "curr_month": {
            "datetime": curr_datetime,
            "calendar": list(
                month.monthdatescalendar(curr_datetime.year, curr_datetime.month)
            ),
        },
        "next_month": {
            "datetime": month_start + datetime.timedelta(days=32),
            "calendar": list(
                month.monthdatescalendar(
                    curr_datetime.year
                    if curr_datetime.month < 12
                    else curr_datetime.year + 1,
                    curr_datetime.month + 1 if curr_datetime.month < 12 else 1,
                )
            ),
        }
        if curr_datetime.day >= 15
        else None,
        "weekdays": [*calendar.day_abbr[-1:], *calendar.day_abbr[:-1]],
        "announcements": Announcement.objects.filter(expires__gt=curr_datetime),
        "preview_description": schedule_preview_description(),
        "preview_url": absolute_url(reverse("schedule")),
        "preview_image": absolute_url(static("images/rvapieces-logo-transparent.png")),
    }
    response = render(request, "events/schedule.html", context)
    # Cached pages expire at midnight; drop this one sooner if an announcement expires first.
    next_expiry = context["announcements"].values_list("expires", flat=True).first()
    if next_expiry:
        seconds_left = int((next_expiry - curr_datetime).total_seconds())
        patch_cache_control(response, max_age=max(1, seconds_left))
    return response
