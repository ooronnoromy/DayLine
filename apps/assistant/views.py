from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.core.dates import parse_moment

from .models import Proposal
from .services import ai_ready, apply, respond

EXAMPLES = ["Plan my day", "Plan my week around my university classes",
            "Create a seven-day preparation plan for my midterm",
            "Show me my incomplete assignments", "Summarise my week", "Find conflicts",
            "What should I do first?", "Is my workload too much?"]


def readable(actions):
    return [{**a, "start": parse_moment(a.get("start")), "end": parse_moment(a.get("end")),
             "due": parse_moment(a.get("due"))} for a in actions]


@login_required
def assistant(request):
    return render(request, "assistant/assistant.html", {
        "examples": EXAMPLES, "ai": ai_ready(request.user),
        "recent": Proposal.objects.mine(request.user)[:8]})


@login_required
@require_POST
def ask(request):
    text = request.POST.get("text", "").strip()[:500]
    if not text:
        return redirect("assistant")
    key = f"assistant-{request.user.pk}"
    cache.add(key, 0, 60)
    if cache.incr(key) > 20:
        messages.error(request, "That was a lot of questions. Wait a minute.")
        return redirect("assistant")
    result, source = respond(request.user, text)
    summary = "\n".join([result["text"], *result["rows"]])
    item = Proposal.objects.create(user=request.user, command=text, summary=summary,
                                   source=source, actions=result["actions"])
    return redirect("proposal", item.pk)


@login_required
def proposal(request, pk):
    item = get_object_or_404(Proposal.objects.mine(request.user), pk=pk)
    if request.method == "POST":
        with transaction.atomic():
            item = Proposal.objects.select_for_update().get(pk=item.pk)
            if item.applied_at:
                messages.error(request, "This was already applied.")
                return redirect("proposal", pk)
            chosen = {int(i) for i in request.POST.getlist("chosen") if i.isdigit()}
            count = apply(item, chosen) if chosen else 0
        if not count:
            messages.error(request, "Tick at least one change first.")
            return redirect("proposal", pk)
        messages.success(request, f"{count} change{'s' * (count != 1)} saved.")
        days = [m for m in (parse_moment(a.get("start")) for n, a in enumerate(item.actions)
                            if n in chosen) if m]
        return redirect("week" if len({d.date() for d in days}) > 1 else
                        "my_day" if days else "tasks")
    lines = item.summary.split("\n")
    return render(request, "assistant/proposal.html", {
        "proposal": item, "text": lines[0], "rows": lines[1:], "actions": readable(item.actions)})
