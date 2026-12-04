# RB-025: Slow queries and lock contention
Services: postgres
Tags: postgres, slow query, locks, vacuum

## 1. Symptoms
High postgres latency with normal connection counts and disk usage; long-running queries holding locks.

## 2. Remediation
Identify the blocking query and cancel it through the DBA tooling. This is distinct from connection exhaustion (RB-004) and disk full (RB-006).
