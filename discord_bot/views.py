import json
import logging

from django.conf import settings
from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from discord_bot.commands import (
    SOMETHING_WENT_WRONG,
    handle_autocomplete,
    handle_command,
    private_reply,
)
from discord_bot.signature import verify_signature

# https://discord.com/developers/docs/interactions/receiving-and-responding#interaction-object-interaction-type
PING = 1
APPLICATION_COMMAND = 2
AUTOCOMPLETE = 4

logger = logging.getLogger(__name__)


@csrf_exempt
@require_POST
def interactions(request):
    """Every slash command (and Discord's own checks) arrives here as a signed POST."""
    if not verify_signature(
        settings.DISCORD_PUBLIC_KEY,
        request.headers.get("X-Signature-Ed25519", ""),
        request.headers.get("X-Signature-Timestamp", ""),
        request.body,
    ):
        return HttpResponse("Invalid request signature", status=401)

    try:
        payload = json.loads(request.body)
    except ValueError:
        return HttpResponse("Invalid JSON", status=400)

    interaction_type = payload.get("type")
    if interaction_type == PING:
        return JsonResponse({"type": PING})
    if interaction_type == APPLICATION_COMMAND:
        # A 500 shows members "The application did not respond", so answer politely instead
        try:
            return JsonResponse(handle_command(payload))
        except Exception:
            logger.exception("Discord command failed: %s", payload.get("data"))
            return JsonResponse(private_reply(SOMETHING_WENT_WRONG))
    if interaction_type == AUTOCOMPLETE:
        return JsonResponse(handle_autocomplete(payload))
    return HttpResponse("Unsupported interaction type", status=400)
