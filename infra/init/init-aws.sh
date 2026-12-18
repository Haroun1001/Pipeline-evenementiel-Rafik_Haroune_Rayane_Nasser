#!/usr/bin/env bash
# Crée les ressources AWS du contrat dans Floci. IDEMPOTENT : peut être relancé sans erreur.
# Exécuté par le service `init` (image amazon/aws-cli) avec AWS_ENDPOINT_URL=http://floci:4566.
set -euo pipefail

BUCKET_NAME="${BUCKET_NAME:-uploads}"
QUEUE_NAME="${QUEUE_NAME:-jobs}"
DLQ_NAME="${QUEUE_NAME}-dlq"
TABLE_NAME="${TABLE_NAME:-results}"
MAX_RECEIVE_COUNT="${MAX_RECEIVE_COUNT:-3}"   # docs/CONTRAT.md : maxReceiveCount=3

# En mode Swarm, les identifiants arrivent par Docker secrets (comme pour l'API et le worker)
[ -f /run/secrets/aws_access_key_id ] && AWS_ACCESS_KEY_ID="$(cat /run/secrets/aws_access_key_id)"
[ -f /run/secrets/aws_secret_access_key ] && AWS_SECRET_ACCESS_KEY="$(cat /run/secrets/aws_secret_access_key)"
export AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_PAGER=""

echo "==> Attente de Floci sur ${AWS_ENDPOINT_URL}"
ready=0
for _ in $(seq 1 30); do
  if aws s3api list-buckets >/dev/null 2>&1; then ready=1; break; fi
  sleep 2
done
if [ "$ready" != 1 ]; then
  # Échec explicite : compose l'affiche, Swarm relance la tâche (restart_policy on-failure)
  echo "❌ Floci injoignable sur ${AWS_ENDPOINT_URL} après 60 s" >&2
  exit 1
fi

# --- S3 : bucket -------------------------------------------------------------------
# head-bucket d'abord ; « || head-bucket » après create couvre deux init lancées en même temps
if aws s3api head-bucket --bucket "$BUCKET_NAME" >/dev/null 2>&1; then
  echo "==> Bucket s3://${BUCKET_NAME} : déjà présent"
else
  aws s3api create-bucket --bucket "$BUCKET_NAME" >/dev/null \
    || aws s3api head-bucket --bucket "$BUCKET_NAME" >/dev/null
  echo "==> Bucket s3://${BUCKET_NAME} : créé"
fi

# --- SQS : DLQ puis queue principale avec RedrivePolicy ---------------------------------
# create-queue sans attributs est idempotent (renvoie l'URL existante) ; les attributs sont
# appliqués ensuite par set-queue-attributes, qui écrase sans erreur à chaque exécution.
dlq_url=$(aws sqs create-queue --queue-name "$DLQ_NAME" --query QueueUrl --output text)
dlq_arn=$(aws sqs get-queue-attributes --queue-url "$dlq_url" \
  --attribute-names QueueArn --query Attributes.QueueArn --output text)
echo "==> DLQ ${DLQ_NAME} : ${dlq_arn}"

queue_url=$(aws sqs create-queue --queue-name "$QUEUE_NAME" --query QueueUrl --output text)
# RedrivePolicy est elle-même une chaîne JSON, d'où l'échappement des guillemets internes
redrive="{\"deadLetterTargetArn\":\"${dlq_arn}\",\"maxReceiveCount\":\"${MAX_RECEIVE_COUNT}\"}"
aws sqs set-queue-attributes --queue-url "$queue_url" \
  --attributes "{\"RedrivePolicy\":\"${redrive//\"/\\\"}\"}"
echo "==> Queue ${QUEUE_NAME} : ${queue_url} (redrive -> ${DLQ_NAME} après ${MAX_RECEIVE_COUNT} réceptions)"

# --- DynamoDB : table results, clé de partition job_id (S) -------------------------------
if aws dynamodb describe-table --table-name "$TABLE_NAME" >/dev/null 2>&1; then
  echo "==> Table ${TABLE_NAME} : déjà présente"
else
  aws dynamodb create-table --table-name "$TABLE_NAME" \
    --attribute-definitions AttributeName=job_id,AttributeType=S \
    --key-schema AttributeName=job_id,KeyType=HASH \
    --billing-mode PAY_PER_REQUEST >/dev/null \
    || aws dynamodb describe-table --table-name "$TABLE_NAME" >/dev/null
  echo "==> Table ${TABLE_NAME} : créée"
fi
aws dynamodb wait table-exists --table-name "$TABLE_NAME"

echo "==> Init terminée"
