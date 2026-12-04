# RB-024: Cache hit-rate degradation (not an outage)
Services: cache
Tags: cache, eviction, hit rate, maxmemory

## 1. Symptoms
Gradual drop in cache hit rate with the cache process healthy and reachable.

## 2. Remediation
Tune maxmemory_mb with update_config("cache", "maxmemory_mb", value) during business hours. If the cache process is down or refusing connections, use RB-003 instead.
