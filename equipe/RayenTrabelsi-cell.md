# Fiche individuelle — @RayenTrabelsi-cell

> Copiez ce fichier en `equipe/<votre-login>.md` (séquence 0) et complétez-le au fil de l'atelier.
> Cette fiche compte dans votre note individuelle : soyez précis et honnête.

## Rôle(s)

Worker

## Ce que j'ai livré

| PR | Titre | Issue fermée |
|---|---|---|
| #8 | chore(team): add RayenTrabelsi-cell as Worker | Refs #7 |
| #13 | feat(worker): analyze files and handle SQS messages with FAILED/DLQ paths | #11 |
| #14 | feat(worker): multi-stage non-root Dockerfile with healthcheck | #12 |
| #24 | docs(docs): answer worker questions in RENDU | #23 |

## Les reviews que j'ai faites

| PR relue | Ce que j'ai vérifié / proposé |
|---|---|
| #2 | Contrat v1 : noms de queue/DLQ/table, format du message et champs obligatoires pour le worker |
| #19 | Init AWS lancée 2 fois sur un Floci neuf (idempotente), `RedrivePolicy` avec `maxReceiveCount=3`, `check.sh worker` OK ; remarque : `VisibilityTimeout` reste à 30 s par défaut |
| #20 | Compose durci : worker en lecture seule, non-root, réseau `back` seul ; écriture refusée dans `/app`, autorisée dans `/tmp` ; `check.sh worker` 10/10 ; arrêt en 7 s |
| #6 | PR d'équipe CI & Ops : placeholders `@LOGIN_OPS` remplacés, format du tableau conservé, `Refs #7`, merge sans conflit (`git merge-tree`) |
| #22 | PR d'équipe API : 1re version, tableau d'`EQUIPE.md` cassé et lignes Worker et Plateforme remises en placeholder → changements demandés ; version corrigée (cf001ff) : seule `@LOGIN_API` change → approuvée |
| #28 | RENDU Plateforme : vérifié en Swarm que `worker` et `tasks.worker` ne se résolvent pas depuis `front`, alors que `back` voit les 2 replicas |
| #29 | Fiche Plateforme : PR, issues et reviews citées vérifiées |

## Une difficulté rencontrée et comment je l'ai résolue

En testant contre Floci, j'ai vu que le worker écrivait `finished_at`, alors que le contrat v1 demande `processed_at` (et réserve `filename` à l'API) : les tests unitaires passaient parce qu'ils vérifiaient mon propre nom de champ. J'ai aligné le code et les tests sur `docs/CONTRAT.md` (#13).
Autre piège : `wc -w` donnait 56 mots pour `tests/fixtures/sample.txt` et le worker 57. En locale `C`, `wc` ne compte pas le tiret `—` comme un mot ; en `C.UTF-8`, il donne 57, comme le worker et `tests/e2e.sh`.

## Ce que j'ai appris d'un autre rôle

Plateforme : avec `read_only: true` et un `tmpfs` sur `/tmp`, une application qui n'écrit pas sur disque ne voit aucune différence, et un attaquant ne peut plus modifier le code dans le conteneur. Mettre le worker sur le seul réseau `back`, sans port publié, le rend injoignable depuis l'extérieur alors que Prometheus le scrape toujours.

## Score `./scripts/check.sh <mon rôle>` en fin d'atelier

```text
━━ Rôle Worker (worker/)
  ✅ Image localhost:5000/pipeline-worker:1.0.0 construite
  ✅ L'image tourne avec un utilisateur non-root (USER 10001)
  ✅ Dockerfile multi-stage (≥ 2 FROM)
  ✅ Image < 200 Mo (actuellement 187 Mo)
  ✅ HEALTHCHECK présent dans l'image
  ✅ Un message valide produit un item DONE avec les bonnes valeurs
  ✅ Un message invalide finit en FAILED ou en DLQ (sans planter le worker)
  ✅ Le worker est toujours en vie après le message invalide
  ✅ :9100/metrics expose jobs_processed_total
  ✅ Tests unitaires worker/ (pytest)

━━ Score
  worker  10 / 10
```

(code de #13 + #14, `compose.yml` de #20, init de #19, avant merge)
