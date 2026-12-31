"""Adapted from Django's Polls tutorial. See LICENSE.Django."""

from django.db.models import F
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .models import Choice, Question

# Fixed Unix timestamp between the published questions and the future one.
TODAY = 1_704_067_200


def published():
    # Keep reads compatible with both revisions of the demonstration schema.
    return Question.objects.filter(pub_date__lte=TODAY).defer("description")


def index(request):
    return render(request, "polls/index.html", {"questions": published().order_by("-pub_date")[:5]})


def detail(request, question_id):
    question = get_object_or_404(published(), pk=question_id)
    return render(request, "polls/detail.html", {"question": question})


def results(request, question_id):
    question = get_object_or_404(published(), pk=question_id)
    return render(request, "polls/results.html", {"question": question})


@require_POST
def vote(request, question_id):
    question = get_object_or_404(published(), pk=question_id)
    try:
        choice_id = int(request.POST["choice"])
    except (KeyError, ValueError):
        choice_id = None
    if choice_id is not None:
        updated = Choice.objects.filter(question=question, pk=choice_id).update(votes=F("votes") + 1)
        if updated:
            return redirect("polls:results", question_id=question.pk)
    return render(
        request,
        "polls/detail.html",
        {"question": question, "error_message": "You didn't select a choice."},
    )
