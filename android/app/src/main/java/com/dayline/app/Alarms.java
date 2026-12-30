package com.dayline.app;

import android.app.AlarmManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.net.Uri;
import android.util.Log;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * The coming reminders, kept on the phone and set as real alarms, so they ring without internet.
 * What was closed is remembered until the website has heard about it.
 */
final class Alarms {
    static final long HOUR = 3_600_000;
    private static final ExecutorService WORK = Executors.newSingleThreadExecutor();

    private Alarms() {}

    private static SharedPreferences store(Context c) {
        return c.getSharedPreferences("alarms", Context.MODE_PRIVATE);
    }

    private static JSONArray list(Context c, String name) {
        try {
            return new JSONArray(store(c).getString(name, "[]"));
        } catch (JSONException e) {
            return new JSONArray();
        }
    }

    private static boolean same(JSONObject a, long id, long at) {
        return a.optLong("id") == id && a.optLong("at") == at;
    }

    private static JSONArray without(JSONArray rows, long id, long at) {
        JSONArray left = new JSONArray();
        for (int i = 0; i < rows.length(); i++) {
            JSONObject row = rows.optJSONObject(i);
            if (!same(row, id, at)) left.put(row);
        }
        return left;
    }

    private static boolean has(JSONArray rows, long id, long at) {
        return without(rows, id, at).length() < rows.length();
    }

    // ---------- the phone's alarm clock ----------

    private static PendingIntent pending(Context c, JSONObject a) {
        Intent intent = new Intent(c, AlarmReceiver.class)
                .setData(Uri.parse("dayline://alarm/" + a.optLong("id") + "/" + a.optLong("at")))
                .putExtra("id", a.optLong("id")).putExtra("at", a.optLong("at"))
                .putExtra("title", a.optString("title")).putExtra("note", a.optString("note"));
        return PendingIntent.getBroadcast(c, 0, intent,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
    }

    private static void set(Context c, JSONObject a) {
        PendingIntent show = PendingIntent.getActivity(c, 0, new Intent(c, MainActivity.class),
                PendingIntent.FLAG_IMMUTABLE);
        try {
            c.getSystemService(AlarmManager.class).setAlarmClock(
                    new AlarmManager.AlarmClockInfo(a.optLong("at"), show), pending(c, a));
        } catch (SecurityException e) {  // Android 12 with exact alarms switched off
            c.getSystemService(AlarmManager.class).setAndAllowWhileIdle(
                    AlarmManager.RTC_WAKEUP, a.optLong("at"), pending(c, a));
        }
    }

    private static synchronized void replace(Context c, JSONArray rows) {
        JSONArray old = list(c, "list");
        for (int i = 0; i < old.length(); i++) {
            JSONObject a = old.optJSONObject(i);
            if (!has(rows, a.optLong("id"), a.optLong("at"))) {
                c.getSystemService(AlarmManager.class).cancel(pending(c, a));
            }
        }
        store(c).edit().putString("list", rows.toString()).commit();
        for (int i = 0; i < rows.length(); i++) set(c, rows.optJSONObject(i));
    }

    /** After a restart the phone has forgotten every alarm. */
    static synchronized void setAgain(Context c) {
        JSONArray kept = new JSONArray(), old = list(c, "list");
        for (int i = 0; i < old.length(); i++) {
            JSONObject a = old.optJSONObject(i);
            if (a.optLong("at") > System.currentTimeMillis() - HOUR) kept.put(a);
        }
        replace(c, kept);
    }

    static synchronized void rang(Context c, long id, long at) {
        store(c).edit().putString("list", without(list(c, "list"), id, at).toString()).commit();
    }

    /** The test alarm from the settings page. It has no reminder behind it. */
    static void test(Context c) {
        try {
            set(c, new JSONObject().put("id", 0).put("at", System.currentTimeMillis() + 10_000)
                    .put("title", "This is a test").put("note", "Your reminders will look like this."));
        } catch (JSONException e) {
            throw new IllegalStateException(e);
        }
    }

    static void closed(Context context, long id, long at) {
        if (id == 0) return;
        Context c = context.getApplicationContext();
        synchronized (Alarms.class) {
            try {
                store(c).edit().putString("closed", list(c, "closed").put(
                        new JSONObject().put("id", id).put("at", at)).toString()).commit();
            } catch (JSONException e) {
                throw new IllegalStateException(e);
            }
        }
        sync(c, null, null);
        SyncJob.soon(c);  // in case there is no internet at this moment
    }

    /** Signed out: nobody's reminders may stay on this phone. */
    static synchronized void forget(Context c) {
        replace(c, new JSONArray());
        store(c).edit().remove("key").remove("closed").commit();
    }

    static boolean known(Context c) {
        return store(c).contains("key");
    }

    // ---------- the website ----------

    /** With a cookie it asks as the person signed in on the page, otherwise with the saved key. */
    static void sync(Context context, String cookie, Runnable after) {
        Context c = context.getApplicationContext();
        WORK.execute(() -> {
            try {
                syncNow(c, cookie);
            } catch (IOException | JSONException e) {
                Log.w("Dayline", "Could not update the alarms: " + e.getClass().getSimpleName());
            } finally {
                if (after != null) after.run();
            }
        });
    }

    private static void syncNow(Context c, String cookie) throws IOException, JSONException {
        String key = store(c).getString("key", null);
        if (key != null) {
            JSONArray closed = list(c, "closed");
            for (int i = 0; i < closed.length(); i++) {
                long id = closed.getJSONObject(i).getLong("id"), at = closed.getJSONObject(i).getLong("at");
                int code = ask("/reminders/alarms/" + id + "/close/", key, null, "at=" + at, null);
                if (code >= 500) throw new IOException("server");
                synchronized (Alarms.class) {
                    store(c).edit().putString("closed",
                            without(list(c, "closed"), id, at).toString()).commit();
                }
            }
        }
        if (key == null && cookie == null) return;
        StringBuilder text = new StringBuilder();
        int code = ask("/reminders/alarms/", cookie == null ? key : null, cookie, null, text);
        if (code == 401 && cookie == null) forget(c);
        if (code != 200) return;
        JSONObject reply = new JSONObject(text.toString());
        long serverNow = reply.getLong("now");
        synchronized (Alarms.class) {
            // Asked while signing out? Then the key is gone and must not come back.
            if (cookie == null && !known(c)) return;
            JSONArray fresh = new JSONArray(), rows = reply.getJSONArray("alarms");
            JSONArray closed = list(c, "closed"), old = list(c, "list");
            for (int i = 0; i < rows.length(); i++) {
                JSONObject a = rows.getJSONObject(i);
                if (!has(closed, a.getLong("id"), a.getLong("at"))) fresh.put(a);
            }
            // The two clocks differ a little: keep an alarm the website calls past but that
            // has not rung here yet.
            for (int i = 0; i < old.length(); i++) {
                JSONObject a = old.getJSONObject(i);
                if (a.getLong("at") <= serverNow && a.getLong("at") > System.currentTimeMillis() - 60_000
                        && !has(closed, a.getLong("id"), a.getLong("at"))) fresh.put(a);
            }
            store(c).edit().putString("key", reply.getString("key")).commit();
            replace(c, fresh);
        }
        SyncJob.regularly(c);
    }

    private static int ask(String path, String key, String cookie, String form, StringBuilder into)
            throws IOException {
        HttpURLConnection link = (HttpURLConnection) new URL(BuildConfig.URL + path).openConnection();
        try {
            link.setConnectTimeout(15_000);
            link.setReadTimeout(15_000);
            link.setInstanceFollowRedirects(false);
            if (key != null) link.setRequestProperty("X-Alarm-Key", key);
            if (cookie != null) link.setRequestProperty("Cookie", cookie);
            if (form != null) {
                link.setDoOutput(true);
                link.getOutputStream().write(form.getBytes("UTF-8"));
            }
            int code = link.getResponseCode();
            if (into != null && code == 200) {
                try (InputStream in = link.getInputStream()) {
                    ByteArrayOutputStream all = new ByteArrayOutputStream();
                    byte[] part = new byte[8192];
                    for (int n; (n = in.read(part)) > 0; ) all.write(part, 0, n);
                    into.append(all.toString("UTF-8"));
                }
            }
            return code;
        } finally {
            link.disconnect();
        }
    }
}
