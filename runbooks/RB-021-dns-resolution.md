# RB-021: DNS resolution failures
Services: all
Tags: dns, NXDOMAIN, resolver, coredns

## 1. Symptoms
"Temporary failure in name resolution" or NXDOMAIN in many services at once.

## 2. Remediation
Check the cluster resolver pods and upstream DNS. Restart the resolver deployment if it is crashlooping. Application restarts do not help.
