#!/usr/bin/env bash
# Recette isolée : aucune utilisation de la base de développement ou de production.
set -euo pipefail

cd "$(git rev-parse --show-toplevel)"
if [[ -n "$(git status --porcelain --untracked-files=normal)" ]]; then
    echo "La recette exige un arbre Git propre pour que les preuves correspondent au SHA." >&2
    exit 2
fi
docker info >/dev/null
sha="$(git rev-parse HEAD)"
ident="kp-recette-${sha:0:12}-$$"
image="$ident:app"
reseau="$ident"
db="$ident-db"
logs="$(mktemp -d "${TMPDIR:-/tmp}/$ident.XXXXXX")"
net_cree=0
db_creee=0

nettoyer() {
    if [[ "$db_creee" == 1 ]]; then docker rm -f -v "$db" >/dev/null 2>&1 || true; fi
    if [[ "$net_cree" == 1 ]]; then docker network rm "$reseau" >/dev/null 2>&1 || true; fi
    echo "Preuves de recette : $logs"
}
trap nettoyer EXIT

printf 'SHA=%s\nUTC=%s\n' "$sha" "$(date -u +%FT%TZ)" | tee "$logs/contexte.txt"
docker version >> "$logs/contexte.txt"

docker build --build-arg "KAZERN_VERSION=$sha" -t "$image" . 2>&1 | tee "$logs/build.log"
docker image inspect "$image" --format '{{.Id}}' >> "$logs/contexte.txt"
docker network create "$reseau" >/dev/null
net_cree=1
docker run -d --name "$db" --network "$reseau" --network-alias db \
    -e POSTGRES_USER=kazern -e POSTGRES_PASSWORD=kazern -e POSTGRES_DB=kazern \
    postgres:16-alpine >/dev/null
db_creee=1
pret=0
for _ in $(seq 1 60); do
    if docker exec "$db" pg_isready -U kazern -d kazern >/dev/null 2>&1; then pret=1; break; fi
    sleep 1
done
if [[ "$pret" != 1 ]]; then
    docker logs "$db" > "$logs/postgresql.log" 2>&1
    exit 1
fi
docker exec "$db" postgres --version >> "$logs/contexte.txt"

# L'image de production a déjà compilé les CSS ; les dépendances de test sont
# installées dans un conteneur jetable à partir du même arbre source.
set +e
docker run --rm --user 0 --entrypoint bash --network "$reseau" \
    -e DJANGO_DEBUG=1 -e DJANGO_SECRET_KEY=recette-uniquement \
    -e DATABASE_URL=postgres://kazern:kazern@db:5432/kazern \
    -v "$logs:/recette" "$image" -c '
    set -uo pipefail
    if ! pip install -r requirements/dev.txt > /recette/installation.log 2>&1; then
        cat /recette/installation.log
        exit 1
    fi
    python --version
    pip freeze > /recette/versions-python.txt
    resultat=0
    verifier() {
        nom="$1"; shift
        if "$@" > "/recette/$nom.log" 2>&1; then
            printf "%s : OK\n" "$nom"
        else
            printf "%s : ECHEC\n" "$nom"
            resultat=1
        fi
        cat "/recette/$nom.log"
    }
    verifier lint ruff check .
    verifier format ruff format --check .
    verifier migrations python manage.py makemigrations --check --dry-run
    verifier application_migrations python manage.py migrate --noinput
    secret="$(python -c "import secrets; print(secrets.token_urlsafe(64))")"
    verifier deploiement env DJANGO_DEBUG=0 DJANGO_ALLOWED_HOSTS=kazern.example.fr DJANGO_SECRET_KEY="$secret" python manage.py check --deploy --fail-level WARNING
    verifier tests pytest --cov=kazern --cov-report=term-missing --cov-report=xml:/recette/couverture.xml --junitxml=/recette/tests.xml
    verifier audit_python pip-audit
    exit "$resultat"
' 2>&1 | tee "$logs/controles.log"
statut_python=${PIPESTATUS[0]}
docker run --rm --entrypoint sh -v "$PWD:/source:ro" node:22-alpine -c '
    mkdir -p /tmp/audit && cd /tmp/audit
    cp /source/package.json /source/package-lock.json .
    node --version && npm --version
    npm audit --audit-level=high
' 2>&1 | tee "$logs/audit-npm.log"
statut_npm=${PIPESTATUS[0]}
set -e
printf 'Controles Python/Django : %s\nAudit npm : %s\n' "$statut_python" "$statut_npm" | tee "$logs/resultats.txt"
if [[ "$statut_python" != 0 || "$statut_npm" != 0 ]]; then
    exit 1
fi
echo "Campagne technique réussie (ne vaut pas recette métier)."
