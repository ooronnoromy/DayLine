package com.dayline.app;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

/** The phone's alarm clock says it is time. */
public class AlarmReceiver extends BroadcastReceiver {
    @Override
    public void onReceive(Context c, Intent intent) {
        Alarms.rang(c, intent.getLongExtra("id", 0), intent.getLongExtra("at", 0));
        c.startForegroundService(new Intent(c, AlarmService.class)
                .setAction(AlarmService.RING).putExtras(intent));
    }
}
