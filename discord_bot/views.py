import json

from django.conf import settings
from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from discord_bot.signature import verify_signature

# https://discord.com/developers/docs/interactions/receiving-and-responding#interaction-object-interaction-type
PING = 1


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

    if payload.get("type") == PING:
        return JsonResponse({"type": PING})
    return HttpResponse("Unsupported interaction type", status=400)
