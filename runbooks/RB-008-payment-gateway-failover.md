# RB-008: Payment gateway outage (failover)
Services: payments, checkout
Tags: payment gateway, upstream timeout, circuit breaker, failover, third party

## 1. Symptoms
payments shows UpstreamTimeout errors against gateway-primary, an open circuit breaker, and checkout times out at the pay step. No recent deploy.

## 2. Diagnosis
get_logs on payments identifies the failing gateway and usually includes a health probe for gateway-secondary. get_config on payments shows which gateway is active. A third-party outage cannot be fixed by restarting or rolling back our own services.

## 3. Remediation
Route traffic to the healthy gateway with failover_payment_gateway("secondary"). This is a high-risk change (different fees and settlement), so it always needs human approval. Do not restart payments; it does not help with a third-party outage.

## 4. Verification
payments and checkout error rate under 2% for three checks. Fail back to primary only after the provider confirms recovery.
