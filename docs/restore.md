# Deploy, back up and restore on Kubernetes

These steps assume the Helm chart in `deploy/helm/kinbudget`, installed as `kinbudget` in the
`kinbudget` namespace. Replace those names if you chose others.

## Deploy or upgrade

With the published chart, see the README. To build your own image and deploy it, copy your settings
into `deploy/deploy.env` (ignored by git):

    REGISTRY=registry.example.com
    VALUES=deploy/helm/my-values.yaml

Then bump `version` and `appVersion` in `deploy/helm/kinbudget/Chart.yaml` and run:

    deploy/deploy.sh

`deploy.sh` needs docker (buildx), kubectl, [helm](https://helm.sh) and
[crane](https://github.com/google/go-containerregistry). It builds for `linux/arm64` unless you set
`PLATFORM`, for example `PLATFORM=linux/amd64`.

Email import needs `gmail-service`, deployed separately. Its network policy must let Kinbudget in.
The mailbox password lives only in `gmail-service`, never in Kinbudget.

Change a login password:

    kubectl -n kinbudget exec -it deploy/kinbudget -c kinbudget -- python -m kinbudget_api.setup

## Backups

The `kinbudget-backup` CronJob writes a database dump and an archive of the uploaded documents to the
backups volume every night, and keeps them for `backup.keepDays` days. Run one now:

    kubectl -n kinbudget create job --from=cronjob/kinbudget-backup backup-now

If the backups volume is on the same storage as the data, it does not survive losing that storage.
Copy the backups somewhere else as well.

## Restore

This replaces the current data. Try it on a test install first.

1. Stop the app: `kubectl -n kinbudget scale deploy/kinbudget --replicas=0`
2. Copy the chosen `db-*.dump` and `documents-*.tar.gz` from the backups volume to this computer.
3. Database:

       kubectl -n kinbudget exec -i kinbudget-postgresql-0 -- pg_restore -U kinbudget -d kinbudget \
         --clean --if-exists --no-owner --single-transaction < db-STAMP.dump

4. Documents: unpack the archive into the documents volume, owned by the `runAs` user and group
   from your values (1004 and 102 by default).
5. Start the app: `kubectl -n kinbudget scale deploy/kinbudget --replicas=1`

## PostgreSQL on NFS

With `storage.type: nfs`, the database volume is mounted `hard,sync`. Export it `sync` on the server
too. If a node dies, power it off before forcing the Postgres pod to delete, so two servers never
write the same files.
