# RB-022: Message queue consumer lag
Services: async-receipts
Tags: kafka, consumer lag, queue, backlog

## 1. Symptoms
Consumer lag growing on the receipts topic; emails delayed.

## 2. Remediation
Scale the consumer group or pause the async_receipts feature. Lag does not cause synchronous checkout errors.
