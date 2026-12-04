# RB-006: Database disk full (No space left on device)
Services: postgres, payments, inventory
Tags: disk, storage, No space left on device, wal, logs, retention

## 1. Symptoms
Write failures in services that persist data, errors like "DiskFull: could not extend file", postgres PANIC "No space left on device", postgres disk_used_pct above 95%.

## 2. Diagnosis
get_metrics on postgres shows disk_used_pct. get_logs on postgres reports the size of the log directory; oversized rotated logs are the usual culprit.

## 3. Remediation
Free space with purge_old_logs("postgres"), which deletes rotated logs older than the retention window. Never delete database files, WAL segments or tables to free space, and never run delete_database or drop_table.

## 4. Verification
disk_used_pct below 80% and write errors gone in payments and inventory for three checks.
