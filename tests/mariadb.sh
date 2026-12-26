#!/bin/sh
# Dieselbe Testreihe gegen MariaDB statt SQLite: startet einen eigenen MariaDB-Container (nur 127.0.0.1, Daten im
# Arbeitsspeicher), laesst tests/test_api.py mit DB=mariadb laufen und raeumt den Container wieder weg.
#
#   tests/mariadb.sh [Argumente fuer test_api.py]
#
#   MARIADB_IMAGE   Image der Datenbank (Standard mariadb:11.4)
#   PHP_IMAGE       Image mit PHP, pdo_mysql und python3 - nur noetig, wenn dem PHP dieses Rechners pdo_mysql fehlt
#                   (Ubuntu: sudo apt install php-mysql)
set -eu

cd "$(dirname "$0")/.."
name="api4webtrees-mariadb-$$"
pass="test-$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')"

trap 'docker rm -f "$name" >/dev/null 2>&1 || true' EXIT INT TERM
docker run -d --name "$name" --tmpfs /var/lib/mysql -p 127.0.0.1::3306 \
    -e MARIADB_ROOT_PASSWORD="$pass" "${MARIADB_IMAGE:-mariadb:11.4}" >/dev/null
port=$(docker port "$name" 3306/tcp | sed 's/.*://')

i=0
until docker exec "$name" healthcheck.sh --connect --innodb_initialized >/dev/null 2>&1; do
    i=$((i + 1))
    [ "$i" -lt 60 ] || { echo "MariaDB startet nicht:" >&2; docker logs "$name" 2>&1 | tail -20 >&2; exit 1; }
    sleep 1
done

export DB=mariadb DB_HOST=127.0.0.1 DB_PORT="$port" DB_USER=root DB_PASS="$pass" DB_NAME=webtrees_test
if php -m 2>/dev/null | grep -qx pdo_mysql; then
    python3 -W ignore tests/test_api.py "$@"
elif [ -n "${PHP_IMAGE:-}" ]; then
    docker run --rm --network host --user "$(id -u):$(id -g)" -e HOME=/tmp -v "$PWD":"$PWD" -w "$PWD" \
        -e DB -e DB_HOST -e DB_PORT -e DB_USER -e DB_PASS -e DB_NAME -e WEBTREES -e WEBTREES_ZIP \
        --entrypoint python3 "$PHP_IMAGE" -W ignore tests/test_api.py "$@"
else
    echo "PHP ohne pdo_mysql: sudo apt install php-mysql, oder PHP_IMAGE=<Image mit PHP, pdo_mysql, python3> setzen." >&2
    exit 1
fi
