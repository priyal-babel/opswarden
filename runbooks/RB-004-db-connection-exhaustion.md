# RB-004: Database connection exhaustion (too many clients)
Services: postgres, payments, checkout, inventory
Tags: postgres, connections, pool, too many clients, misconfiguration, db_pool_size

## 1. Symptoms
"FATAL: sorry, too many clients already" from postgres, "db pool wait timeout" in payments or checkout, postgres connections equal to max_connections.

## 2. Diagnosis
The service reporting errors is usually a victim. Find the service that holds the connections: run get_config on each application service and compare db_pool_size multiplied by replicas. The standard db_pool_size is 10 per replica. A service whose db_pool_size was raised far above standard is the root cause (misconfiguration). Postgres logs show which application_name holds the pool.

## 3. Remediation
Restore the offending service's pool with update_config(service, "db_pool_size", 10). Do not raise postgres max_connections and do not restart postgres: it drops all in-flight transactions.

## 4. Verification
postgres connections below 80% of max_connections; payments and checkout error rate below 2% for three checks.
