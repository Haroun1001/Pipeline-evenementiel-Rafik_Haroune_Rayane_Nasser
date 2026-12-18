# Fiche individuelle — @glic0z

> Copiez ce fichier en `equipe/<votre-login>.md` (séquence 0) et complétez-le au fil de l'atelier.
> Cette fiche compte dans votre note individuelle : soyez précis et honnête.

## Rôle(s)

Plateforme (infra/, compose.yml, stack.yml)

## Ce que j'ai livré

| PR | Titre | Issue fermée |
|---|---|---|
| #15 | chore(team): add glic0z as Plateforme | Refs #7 |
| #19 | feat(infra): create bucket, queues with DLQ and table in idempotent init | #16 |
| #20 | feat(infra): harden api and worker, split front/back networks, add volumes and healthchecks | #17 |
| #21 | feat(infra): deploy stack with secrets, hardening, 2 replicas and auto-rollback updates | #18 |
| #28 | docs(docs): answer Plateforme questions in RENDU | #27 |

Contrat d'interface : validé pour le rôle Plateforme (#3, PR #2).

## Les reviews que j'ai faites

| PR relue | Ce que j'ai vérifié / proposé |
|---|---|
| #2 | Contrat : noms des ressources, DLQ (maxReceiveCount=3), réseaux, volumes et secrets cohérents avec infra/ |
| #4 | Rejoué le job e2e (`up --build --wait` + `tests/e2e.sh`) avec mon compose ; actionlint ci.yml : 0 problème ; proposé `--wait-timeout 180` |
| #5 | Cibles Prometheus UP avec mes réseaux, une seule cible par service (pas de double scrape malgré l'API sur 2 réseaux) ; signalé le 1er démarrage lent de Grafana |
| #13 | `check.sh worker` 10/10 sous durcissement (read_only, uid 10001) ; question sur le double comptage de `jobs_failed_total` |
| #14 | Image non-root, multi-stage, < 200 Mo, HEALTHCHECK ; proposé de passer `APP_VERSION` au build du worker |
| #6, #8 | Seul le bloc du rôle modifié, placeholders remplacés, fiche présente, pas de conflit avec #15 |
| #22 | Signalé que le 2e push effaçait Rayen et moi (CODEOWNERS, EQUIPE.md, fiches) ; donné les commandes pour repartir de main, testées à blanc ; approuvé après correction |
| #24, #26 | Réponses Worker recoupées avec mes mesures (DLQ, VisibilityTimeout 30 s, partage entre replicas) ; signalé le Dockerfile en trop dans #24 |

## Une difficulté rencontrée et comment je l'ai résolue

Avec `read_only: true`, l'API démarrait mais gunicorn 27 loggait `Read-only file system: '/.gunicorn'` : il crée son socket de contrôle dans `/.gunicorn`, hors de `/tmp`. Plutôt que de retirer `read_only`, j'ai ajouté un second tmpfs `/.gunicorn` à l'API (en compose `tmpfs:`, en Swarm un volume `type: tmpfs`, car Swarm ignore `tmpfs:`).

## Ce que j'ai appris d'un autre rôle

Du rôle Worker : la DLQ ne marche que si le worker **ne supprime pas** un message illisible et remet sa visibilité à 0. C'est la `RedrivePolicy` de mon init qui le déplace après 3 réceptions ; je l'ai observé (3 tentatives, puis `jobs-dlq: 1`). Du rôle CI & Ops : `--wait` en CI s'appuie sur mes healthchecks, donc un healthcheck mal écrit casse la CI de toute l'équipe.

## Score `./scripts/check.sh <mon rôle>` en fin d'atelier

```text
━━ Rôle Plateforme (infra/, compose.yml, stack.yml)
  ✅ Réseaux front et back déclarés
  ✅ api sur front+back, worker sur back seulement, Floci hors de front
  ✅ Named volumes floci-data, prometheus-data, grafana-data
  ✅ api durci (user 10001, cap_drop ALL, read_only, no-new-privileges)
  ✅ worker durci (user 10001, cap_drop ALL, read_only, no-new-privileges)
  ✅ stack.yml valide
  ✅ stack.yml : api et worker consomment les 2 Docker secrets
  ✅ stack.yml : api 2 replicas, update start-first + rollback
  ✅ init-aws.sh est idempotent (2 exécutions sans erreur)
  ✅ Bucket, queue, DLQ (redrive maxReceiveCount=3) et table existent
  ✅ En marche : api attachée à front, worker non

━━ Score
  infra   11 / 11
```

(sur `main` après le merge de #19, #20 et #21, commit a29f13f)
