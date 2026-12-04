#!/usr/bin/env bash
# Deploys OpsWarden to Google Cloud Run with Firestore as the durable store.
#
#   PROJECT_ID=my-project REGION=us-central1 ./deploy/cloudrun/deploy.sh
#
# Secrets are read from your local environment / .env and stored in Secret
# Manager (never baked into the image or passed as plain env vars):
#   NVIDIA_API_KEY (required), GEMINI_API_KEY (optional), APPROVERS, APPROVAL_HMAC_SECRET
set -euo pipefail
cd "$(dirname "$0")/../.."
[ -f .env ] && set -a && . ./.env && set +a

PROJECT_ID="${PROJECT_ID:?set PROJECT_ID}"
REGION="${REGION:-us-central1}"
REPO=opswarden
IMAGE="${REGION}-docker.pkg.dev/${PROJECT_ID}/${REPO}/opswarden:$(date +%Y%m%d-%H%M%S)"
SA="opswarden-agent@${PROJECT_ID}.iam.gserviceaccount.com"
LAB_API_TOKEN="${LAB_API_TOKEN:-$(openssl rand -hex 16)}"
LAB_ADMIN_TOKEN="${LAB_ADMIN_TOKEN:-$(openssl rand -hex 16)}"

gcloud config set project "$PROJECT_ID" >/dev/null
gcloud services enable run.googleapis.com firestore.googleapis.com cloudbuild.googleapis.com \
  artifactregistry.googleapis.com secretmanager.googleapis.com logging.googleapis.com monitoring.googleapis.com

# --- Firestore (Native mode) is the system of record on Cloud Run ---------------
gcloud firestore databases describe --database="(default)" >/dev/null 2>&1 || \
  gcloud firestore databases create --database="(default)" --location=nam5 --type=firestore-native

# --- service account with least privilege --------------------------------------
gcloud iam service-accounts describe "$SA" >/dev/null 2>&1 || \
  gcloud iam service-accounts create opswarden-agent --display-name "OpsWarden agent"
for role in roles/datastore.user roles/secretmanager.secretAccessor roles/logging.logWriter roles/monitoring.metricWriter; do
  for attempt in 1 2 3 4 5; do  # a new service account takes a few seconds to propagate
    gcloud projects add-iam-policy-binding "$PROJECT_ID" --member "serviceAccount:$SA" --role "$role" \
      --condition=None >/dev/null 2>&1 && break
    sleep 10
  done
done

# --- secrets ---------------------------------------------------------------------
put_secret() {  # name value
  [ -z "$2" ] && return 0
  gcloud secrets describe "$1" >/dev/null 2>&1 || gcloud secrets create "$1" --replication-policy=automatic >/dev/null
  printf '%s' "$2" | gcloud secrets versions add "$1" --data-file=- >/dev/null
}
put_secret opswarden-nvidia-api-key "${NVIDIA_API_KEY:?NVIDIA_API_KEY must be set}"
put_secret opswarden-gemini-api-key "${GEMINI_API_KEY:-}"
put_secret opswarden-approvers "${APPROVERS:?APPROVERS must be set}"
put_secret opswarden-approval-hmac "${APPROVAL_HMAC_SECRET:?APPROVAL_HMAC_SECRET must be set}"
put_secret opswarden-lab-api-token "$LAB_API_TOKEN"
put_secret opswarden-lab-admin-token "$LAB_ADMIN_TOKEN"

# --- build -----------------------------------------------------------------------
gcloud artifacts repositories describe "$REPO" --location "$REGION" >/dev/null 2>&1 || \
  gcloud artifacts repositories create "$REPO" --repository-format=docker --location "$REGION"
gcloud builds submit --tag "$IMAGE" .

# --- chaos lab (simulated production; single instance because its world state is in memory) ---
gcloud run deploy opswarden-lab --image "$IMAGE" --region "$REGION" --service-account "$SA" \
  --command sh --args="-c,uvicorn lab.app:app --host 0.0.0.0 --port \$PORT" \
  --min-instances 0 --max-instances 1 --memory 512Mi --cpu 1 --allow-unauthenticated \
  --set-secrets "LAB_API_TOKEN=opswarden-lab-api-token:latest,LAB_ADMIN_TOKEN=opswarden-lab-admin-token:latest"
LAB_URL=$(gcloud run services describe opswarden-lab --region "$REGION" --format 'value(status.url)')

# --- agent -----------------------------------------------------------------------
# --no-cpu-throttling: incidents run in background threads after the webhook
# returns, so the instance must keep CPU outside request handling.
SECRETS="NVIDIA_API_KEY=opswarden-nvidia-api-key:latest,APPROVERS=opswarden-approvers:latest,APPROVAL_HMAC_SECRET=opswarden-approval-hmac:latest,LAB_API_TOKEN=opswarden-lab-api-token:latest,LAB_ADMIN_TOKEN=opswarden-lab-admin-token:latest"
[ -n "${GEMINI_API_KEY:-}" ] && SECRETS="$SECRETS,GEMINI_API_KEY=opswarden-gemini-api-key:latest"
gcloud run deploy opswarden-agent --image "$IMAGE" --region "$REGION" --service-account "$SA" \
  --min-instances 0 --max-instances 2 --memory 1Gi --cpu 1 --no-cpu-throttling --timeout 300 \
  --allow-unauthenticated \
  --set-env-vars "^@^STORE_BACKEND=firestore@GOOGLE_CLOUD_PROJECT=${PROJECT_ID}@LAB_URL=${LAB_URL}@NIM_MODEL=${NIM_MODEL:-nvidia/nemotron-3-ultra-550b-a55b}@NIM_EMBED_MODEL=${NIM_EMBED_MODEL:-nvidia/nemotron-3.5-embed-1b}@GEMINI_MODEL=${GEMINI_MODEL:-gemini-3.5-flash-lite}@LLM_PROVIDERS=${LLM_PROVIDERS:-nim,gemini}@SQLITE_PATH=/tmp/cache/unused.db" \
  --set-secrets "$SECRETS"
AGENT_URL=$(gcloud run services describe opswarden-agent --region "$REGION" --format 'value(status.url)')
gcloud run services update opswarden-agent --region "$REGION" --update-env-vars "PUBLIC_BASE_URL=${AGENT_URL}" >/dev/null

echo "agent: $AGENT_URL"
echo "lab:   $LAB_URL"
