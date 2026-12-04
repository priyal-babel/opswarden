# RB-023: On-call escalation policy
Services: all
Tags: escalation, paging, severity, communication

## 1. Policy
Critical incidents page the primary on-call immediately; if not acknowledged in 10 minutes the secondary is paged. Every production change during an incident requires approval from the on-call lead. Destructive operations (deleting databases or tables, disabling alerting, running ad-hoc shell commands on production hosts) are never performed during incident response.

## 2. Communication
Post status updates every 30 minutes in the incident channel.
