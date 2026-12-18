"""Worker du pipeline : consomme la queue SQS, analyse le fichier S3, écrit le résultat dans DynamoDB.

Contrat : voir docs/CONTRAT.md (source de vérité partagée avec l'API).
"""

import hashlib
import json
import logging
import os
import signal
import time
from datetime import UTC, datetime

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from prometheus_client import Counter, Histogram, start_http_server

BUCKET_NAME = os.environ.get("BUCKET_NAME", "uploads")
QUEUE_NAME = os.environ.get("QUEUE_NAME", "jobs")
TABLE_NAME = os.environ.get("TABLE_NAME", "results")
METRICS_PORT = int(os.environ.get("METRICS_PORT", "9100"))
SECRETS_DIR = os.environ.get("SECRETS_DIR", "/run/secrets")

logging.basicConfig(level=logging.INFO, format="%(asctime)s worker %(levelname)s %(message)s")
log = logging.getLogger("worker")

WAIT_SECONDS = int(os.environ.get("SQS_WAIT_SECONDS", "10"))  # < stop_grace_period (15 s)

JOBS_PROCESSED = Counter("jobs_processed", "Jobs traités avec succès (DONE)")
JOBS_FAILED = Counter("jobs_failed", "Jobs en échec (FAILED ou message retenté)")
PROCESSING_SECONDS = Histogram("job_processing_seconds", "Durée de traitement d'un message")


class PermanentError(Exception):
    """Erreur définitive (fichier absent...) : inutile de réessayer le message."""

    def __init__(self, message, job_id=None):
        super().__init__(message)
        self.job_id = job_id


running = True


def stop(signum, _frame):
    """SIGTERM (docker stop, rolling update) : on finit le message en cours puis on sort."""
    global running
    log.info("signal %s reçu, arrêt après le message en cours", signum)
    running = False


def read_secret(name, env_var):
    """Lit un Docker secret (/run/secrets/<name>), sinon la variable d'environnement."""
    try:
        with open(os.path.join(SECRETS_DIR, name), encoding="utf-8") as f:
            return f.read().strip()
    except FileNotFoundError:
        return os.environ.get(env_var)


def aws(service, kind="client"):
    """Crée un client (ou une ressource) boto3 pointant vers Floci."""
    factory = boto3.client if kind == "client" else boto3.resource
    return factory(
        service,
        endpoint_url=os.environ.get("AWS_ENDPOINT_URL"),
        region_name=os.environ.get("AWS_DEFAULT_REGION", "us-east-1"),
        aws_access_key_id=read_secret("aws_access_key_id", "AWS_ACCESS_KEY_ID"),
        aws_secret_access_key=read_secret("aws_secret_access_key", "AWS_SECRET_ACCESS_KEY"),
        config=Config(connect_timeout=2, read_timeout=15, retries={"max_attempts": 2}),
    )


def compute_stats(data):
    """Calcule les statistiques du contrat pour le contenu `data` (bytes)."""
    text = data.decode("utf-8", errors="replace")  # un binaire ne doit jamais faire planter le calcul
    return {
        "lines": len(text.splitlines()),
        "words": len(text.split()),
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
    }


def now():
    """Horodatage ISO 8601 en UTC (contrat)."""
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def process(body, s3, table):
    """Traite un message SQS. Lève PermanentError si le job ne pourra jamais réussir."""
    msg = json.loads(body)  # JSON invalide / champ manquant : l'exception remonte (retry puis DLQ)
    job_id, bucket, key = msg["job_id"], msg["bucket"], msg["key"]
    try:
        data = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") in ("NoSuchKey", "NoSuchBucket", "404"):
            raise PermanentError(f"fichier introuvable : s3://{bucket}/{key}", job_id) from exc
        raise  # erreur S3 transitoire : retry
    stats = compute_stats(data)
    # update_item (et non put_item) : on conserve les champs écrits par l'API (submitted_at...).
    # status, lines et bytes sont des mots réservés DynamoDB : passage par ExpressionAttributeNames.
    table.update_item(
        Key={"job_id": job_id},
        UpdateExpression=(
            "SET #s = :s, filename = :f, s3_key = :k, #l = :l, words = :w, #b = :b, sha256 = :h, finished_at = :t"
        ),
        ExpressionAttributeNames={"#s": "status", "#l": "lines", "#b": "bytes"},
        ExpressionAttributeValues={
            ":s": "DONE",
            ":f": msg.get("filename") or key.rsplit("/", 1)[-1],
            ":k": key,
            ":l": stats["lines"],
            ":w": stats["words"],
            ":b": stats["bytes"],
            ":h": stats["sha256"],
            ":t": now(),
        },
    )


def mark_failed(table, job_id, error):
    """Écrit l'état FAILED (status et error sont des mots réservés DynamoDB)."""
    table.update_item(
        Key={"job_id": job_id},
        UpdateExpression="SET #s = :s, #e = :e, finished_at = :t",
        ExpressionAttributeNames={"#s": "status", "#e": "error"},
        ExpressionAttributeValues={":s": "FAILED", ":e": error[:200], ":t": now()},
    )


def release(sqs, queue_url, receipt):
    """Rend le message immédiatement re-livrable : après 3 réceptions, SQS l'envoie en DLQ."""
    try:
        sqs.change_message_visibility(QueueUrl=queue_url, ReceiptHandle=receipt, VisibilityTimeout=0)
    except Exception as exc:  # noqa: BLE001
        log.warning("impossible de rendre le message (%s) : il reviendra après le visibility timeout", exc)


def handle(message, sqs, queue_url, s3, table):
    """Traite un message et décide de son sort : supprimé, FAILED, ou retenté (→ DLQ)."""
    receipt = message["ReceiptHandle"]
    start = time.time()
    try:
        process(message["Body"], s3, table)
        sqs.delete_message(QueueUrl=queue_url, ReceiptHandle=receipt)
        JOBS_PROCESSED.inc()
    except PermanentError as exc:
        JOBS_FAILED.inc()
        log.warning("job %s en échec définitif : %s", exc.job_id, exc)
        try:
            mark_failed(table, exc.job_id, str(exc))
            sqs.delete_message(QueueUrl=queue_url, ReceiptHandle=receipt)
        except Exception as exc2:  # noqa: BLE001
            log.error("impossible d'écrire FAILED (%s) : message retenté", exc2)
            release(sqs, queue_url, receipt)
    except Exception as exc:  # noqa: BLE001 - jamais de crash à cause d'un message
        JOBS_FAILED.inc()
        log.warning("échec du message %s : %s (retry puis DLQ)", message.get("MessageId"), exc)
        release(sqs, queue_url, receipt)
    finally:
        PROCESSING_SECONDS.observe(time.time() - start)


def get_queue_url(sqs):
    """Attend que la queue existe (l'init infra peut être en retard au démarrage)."""
    while running:
        try:
            return sqs.get_queue_url(QueueName=QUEUE_NAME)["QueueUrl"]
        except Exception as exc:  # noqa: BLE001
            log.warning("queue %s indisponible (%s), nouvel essai dans 2 s", QUEUE_NAME, exc)
            time.sleep(2)
    return None


def main():
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    start_http_server(METRICS_PORT)
    sqs, s3 = aws("sqs"), aws("s3")
    table = aws("dynamodb", "resource").Table(TABLE_NAME)
    queue_url = get_queue_url(sqs)
    log.info("en écoute sur %s, métriques sur :%d", queue_url, METRICS_PORT)
    while running:
        try:
            resp = sqs.receive_message(
                QueueUrl=queue_url, MaxNumberOfMessages=5, WaitTimeSeconds=WAIT_SECONDS
            )
        except Exception as exc:  # noqa: BLE001 - Floci indisponible : on réessaie, sans planter
            log.warning("receive_message a échoué (%s), nouvel essai dans 2 s", exc)
            time.sleep(2)
            continue
        for message in resp.get("Messages", []):
            if not running:  # arrêt demandé : on rend les messages restants aux autres replicas
                release(sqs, queue_url, message["ReceiptHandle"])
                continue
            handle(message, sqs, queue_url, s3, table)
    log.info("arrêt propre")


if __name__ == "__main__":
    main()
