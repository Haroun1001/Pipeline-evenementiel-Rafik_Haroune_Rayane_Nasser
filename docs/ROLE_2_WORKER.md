# Rôle 2 : Développeur Worker (le contrôle des rapports)

**Mission :** prendre chaque dépôt dans la queue, contrôler le fichier (lignes, mots, octets, SHA-256) et écrire le résultat. Un fichier en échec ne doit jamais bloquer les autres.

**Tu travailles dans :** `worker/` (propriété du rôle Worker dans `CODEOWNERS`) et `worker/tests/`.
**Référence :** `docs/CONTRAT.md`.

Le dépôt contient déjà un squelette : `worker/worker.py` (config, secrets, `get_queue_url`, `main`, arrêt propre sur SIGTERM), un Dockerfile et un test. **Tu remplis les `TODO(worker)`.**

## Étapes

1. **Lis `worker/worker.py`** et repère les `TODO(worker)` (`grep -n "TODO(worker)" worker/worker.py`).
2. **Métriques** (contrat) : `jobs_processed_total` (Counter), `jobs_failed_total` (Counter), `job_processing_seconds` (Histogram). Le serveur sur le port 9100 est déjà lancé dans `main()`.
3. **`compute_stats(data)`** : renvoie `{"lines", "words", "bytes", "sha256"}`. Décode en UTF-8 avec `errors="replace"` (un binaire ne doit pas faire planter). `lines` = `len(text.splitlines())`, `words` = `len(text.split())`, `bytes` = `len(data)`, `sha256` = `hashlib.sha256(data).hexdigest()`.
4. **`process(body, s3, table)`** :
   - décode le JSON du message (champs obligatoires : `job_id`, `bucket`, `key`) ;
   - lit l'objet S3 ; si `NoSuchKey` : lève `PermanentError` ;
   - écrit l'item `DONE` avec `lines`, `words`, `bytes`, `sha256`, `filename`, `processed_at`.
   Attention : `status`, `lines` et `bytes` sont des mots réservés DynamoDB. Avec `update_item`, passe-les par `ExpressionAttributeNames` ; avec `put_item` (recommandé ici), pas de souci.
5. **`handle(message, ...)`** : appelle `process()` en mesurant sa durée, puis :
   - succès : `delete_message` + `jobs_processed_total` ;
   - `PermanentError` : item `FAILED` avec `error`, `delete_message`, `jobs_failed_total` ;
   - autre exception : `change_message_visibility(VisibilityTimeout=0)` pour réessayer tout de suite (SQS l'envoie en `jobs-dlq` après 3 réceptions), `jobs_failed_total`.
   **Le worker ne plante jamais à cause d'un message.**
6. **Boucle dans `main()`** : `receive_message` en long polling (`WaitTimeSeconds=10`, `MaxNumberOfMessages=5`), puis `handle()` pour chaque message.
7. **Dockerfile** : build multi-stage, non-root, lecture seule (le `TODO(worker)` du Dockerfile détaille).
8. **Tests** (`worker/tests/test_worker.py`) : `compute_stats` (texte, vide, octets non UTF-8, SHA-256 connu), et `handle` avec des mocks (succès, fichier absent, JSON invalide).

## Comment vérifier

```bash
ruff check worker && pytest -q worker/tests
docker compose up -d --build
./scripts/check.sh worker        # envoie de vrais messages : DONE, FAILED, DLQ, métriques
```

## Définition de « terminé »

- [ ] `./scripts/check.sh worker` : toutes les cases vertes.
- [ ] Un fichier déposé via l'API passe à `DONE` avec les bons chiffres (`tests/e2e.sh` le vérifie).
- [ ] Un message invalide finit en `jobs-dlq` sans bloquer les autres.
- [ ] `/metrics` répond sur le port 9100.
- [ ] Image multi-stage, non-root, lecture seule.

## Dépendances

- **Tu as besoin de la Plateforme** (Floci + init) pour tester pour de vrai. Avant ça, avance avec des mocks.
- **L'API** : seulement le format du message SQS (contrat).
- **CI & Ops** utilise ton Dockerfile, tes tests et ton `/metrics`.

## Règles du dépôt (vérifiées automatiquement sur chaque PR)

- Une branche par tâche, **PR depuis le dépôt de l'équipe** (pas de fork), relue par au moins un autre membre.
- Commits : `type(scope): message` avec `type` dans `feat|fix|docs|test|refactor|chore|ci|perf` et `scope` dans `api|worker|infra|ci|ops|docs|team`. Exemple : `feat(worker): compute file stats`.
- La description de la PR contient `Closes #<numéro d'issue>`. Crée une issue pour ta tâche avant de coder.
