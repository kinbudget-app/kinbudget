#!/usr/bin/env bash
# Builds the image, pushes it to your registry and installs or upgrades the chart.
# Needs docker (buildx), kubectl, helm and crane.
#
# Settings come from deploy/deploy.env (ignored by git), or from the environment:
#   REGISTRY   where to push the image, for example registry.example.com
#   VALUES     your values file for the chart, for example deploy/helm/my-values.yaml
#   PLATFORM   the cluster's platform (default linux/arm64)
#   RELEASE    the Helm release name (default kinbudget); it must match `name` in VALUES
#   NS         the namespace (default kinbudget)
# Any extra arguments go to `helm upgrade`.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ -f deploy/deploy.env ]] && source deploy/deploy.env
: "${REGISTRY:?Set REGISTRY in deploy/deploy.env or the environment}"
: "${VALUES:?Set VALUES to your values file}"
PLATFORM=${PLATFORM:-linux/arm64}
RELEASE=${RELEASE:-kinbudget}
NS=${NS:-kinbudget}
TAG=$(sed -n 's/^appVersion: "\(.*\)"/\1/p' deploy/helm/kinbudget/Chart.yaml)
IMAGE=$REGISTRY/kinbudget:$TAG

kubectl get ns $NS >/dev/null 2>&1 || kubectl create ns $NS

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
docker buildx build --platform "$PLATFORM" --provenance=false \
  -o "type=docker,dest=$tmp/kinbudget.tar" -t "$IMAGE" .
crane push --insecure "$tmp/kinbudget.tar" "$IMAGE"

# The chart makes the database password itself unless db.createSecret is false. Then it is made
# here, once, and left alone. The value goes through stdin, never the command line.
if ! kubectl -n $NS get secret "$RELEASE-db" >/dev/null 2>&1; then
  printf 'POSTGRES_PASSWORD=%s\n' "$(openssl rand -hex 24)" |
    kubectl -n $NS create secret generic "$RELEASE-db" --from-env-file=/dev/stdin
fi

helm upgrade --install "$RELEASE" deploy/helm/kinbudget -n $NS --reset-values \
  -f "$VALUES" --set app.image="$IMAGE" "$@"
# The tag may be unchanged, so restart to pull the new image.
kubectl -n $NS rollout restart "deploy/$RELEASE"
