package com.dayline.app;

import android.app.Activity;
import android.os.Build;
import android.os.Bundle;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.View;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.window.OnBackInvokedDispatcher;

import java.text.DateFormat;
import java.util.Date;

/** The full-screen alarm, also above the lock screen. Only the Close button ends it. */
public class AlarmActivity extends Activity {
    private TextView time, title, note;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        int cream = getColor(R.color.cream), green = getColor(R.color.green);
        LinearLayout page = new LinearLayout(this);
        page.setOrientation(LinearLayout.VERTICAL);
        page.setGravity(Gravity.CENTER_HORIZONTAL);
        page.setBackgroundColor(green);
        Look.keepInside(page, 28);

        time = Look.text(this, 64, cream);
        title = Look.text(this, 34, cream);
        title.setMaxLines(6);
        note = Look.text(this, 20, cream);
        LinearLayout middle = new LinearLayout(this);
        middle.setOrientation(LinearLayout.VERTICAL);
        middle.setGravity(Gravity.CENTER);
        for (TextView text : new TextView[]{time, title, note}) {
            text.setGravity(Gravity.CENTER);
            text.setPadding(0, 0, 0, Look.dp(this, 16));
            middle.addView(text);
        }
        page.addView(middle, new LinearLayout.LayoutParams(-1, 0, 1));
        Button close = Look.button(this, "Close", cream, green);
        close.setTextSize(24);
        close.setOnClickListener(v -> close());
        page.addView(close, new LinearLayout.LayoutParams(-1, Look.dp(this, 88)));
        setContentView(page);

        if (Build.VERSION.SDK_INT >= 33) {
            getOnBackInvokedDispatcher().registerOnBackInvokedCallback(
                    OnBackInvokedDispatcher.PRIORITY_DEFAULT, () -> { });
        }
    }

    @Override
    protected void onStart() {
        super.onStart();
        AlarmService.onChange = this::fill;
        fill();
    }

    @Override
    protected void onStop() {
        super.onStop();
        AlarmService.onChange = null;
    }

    private void fill() {
        if (AlarmService.ringing.isEmpty()) {
            finishAndRemoveTask();
            return;
        }
        AlarmService.Alarm a = AlarmService.ringing.get(0);
        time.setText(DateFormat.getTimeInstance(DateFormat.SHORT).format(new Date(a.at)));
        title.setText(a.title);
        note.setText(a.note);
        note.setVisibility(a.note == null || a.note.isEmpty() ? View.GONE : View.VISIBLE);
    }

    private void close() {
        if (!AlarmService.ringing.isEmpty()) {
            startService(AlarmService.closing(this, AlarmService.ringing.get(0)));
        }
    }

    @Override
    public boolean dispatchKeyEvent(KeyEvent event) {
        int key = event.getKeyCode();
        if (key == KeyEvent.KEYCODE_VOLUME_DOWN || key == KeyEvent.KEYCODE_VOLUME_UP) {
            AlarmService.silence();  // quiet, but it stays on the screen
            return true;
        }
        return key == KeyEvent.KEYCODE_BACK || super.dispatchKeyEvent(event);
    }
}
