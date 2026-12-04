from django.db import migrations

DISCORD = "https://discord.com/invite/4wcTB5JuPn"
INSTAGRAM = "https://www.instagram.com/rvapieces/"
CHESSNUT_EVENTS = "https://chessnut.club/c/rvapieces/events"

# The FAQ as it was hard-coded in templates/home/faq.html, with template tags
# replaced by the URLs they rendered to.
FAQS = [
    (
        "Are kids/teens allowed?",
        """<p>
Yes! We welcome players of all ages. Every venue we frequent is child-friendly with the exception of
GWARbar, which is 21+ after 9 pm.
</p>""",
    ),
    (
        "I’m new to chess. Will there be other beginners at events?",
        """<p>
Players of all skill levels are welcome! At any given event, there is usually a wide range of skill levels.
We’re all here because we love playing chess, and we enjoy welcoming new players to the game.
</p>
<p>
If you’d like to connect with other beginners, come visit one of our
<a href="/events/event/beginner-benchtop/">Beginners meetups</a>,
held once a month. Starting November, we’ll be relaunching our free
<a href="/events/event/beginner-classes/">beginner classes</a>.
But again, even if you’re new to the game, you’re absolutely welcome at all of our events.
</p>""",
    ),
    (
        "My rating is XYZ on Chess.com/Lichess. Does that make me a beginner?",
        f"""<p>
Some things we do are set up with beginners in mind. When we talk about beginners, we’re thinking of those
with an Elo of less than 1000 or so. If you can beat
<a href="/about/who-we-are/#jared">Jared</a>,
you’re probably not a beginner.
</p>
<p>
Our <a href="/events/event/beginner-classes/">classes</a> at the library (relaunching in
November) are targeted for beginners. However, you’re welcome to join even if you’re not a beginner. On the
other hand, our <a href="/events/event/beginner-benchtop/">Beginners</a> <a href="/events/event/beginner-final-gravity/">Only</a> meetups are
intended only for beginners. On <a href="{DISCORD}">Discord</a>, the #beginners-only
channel is a discussion hub strictly for beginners to hang out amongst themselves. We want to give beginners
the chance to learn and play with other beginners, but beginners are more than welcome at all of our events.
If you’re not a beginner, you can join us at one of our many other
<a href="/events/schedule/">events</a>.
</p>""",
    ),
    (
        "I used to coach Magnus Carlsen. Can anyone at RVA Pieces give me a challenge?",
        "<p>Come find out! Some of us are pretty tough.</p>",
    ),
    (
        "Do I need to become a member?",
        """<p>
Nope! Just show up and bring your A-game. Please also take a look at our
<a href="/about/code-of-conduct/">code of conduct</a>.
</p>""",
    ),
    (
        "Do I need to preregister for events?",
        f"""<p>
It depends on the event. There’s no need to register for our casual game nights, Monroe Park, or beginner
classes. For our <a href="/events/event/rva-pieces-tournament-practice/">tournament practice</a>, we encourage
you to <a href="{CHESSNUT_EVENTS}">preregister</a> online, but you can also register
in person. If you plan to come out to
<a href="/events/event/backyard-blitz/">Backyard Blitz</a>, DM
<strong>@Spenser (the only Spenser)</strong> on <a href="{DISCORD}">Discord</a> or
message us on <a href="{INSTAGRAM}">Instagram</a>, even if you’ve been before and
have the address.
</p>""",
    ),
    (
        "When do people usually arrive? Should I show up right on time?",
        """<p>
It depends on the event. For casual game nights and Monroe Park, feel free to drop by whenever works for
you. Often there are a few players right at the start, with more joining as time goes on. For tournaments
and classes, we try to start those events promptly, so please arrive on time.
</p>""",
    ),
    (
        "How do I know whether an event has been canceled?",
        f"""<p>
We almost always meet for our regularly scheduled events. There are always folks who want to play chess!
That said, we do skip events that land on certain holidays. Outdoor events are canceled or rescheduled when
there is inclement weather. When we cancel an event, we try our best to mark it on the
<a href="/events/schedule/">calendar</a>. If you have a question about an event, the fastest
way to get in touch with us is <a href="{DISCORD}">Discord</a>.
</p>""",
    ),
    (
        "Do I need to bring anything?",
        """<p>
We usually have enough boards, but it’s never a bad idea to bring one. When we have a crowd, it’s nice to
have extras on hand. Even more so than boards, it helps to bring a chess clock if you have one. However,
it’s always possible to use a phone as a chess clock using the Chess.com or Lichess apps. It’s also OK if
you don’t want to play with a clock (see below).
</p>""",
    ),
    (
        "Is it OK if I’ve never used a chess clock before? What if I play slowly?",
        """<p>
Chess can be played at different speeds, and we enjoy playing it at every speed. The most important thing is
that you and the other player agree on a time control that you’re both comfortable with. Most of our casual
games are 5 minutes per player with a 2-second increment per move. However, it’s also common for games to be
10 minutes or 15 minutes per player. If you’ve never used a clock before, we promise you’ll pick it up
quickly. That said, players can also decide to forego a clock entirely and play leisurely.
</p>""",
    ),
    (
        "I’ve heard about touch/move before. Do I have to move a piece if I touch it?",
        """<p>
If you’re playing an unofficial game, even during a
<a href="/events/event/backyard-blitz/">Backyard Blitz</a> tournament, then the touch/move
rule does <em><strong>not</strong></em> apply. A player’s move is over once they hit the clock. Be careful
though! If you’re playing a blitz (AKA fast) game, and you don’t notice that your king is in check when you
hit the clock, club rules say that your opponent has the right to capture your king. 💀
</p>
<p>
Our weekly <a href="/events/event/rva-pieces-tournament-practice/">rated tournament practice</a> follows USCF rules. In that setting, touch/move <strong><em>does</em></strong> apply. If you touch a piece, and
you can legally move it, then you must do so.
</p>""",
    ),
    (
        "Does RVA Pieces offer lessons?",
        """<p>
Yes! Starting November, we’ll be relaunching our
<a href="/events/event/beginner-classes/">beginner classes</a> at the library. If you’d
like to work with a coach one-on-one, you can get in touch with one of the
<a href="/coaching/private-coaching/">chess coaches</a> we recommend.
</p>""",
    ),
    (
        "I like what you’re doing here! Is there a way I can help?",
        """<p>
We are enormously grateful for support, including all <a href="/donate/">donations</a>. Among
other things, donations help us buy boards, rent spaces, and pay our teachers.
</p>
<p>
We’re also greatly appreciative of our volunteers, who help keep things running smoothly. If you’d like to
learn more about volunteering, please <a href="/about/contact-us/">get in touch</a>.
</p>""",
    ),
    (
        "I have another question. How can I get in touch?",
        """<p>
The community chats among itself on Discord. It’s easy to sign up if you don’t already have an account. Come
say hi! You can also message us on Instagram or Facebook or email us. Check out our
<a href="/about/contact-us/">contact page</a> for details.
</p>""",
    ),
]


def seed_faqs(apps, schema_editor):
    Faq = apps.get_model("home", "Faq")
    if Faq.objects.exists():
        return
    Faq.objects.bulk_create(
        Faq(question=question, answer=answer, order=(i + 1) * 10)
        for i, (question, answer) in enumerate(FAQS)
    )


def remove_seeded_faqs(apps, schema_editor):
    Faq = apps.get_model("home", "Faq")
    Faq.objects.filter(question__in=[question for question, _ in FAQS]).delete()


class Migration(migrations.Migration):
    dependencies = [("home", "0001_initial")]

    operations = [migrations.RunPython(seed_faqs, remove_seeded_faqs)]
