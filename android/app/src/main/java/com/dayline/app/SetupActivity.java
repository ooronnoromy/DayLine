package com.dayline.app;

import android.Manifest;
import android.app.Activity;
import android.app.NotificationManager;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.PowerManager;
import android.provider.Settings;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

/** What the phone must allow before an alarm can fill the screen. */
public class SetupActivity extends Activity {
    private LinearLayout page;

    private static boolean notifications(Context c) {
        return c.getSystemService(NotificationManager.class).areNotificationsEnabled();
    }

    private static boolean lockScreen(Context c) {
        return Build.VERSION.SDK_INT < 34
                || c.getSystemService(NotificationManager.class).canUseFullScreenIntent();
    }

    static boolean ready(Context c) {
        return notifications(c) && lockScreen(c) && Settings.canDrawOverlays(c);
    }

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        page = new LinearLayout(this);
        page.setOrientation(LinearLayout.VERTICAL);
        ScrollView scroll = new ScrollView(this);
        scroll.setBackgroundColor(getColor(R.color.cream));
        Look.keepInside(scroll, 22);
        scroll.setClipToPadding(false);
        scroll.addView(page);
        setContentView(scroll);
        getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR);
    }

    @Override
    protected void onResume() {
        super.onResume();
        page.removeAllViews();
        say("Alarm settings", 30, 6);
        say("Allow these once, so your reminders can ring on the full screen.", 17, 20);
        row("Notifications", "Needed for every alarm.", notifications(this), v -> {
            if (Build.VERSION.SDK_INT >= 33
                    && !shouldShowRequestPermissionRationale(Manifest.permission.POST_NOTIFICATIONS)
                    && !getPreferences(MODE_PRIVATE).getBoolean("asked", false)) {
                getPreferences(MODE_PRIVATE).edit().putBoolean("asked", true).apply();
                requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, 1);
            } else {
                open(new Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS)
                        .putExtra(Settings.EXTRA_APP_PACKAGE, getPackageName()));
            }
        });
        row("Full screen when locked", "Shows the alarm above the lock screen.", lockScreen(this), v ->
                open(new Intent("android.settings.MANAGE_APP_USE_FULL_SCREEN_INTENT", self())));
        row("Full screen while you use the phone", "Find Dayline and allow “Display over other apps”.",
                Settings.canDrawOverlays(this), v ->
                        open(new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, self())));
        row("No battery limits", "Recommended. Some phones stop alarms to save battery. Choose Battery, then Unrestricted.",
                getSystemService(PowerManager.class).isIgnoringBatteryOptimizations(getPackageName()), v ->
                        open(new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, self())));
        Button test = Look.button(this, "Test alarm in 10 seconds", getColor(R.color.green), getColor(R.color.cream));
        test.setOnClickListener(v -> {
            Alarms.test(this);
            Toast.makeText(this, "Lock your phone now and wait.", Toast.LENGTH_LONG).show();
        });
        add(test, 56, 12);
        Button back = Look.button(this, "Back to Dayline", 0x00000000, getColor(R.color.green));
        back.setOnClickListener(v -> finish());
        add(back, 56, 0);
    }

    @Override
    public void onRequestPermissionsResult(int code, String[] names, int[] results) {
        super.onRequestPermissionsResult(code, names, results);
        onResume();
    }

    private Uri self() {
        return Uri.parse("package:" + getPackageName());
    }

    private void open(Intent intent) {
        try {
            startActivity(intent);
        } catch (android.content.ActivityNotFoundException e) {
            startActivity(new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, self()));
        }
    }

    private void say(String text, int size, int below) {
        TextView view = Look.text(this, size, getColor(R.color.green));
        view.setText(text);
        view.setPadding(0, 0, 0, Look.dp(this, below));
        page.addView(view);
    }

    private void row(String name, String why, boolean on, View.OnClickListener change) {
        say((on ? "✓  " : "") + name, 20, 2);
        say(why, 15, 8);
        if (!on) {
            Button button = Look.button(this, "Allow", getColor(R.color.green), getColor(R.color.cream));
            button.setContentDescription("Allow: " + name);
            button.setOnClickListener(change);
            add(button, 48, 0);
        }
        say("", 8, 8);
    }

    private void add(View view, int height, int below) {
        LinearLayout.LayoutParams size = new LinearLayout.LayoutParams(-1, Look.dp(this, height));
        size.bottomMargin = Look.dp(this, below);
        page.addView(view, size);
    }
}
