from django.db import models

from apps.core.models import Owned, Tag


class CodingProblem(Owned):
    title = models.CharField(max_length=200)
    url = models.URLField("problem link", blank=True)
    platform = models.CharField(max_length=40, default="LeetCode", help_text="Any name works.")
    difficulty = models.CharField(max_length=6, default="easy", choices=[
        ("easy", "Easy"), ("medium", "Medium"), ("hard", "Hard")])
    topic = models.CharField(max_length=60, blank=True)
    language = models.CharField(max_length=30, blank=True)
    day = models.DateField("date")
    solved = models.BooleanField(default=True)
    attempts = models.PositiveSmallIntegerField(default=1)
    minutes = models.PositiveSmallIntegerField("time spent (minutes)", default=0)
    review_on = models.DateField("revise on", null=True, blank=True)
    notes = models.TextField("solution notes", blank=True)

    class Meta:
        ordering = ["-day", "-id"]
        indexes = [models.Index(fields=["user", "day"])]

    def __str__(self):
        return self.title


class Project(Owned):
    name = models.CharField(max_length=120)
    kind = models.CharField(max_length=10, default="personal", choices=[
        ("personal", "Personal"), ("university", "University"), ("portfolio", "Portfolio")])
    status = models.CharField(max_length=8, default="active", choices=[
        ("idea", "Idea"), ("active", "Active"), ("paused", "Paused"), ("done", "Finished")])
    description = models.TextField(blank=True)
    stack = models.CharField("technology", max_length=200, blank=True)
    repository = models.URLField("GitHub link", blank=True)
    website = models.URLField("live website", blank=True)
    documentation = models.TextField(blank=True)
    deadline = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["status", "deadline", "name"]

    def __str__(self):
        return self.name


class Milestone(Owned):
    project = models.ForeignKey(Project, models.CASCADE, related_name="milestones")
    title = models.CharField(max_length=160)
    due = models.DateField(null=True, blank=True)
    done = models.BooleanField(default=False)

    class Meta:
        ordering = ["done", "due", "id"]

    def __str__(self):
        return self.title


class Issue(Owned):
    STATUSES = [("todo", "To do"), ("doing", "In progress"), ("review", "Review"),
                ("done", "Done")]
    project = models.ForeignKey(Project, models.CASCADE, related_name="issues")
    kind = models.CharField(max_length=7, default="task", choices=[
        ("task", "Task"), ("bug", "Bug"), ("feature", "Feature request")])
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    status = models.CharField(max_length=6, choices=STATUSES, default="todo")

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return self.title


class Roadmap(Owned):
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class RoadmapStep(Owned):
    roadmap = models.ForeignKey(Roadmap, models.CASCADE, related_name="steps")
    module = models.CharField(max_length=120)
    title = models.CharField("what to learn", max_length=200)
    resource = models.URLField("resource link", blank=True)
    done = models.BooleanField(default=False)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return self.title


class Snippet(Owned):
    LANGUAGES = [(name, label) for name, label in [
        ("python", "Python"), ("javascript", "JavaScript"), ("typescript", "TypeScript"),
        ("c", "C"), ("cpp", "C++"), ("java", "Java"), ("sql", "SQL"), ("xml", "HTML"),
        ("css", "CSS"), ("bash", "Bash"), ("json", "JSON"), ("plaintext", "Plain text")]]
    title = models.CharField(max_length=160)
    language = models.CharField(max_length=12, choices=LANGUAGES, default="python")
    code = models.TextField()
    description = models.TextField(blank=True, help_text="Markdown works here.")
    tags = models.ManyToManyField(Tag, blank=True)
    favourite = models.BooleanField(default=False)

    class Meta:
        ordering = ["-favourite", "-updated_at"]

    def __str__(self):
        return self.title
