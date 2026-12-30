from django.contrib import admin
from django.urls import include, path

from apps.academics import views as academics
from apps.accounts import views as accounts
from apps.assistant import views as assistant
from apps.core import views as core
from apps.core.api import router
from apps.developer import views as developer
from apps.finance import views as finance
from apps.insights import views as insights
from apps.notify import views as notify
from apps.personal import views as personal
from apps.planner import views as planner
from apps.study import views as study
from apps.wellness import views as wellness

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/", include("allauth.urls")),
    path("api/v1/", include(router.urls)),
    path("healthz", core.health, name="health"),
    path("sw.js", core.service_worker, name="service_worker"),
    path("manifest.webmanifest", core.manifest, name="manifest"),
    path("offline/", core.offline, name="offline"),

    path("", insights.dashboard, name="dashboard"),
    path("welcome/", accounts.onboarding, name="onboarding"),
    path("layout/", core.save_layout, name="save_layout"),
    path("search/", core.search, name="search"),
    path("archive/", core.archive, name="archive"),
    path("list/<slug:key>/", core.list_view, name="list"),
    path("list/<slug:key>/export.csv", core.export_csv, name="export_csv"),
    path("new/<slug:key>/", core.edit, name="new"),
    path("edit/<slug:key>/<int:pk>/", core.edit, name="edit"),
    path("do/<slug:key>/<int:pk>/<slug:action>/", core.act, name="act"),
    path("attach/<slug:key>/<int:pk>/", core.attach, name="attach"),
    path("files/<int:pk>/", core.download, name="file"),
    path("files/<int:pk>/remove/", core.remove_attachment, name="remove_file"),

    path("my-day/", planner.my_day, name="my_day"),
    path("my-day/<str:day>/review/", planner.save_review, name="save_review"),
    path("my-day/<str:day>/top/", planner.top_priority, name="top_priority"),
    path("my-day/<str:day>/template/", planner.template, name="day_template"),
    path("carry/", planner.carry, name="carry"),
    path("calendar/", planner.calendar, name="calendar"),
    path("calendar/data/", planner.feed, name="feed"),
    path("calendar/move/", planner.move, name="move"),
    path("calendar/skip/<int:pk>/", planner.skip, name="skip"),
    path("calendar/<str:key>.ics", planner.calendar_feed, name="calendar_feed"),
    path("week/", planner.week, name="week"),
    path("tasks/", planner.tasks, name="tasks"),
    path("tasks/quick/", planner.quick_add, name="quick_add"),
    path("tasks/bulk/", planner.bulk, name="bulk"),
    path("tasks/order/", planner.reorder, name="reorder"),
    path("tasks/<int:pk>/", planner.task, name="task"),
    path("tasks/<int:pk>/done/", planner.complete, name="complete"),
    path("tasks/<int:pk>/subtask/", planner.add_subtask, name="add_subtask"),

    path("university/", academics.university, name="university"),
    path("courses/<int:pk>/", academics.course, name="course"),
    path("courses/<int:pk>/grade/", academics.set_grade, name="set_grade"),
    path("routine/", academics.routine, name="routine"),
    path("routine/attendance/", academics.mark_attendance, name="mark_attendance"),
    path("routine/<int:pk>/cancel/", academics.cancel_class, name="cancel_class"),
    path("exams/", academics.exams, name="exams"),
    path("exams/<int:pk>/", academics.exam, name="exam"),
    path("grading/<int:pk>/", academics.scale, name="scale"),
    path("cgpa/", academics.cgpa_page, name="cgpa"),
    path("study/", academics.study_planner, name="study_planner"),

    path("coding/", developer.coding, name="coding"),
    path("coding/import/", developer.coding_import, name="coding_import"),
    path("coding/<int:pk>/reviewed/", developer.reviewed, name="reviewed"),
    path("projects/<int:pk>/", developer.project, name="project"),
    path("projects/card/", developer.move_issue, name="move_issue"),
    path("roadmaps/", developer.roadmaps, name="roadmaps"),
    path("roadmaps/start/", developer.start_roadmap, name="start_roadmap"),
    path("roadmaps/<int:pk>/", developer.roadmap, name="roadmap"),
    path("snippets/", developer.snippets, name="snippets"),
    path("snippets/<int:pk>/", developer.snippet, name="snippet"),

    path("focus/", study.focus, name="focus"),
    path("focus/start/", study.start, name="start_focus"),
    path("focus/state/", study.state, name="focus_state"),
    path("focus/<slug:action>/", study.control, name="focus_control"),
    path("flashcards/", study.decks, name="decks"),
    path("flashcards/review/", study.review_cards, name="review_all"),
    path("flashcards/<int:pk>/", study.deck, name="deck"),
    path("flashcards/<int:pk>/review/", study.review_cards, name="review_deck"),

    path("habits/", personal.habits, name="habits"),
    path("habits/<int:pk>/log/", personal.log_habit, name="log_habit"),
    path("goals/", personal.goals, name="goals"),
    path("goals/<int:pk>/", personal.goal, name="goal"),
    path("notes/", personal.notes, name="notes"),
    path("notes/new/", personal.new_note, name="new_note"),
    path("notes/preview/", personal.preview, name="preview"),
    path("notes/<int:pk>/", personal.note, name="note"),
    path("notes/<int:pk>/save/", personal.save_note, name="save_note"),
    path("notes/<int:pk>/cards/", personal.note_cards, name="note_cards"),
    path("journal/", personal.journal, name="journal"),
    path("journal/door/", personal.journal_door, name="journal_door"),
    path("finance/", finance.finance, name="finance"),
    path("finance/<int:pk>/pay/", finance.pay_recurring, name="pay"),
    path("finance/<int:pk>/settle/", finance.settle, name="settle"),
    path("wellness/", wellness.wellness, name="wellness"),
    path("wellness/drink/", wellness.drink, name="drink"),

    path("analytics/", insights.analytics, name="analytics"),
    path("reports/", insights.reports, name="reports"),
    path("assistant/", assistant.assistant, name="assistant"),
    path("assistant/ask/", assistant.ask, name="ask"),
    path("assistant/<int:pk>/", assistant.proposal, name="proposal"),

    path("reminders/", notify.reminders, name="reminders"),
    path("reminders/<int:pk>/done/", notify.reminder_done, name="reminder_done"),
    path("reminders/stop/<str:token>/", notify.reminder_stop, name="reminder_stop"),
    path("app/Dayline.apk", notify.android_app, name="android_app"),
    path("reminders/alarms/", notify.alarm_list, name="alarms"),
    path("reminders/alarms/<int:pk>/close/", notify.alarm_close, name="alarm_close"),
    path("notifications/", notify.notifications, name="notifications"),
    path("notifications/read/", notify.read, name="read_all"),
    path("notifications/<int:pk>/read/", notify.read, name="read"),
    path("notifications/device/", notify.device, name="device"),
    path("notifications/test/", notify.test, name="push_test"),
    path("settings/", accounts.settings_page, name="settings"),
    path("settings/secret/<slug:what>/", accounts.secret, name="secret"),
    path("settings/journal-lock/", accounts.journal_lock, name="journal_lock"),
    path("settings/backup.json", accounts.export_data, name="export_data"),
    path("settings/restore/", accounts.restore_data, name="restore_data"),
    path("settings/delete/", accounts.delete_account, name="delete_account"),
    path("profile/", accounts.profile, name="profile"),
]
