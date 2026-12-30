"""The sidebar. Students can hide and reorder items within each group."""
NAV = [
    ("Workspace", "কর্মক্ষেত্র", [
        ("dashboard", "Dashboard", "ড্যাশবোর্ড", "layout-dashboard"),
        ("my_day", "My day", "আমার দিন", "sun"),
        ("tasks", "Tasks", "কাজ", "list-checks"),
        ("reminders", "Reminders", "রিমাইন্ডার", "alarm-clock"),
        ("calendar", "Calendar", "ক্যালেন্ডার", "calendar"),
        ("week", "Weekly planner", "সাপ্তাহিক পরিকল্পনা", "calendar-range")]),
    ("Academics", "পড়াশোনা", [
        ("university", "University", "বিশ্ববিদ্যালয়", "graduation-cap"),
        ("routine", "Class routine", "ক্লাস রুটিন", "clock"),
        ("list:assignments", "Assignments", "অ্যাসাইনমেন্ট", "file-text"),
        ("exams", "Exams and quizzes", "পরীক্ষা ও কুইজ", "file-clock"),
        ("cgpa", "CGPA calculator", "সিজিপিএ", "calculator"),
        ("study_planner", "Study planner", "পড়ার পরিকল্পনা", "book-open-check")]),
    ("Developer", "ডেভেলপার", [
        ("coding", "Coding tracker", "কোডিং", "code"),
        ("list:projects", "Projects", "প্রজেক্ট", "folder-kanban"),
        ("roadmaps", "Learning roadmap", "শেখার পথ", "map"),
        ("snippets", "Code snippets", "কোড স্নিপেট", "braces")]),
    ("Personal", "ব্যক্তিগত", [
        ("habits", "Habits", "অভ্যাস", "sprout"),
        ("goals", "Goals", "লক্ষ্য", "target"),
        ("notes", "Notes", "নোট", "notebook-pen"),
        ("journal", "Journal", "ডায়েরি", "book-heart"),
        ("finance", "Finance", "খরচ", "wallet"),
        ("wellness", "Health and wellness", "স্বাস্থ্য", "heart-pulse")]),
    ("Insights", "বিশ্লেষণ", [
        ("focus", "Focus timer", "ফোকাস টাইমার", "timer"),
        ("decks", "Flashcards", "ফ্ল্যাশকার্ড", "layers"),
        ("analytics", "Analytics", "অগ্রগতি", "chart-no-axes-column"),
        ("reports", "Reports", "রিপোর্ট", "file-chart-column"),
        ("assistant", "Assistant", "সহকারী", "wand-sparkles")]),
    ("System", "সিস্টেম", [
        ("notifications", "Notifications", "নোটিফিকেশন", "bell"),
        ("archive", "Archive", "আর্কাইভ", "archive"),
        ("settings", "Settings", "সেটিংস", "settings"),
        ("profile", "Profile", "প্রোফাইল", "user-round")]),
]
ALWAYS_SHOWN = {"dashboard", "settings"}


def build(prefs):
    from django.urls import reverse
    rank = {name: n for n, name in enumerate(prefs.nav_order)}
    groups = []
    for title, bangla, entries in NAV:
        links = []
        for position, (name, text, bn, icon) in enumerate(entries):
            links.append({
                "name": name, "icon": icon, "text": bn if prefs.language == "bn" else text,
                "url": reverse("list", args=[name[5:]]) if name.startswith("list:")
                else reverse(name),
                "hidden": name in prefs.nav_hidden and name not in ALWAYS_SHOWN,
                "fixed": name in ALWAYS_SHOWN,
                "order": rank.get(name, 1000 + position)})
        links.sort(key=lambda link: link["order"])
        groups.append({"title": bangla if prefs.language == "bn" else title, "links": links})
    return groups
