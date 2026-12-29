"""Codeforces has a free, official public API, so solved problems can be imported from it.
The other sites have no official API for this, so their problems are typed in."""
import re
from datetime import UTC, datetime

import requests
from django.utils import timezone

from .models import CodingProblem

API = "https://codeforces.com/api/user.status"


class ImportProblem(Exception):
    pass


def import_codeforces(user, handle):
    """Adds problems that are not in the tracker yet. Returns how many."""
    if not re.fullmatch(r"[A-Za-z0-9_.-]{3,24}", handle):
        raise ImportProblem("That does not look like a Codeforces handle.")
    try:
        data = requests.get(API, params={"handle": handle, "from": 1, "count": 500},
                            timeout=15).json()
    except (requests.RequestException, ValueError):
        raise ImportProblem("Codeforces did not answer. Try again later.")
    if data.get("status") != "OK":
        raise ImportProblem("Codeforces does not know that handle.")
    found = {}
    for item in reversed(data["result"]):  # oldest first
        problem = item.get("problem", {})
        if "contestId" not in problem or "index" not in problem:
            continue
        url = f"https://codeforces.com/problemset/problem/{problem['contestId']}/{problem['index']}"
        row = found.setdefault(url, {"problem": problem, "tries": 0, "solved": None,
                                     "language": item.get("programmingLanguage", "")})
        if not row["solved"]:
            row["tries"] += 1
            row["when"] = item["creationTimeSeconds"]
            row["language"] = item.get("programmingLanguage", "")
            row["solved"] = item.get("verdict") == "OK"
    known = set(CodingProblem.objects.of(user).filter(url__in=found).values_list("url", flat=True))
    fresh = []
    for url, row in found.items():
        if url in known:
            continue
        rating = row["problem"].get("rating") or 0
        tags = row["problem"].get("tags") or [""]
        fresh.append(CodingProblem(
            user=user, title=row["problem"].get("name", url)[:200], url=url, platform="Codeforces",
            difficulty="easy" if rating < 1300 else "medium" if rating < 1900 else "hard",
            topic=tags[0][:60], language=row["language"][:30], attempts=row["tries"],
            solved=bool(row["solved"]),
            day=timezone.localtime(datetime.fromtimestamp(row["when"], UTC)).date()))
    CodingProblem.objects.bulk_create(fresh)
    return len(fresh)
