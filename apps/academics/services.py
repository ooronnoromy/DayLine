"""Attendance, marks and CGPA. All rules come from what the student entered."""
import math
from decimal import Decimal

from .models import Attendance

HUNDRED = Decimal(100)


# ---------- attendance ----------

def attendance_summary(course, prefs=None):
    """Late counts as attended. Excused classes are left out completely."""
    states = [a.status for a in course.attendance.all() if not a.deleted_at and not a.archived]
    counts = {s: states.count(s) for s in Attendance.Status.values}
    held = counts["present"] + counts["late"] + counts["absent"]
    came = counts["present"] + counts["late"]
    needed = course.min_attendance or (prefs and prefs.min_attendance)
    result = {"counts": counts, "held": held, "came": came, "needed": needed,
              "percent": round(came * 100 / held, 1) if held else None,
              "can_miss": None, "must_attend": None, "low": False}
    if needed and held:
        if came * 100 >= needed * held:
            # Largest m where came / (held + m) is still at or above the minimum.
            result["can_miss"] = came * 100 // needed - held
        else:
            result["low"] = True
            # Smallest n where (came + n) / (held + n) reaches the minimum.
            result["must_attend"] = None if needed == 100 else math.ceil(
                (needed * held - came * 100) / (100 - needed))
    return result


# ---------- marks ----------

def component_percent(component):
    """Average of the marks that count, as a percentage, or None if there are none yet."""
    scores = sorted((m.score / m.out_of * HUNDRED for m in component.marks.all()
                     if not m.deleted_at and not m.archived), reverse=True)
    if component.best_of:
        scores = scores[:component.best_of]
    return sum(scores) / len(scores) if scores else None


def band_for(scale, percent):
    if not scale or percent is None:
        return None
    bands = sorted((b for b in scale.bands.all() if not b.deleted_at),
                   key=lambda b: -b.min_percent)
    return next((b for b in bands if percent >= b.min_percent), None)


def needed_on_rest(target, earned, left):
    """Average needed on the parts that have no marks yet, or None if nothing is left."""
    return (Decimal(target) - earned) / left * HUNDRED if left > 0 else None


def course_marks(course):
    parts, earned, marked, total = [], Decimal(0), Decimal(0), Decimal(0)
    for component in course.components.all():
        if component.deleted_at or component.archived:
            continue
        percent = component_percent(component)
        total += component.weight
        if percent is not None:
            earned += percent * component.weight / HUNDRED
            marked += component.weight
        parts.append({"component": component, "percent": percent,
                      "points": None if percent is None else percent * component.weight / HUNDRED,
                      "marks": [m for m in component.marks.all()
                                if not m.deleted_at and not m.archived]})
    left = total - marked
    scale = course.semester.scale
    predicted = earned / marked * HUNDRED if marked else None
    targets = []
    if scale and left > 0:
        for band in scale.bands.all():
            if not band.deleted_at:
                need = needed_on_rest(band.min_percent, earned, left)
                targets.append({"band": band, "need": need, "state": "safe" if need <= 0 else
                                "out" if need > 100 else "open"})
    passing = [t for t in targets if t["band"].passing]
    return {"parts": parts, "earned": earned, "marked": marked, "total": total, "left": left,
            "predicted": predicted, "band": band_for(scale, predicted), "targets": targets,
            "to_pass": min(passing, key=lambda t: t["band"].min_percent) if passing else None,
            "to_target": needed_on_rest(course.target_percent, earned, left)
            if course.target_percent is not None else None}


# ---------- GPA and CGPA ----------

def counted_courses(courses, rule):
    """Apply the retake rule. A retake replaces, or competes with, the course it repeats."""
    if rule == "all":
        return list(courses)
    by_id = {c.pk: c for c in courses}
    groups = {}
    for course in courses:
        root, seen = course, set()
        while root.retake_of_id in by_id and root.pk not in seen:
            seen.add(root.pk)
            root = by_id[root.retake_of_id]
        groups.setdefault(root.pk, []).append(course)
    chosen = []
    for tries in groups.values():
        graded = [c for c in tries if c.final_grade]
        if not graded:
            continue
        chosen.append(max(graded, key=lambda c: c.final_grade.points) if rule == "best"
                      else max(graded, key=lambda c: (c.semester.start, c.pk)))
    return chosen


def average(pairs):
    """Credit-weighted average of (credits, points)."""
    credits = sum(c for c, _ in pairs)
    return sum(c * p for c, p in pairs) / credits if credits else None


def cgpa(courses, rule="best"):
    counted = [(c.credits, c.final_grade.points) for c in counted_courses(courses, rule)
               if c.final_grade]
    return average(counted), sum((c for c, _ in counted), Decimal(0))


def needed_gpa(current, credits, target, ahead):
    """The GPA needed over the next `ahead` credits to finish on `target`."""
    if ahead <= 0:
        return None
    return (target * (credits + ahead) - (current or Decimal(0)) * credits) / ahead
