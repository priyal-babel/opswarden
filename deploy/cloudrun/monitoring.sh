#!/usr/bin/env bash
# Log-based metrics in Cloud Monitoring, built from OpsWarden's structured JSON logs.
set -euo pipefail
PROJECT_ID="${PROJECT_ID:?set PROJECT_ID}"
gcloud config set project "$PROJECT_ID" >/dev/null
mk() { gcloud logging metrics describe "$1" >/dev/null 2>&1 || gcloud logging metrics create "$1" --description "$2" --log-filter "$3"; }
mk opswarden_guardrail_events "Guardrail engagements (webhook rejects, approval refusals, rate limits)" \
  'resource.type="cloud_run_revision" AND resource.labels.service_name="opswarden-agent" AND jsonPayload.guardrail:*'
mk opswarden_llm_calls "LLM calls made by the agent" \
  'resource.type="cloud_run_revision" AND resource.labels.service_name="opswarden-agent" AND jsonPayload.message="llm call"'
mk opswarden_llm_provider_errors "LLM provider failures (fallback triggered)" \
  'resource.type="cloud_run_revision" AND resource.labels.service_name="opswarden-agent" AND jsonPayload.message="llm provider error"'
mk opswarden_incident_segments "Incident run segments finished" \
  'resource.type="cloud_run_revision" AND resource.labels.service_name="opswarden-agent" AND jsonPayload.message="incident run segment finished"'
echo "Log-based metrics created. View: Cloud Console > Monitoring > Metrics explorer > logging/user/opswarden_*"
