# RB-003: Cache (Redis) outage
Services: cache, checkout, inventory
Tags: redis, cache, connection refused, latency, 6379

## 1. Symptoms
High p99 latency (seconds) on checkout and inventory with a small error rate, logs showing "redis.exceptions.ConnectionError ... cache:6379. Connection refused" and "cache miss fallback to database".

## 2. Diagnosis
The services calling the cache are the symptom, not the cause. Run get_metrics on cache: status "down" or error_rate 1.0 confirms. get_logs on cache often shows the crash reason (fork: Cannot allocate memory).

## 3. Remediation
restart_service("cache") brings the cache process back. Do not restart checkout or inventory: they recover automatically when the cache returns. clear_cache is not a fix for a down cache.

## 4. Verification
Cache status running; checkout and inventory p99 latency under 800 ms for three consecutive checks.
