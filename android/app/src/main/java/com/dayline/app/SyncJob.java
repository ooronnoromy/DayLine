package com.dayline.app;

import android.app.job.JobInfo;
import android.app.job.JobParameters;
import android.app.job.JobScheduler;
import android.app.job.JobService;
import android.content.ComponentName;
import android.content.Context;

/** Looks for reminders that were added or changed on another device. */
public class SyncJob extends JobService {
    private static final int REGULAR = 1, SOON = 2;

    private static JobInfo.Builder job(Context c, int id) {
        return new JobInfo.Builder(id, new ComponentName(c, SyncJob.class))
                .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY).setPersisted(true);
    }

    static void regularly(Context c) {
        JobScheduler jobs = c.getSystemService(JobScheduler.class);
        if (jobs.getPendingJob(REGULAR) == null) {
            jobs.schedule(job(c, REGULAR).setPeriodic(15 * 60_000).build());
        }
    }

    static void soon(Context c) {
        c.getSystemService(JobScheduler.class).schedule(
                job(c, SOON).setMinimumLatency(5_000).build());
    }

    @Override
    public boolean onStartJob(JobParameters job) {
        Alarms.sync(this, null, () -> jobFinished(job, false));
        return true;
    }

    @Override
    public boolean onStopJob(JobParameters job) {
        return true;
    }
}
