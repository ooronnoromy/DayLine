package com.dayline.app;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

public class BootReceiver extends BroadcastReceiver {
    @Override
    public void onReceive(Context c, Intent intent) {
        String what = intent.getAction();
        if (Intent.ACTION_BOOT_COMPLETED.equals(what) || Intent.ACTION_MY_PACKAGE_REPLACED.equals(what)) {
            Alarms.setAgain(c);
            if (Alarms.known(c)) SyncJob.soon(c);
        }
    }
}
