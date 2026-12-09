# NYE watcher
Read-only Hostelworld availability check every 15 min until 31 Dec 12:00 Kraków time. Pushes to ntfy (topic in a repo secret).
Each run loops for ~5.5 h, then re-triggers itself; the cron is only a restart backup.
