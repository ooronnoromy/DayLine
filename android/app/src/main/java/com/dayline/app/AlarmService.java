package com.dayline.app;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.media.AudioAttributes;
import android.media.MediaPlayer;
import android.media.RingtoneManager;
import android.net.Uri;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.os.PowerManager;
import android.os.VibrationEffect;
import android.os.Vibrator;
import android.provider.Settings;

import java.util.ArrayList;
import java.util.List;

/** Rings until every alarm is closed, or for an hour. */
public class AlarmService extends Service {
    static final String RING = "ring", CLOSE = "close";
    private static final String CHANNEL = "alarms", MISSED = "missed";
    private static final int ID = 1;

    static final class Alarm {
        final long id, at;
        final String title, note;

        Alarm(Intent i) {
            id = i.getLongExtra("id", 0);
            at = i.getLongExtra("at", 0);
            title = i.getStringExtra("title");
            note = i.getStringExtra("note");
        }
    }

    /** What rings now, oldest first. Only touched on the main thread. */
    static final List<Alarm> ringing = new ArrayList<>();
    static Runnable onChange;
    private static AlarmService running;

    private final Handler clock = new Handler(Looper.getMainLooper());
    private MediaPlayer player;
    private Vibrator vibrator;

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    static Intent closing(Context c, Alarm a) {
        return new Intent(c, AlarmService.class).setAction(CLOSE)
                .setData(Uri.parse("dayline://alarm/" + a.id + "/" + a.at))
                .putExtra("id", a.id).putExtra("at", a.at);
    }

    static void silence() {
        if (running != null) running.quiet();
    }

    @Override
    public void onCreate() {
        running = this;
        NotificationChannel loud = new NotificationChannel(CHANNEL, "Alarms", NotificationManager.IMPORTANCE_HIGH);
        loud.setSound(null, null);  // the service plays the sound itself, again and again
        loud.setLockscreenVisibility(Notification.VISIBILITY_PUBLIC);
        loud.setBypassDnd(true);
        NotificationManager manager = getSystemService(NotificationManager.class);
        manager.createNotificationChannel(loud);
        manager.createNotificationChannel(new NotificationChannel(
                MISSED, "Missed reminders", NotificationManager.IMPORTANCE_DEFAULT));
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        String what = intent == null ? "" : String.valueOf(intent.getAction());
        if (RING.equals(what)) {
            Alarm alarm = new Alarm(intent);
            ringing.add(alarm);
            show();
            sound();
            clock.postDelayed(() -> giveUp(alarm), Alarms.HOUR);
            if (Settings.canDrawOverlays(this)) {  // full screen also while the phone is in use
                startActivity(new Intent(this, AlarmActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            }
        } else if (CLOSE.equals(what)) {
            long id = intent.getLongExtra("id", 0), at = intent.getLongExtra("at", 0);
            if (ringing.removeIf(a -> a.id == id && a.at == at)) Alarms.closed(this, id, at);
        }
        if (ringing.isEmpty()) {
            stopSelf();
        } else if (CLOSE.equals(what)) {
            show();
        }
        changed();
        return START_NOT_STICKY;
    }

    private static void changed() {
        if (onChange != null) onChange.run();
    }

    private void giveUp(Alarm alarm) {
        if (!ringing.remove(alarm)) return;
        getSystemService(NotificationManager.class).notify((int) (100 + alarm.id),
                new Notification.Builder(this, MISSED).setSmallIcon(R.drawable.alarm)
                        .setColor(getColor(R.color.green)).setContentTitle("Missed: " + alarm.title)
                        .setContentText(alarm.note).setAutoCancel(true).setWhen(alarm.at).setShowWhen(true)
                        .setContentIntent(PendingIntent.getActivity(this, 1,
                                new Intent(this, MainActivity.class), PendingIntent.FLAG_IMMUTABLE)).build());
        if (ringing.isEmpty()) stopSelf(); else show();
        changed();
    }

    private void show() {
        Alarm a = ringing.get(0);
        PendingIntent screen = PendingIntent.getActivity(this, 0, new Intent(this, AlarmActivity.class)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK), PendingIntent.FLAG_IMMUTABLE);
        PendingIntent close = PendingIntent.getService(this, 0, closing(this, a), PendingIntent.FLAG_IMMUTABLE);
        Notification.Builder note = new Notification.Builder(this, CHANNEL)
                .setSmallIcon(R.drawable.alarm).setColor(getColor(R.color.green))
                .setContentTitle(a.title).setContentText(a.note)
                .setCategory(Notification.CATEGORY_ALARM).setVisibility(Notification.VISIBILITY_PUBLIC)
                .setOngoing(true).setContentIntent(screen).setFullScreenIntent(screen, true)
                .setDeleteIntent(close)
                .addAction(new Notification.Action.Builder(null, "Close", close).build());
        if (android.os.Build.VERSION.SDK_INT >= 31) {
            note.setForegroundServiceBehavior(Notification.FOREGROUND_SERVICE_IMMEDIATE);
        }
        startForeground(ID, note.build(), ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PLAYBACK);
    }

    private void sound() {
        quiet();
        AudioAttributes alarm = new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ALARM)
                .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build();
        vibrator = getSystemService(Vibrator.class);
        vibrator.vibrate(VibrationEffect.createWaveform(new long[]{0, 600, 500}, 0), alarm);
        for (int type : new int[]{RingtoneManager.TYPE_ALARM, RingtoneManager.TYPE_RINGTONE}) {
            Uri tone = RingtoneManager.getActualDefaultRingtoneUri(this, type);
            if (tone == null) continue;
            MediaPlayer next = new MediaPlayer();
            try {
                next.setAudioAttributes(alarm);
                next.setDataSource(this, tone);
                next.setLooping(true);
                next.setWakeMode(this, PowerManager.PARTIAL_WAKE_LOCK);
                next.prepare();
                next.start();
                player = next;
                return;
            } catch (Exception e) {  // the chosen tone may be gone, then the next one is tried
                next.release();
            }
        }
    }

    private void quiet() {
        if (player != null) player.release();
        player = null;
        if (vibrator != null) vibrator.cancel();
    }

    @Override
    public void onDestroy() {
        quiet();
        clock.removeCallbacksAndMessages(null);
        ringing.clear();
        running = null;
        changed();
    }
}
