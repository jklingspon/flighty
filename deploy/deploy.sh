#!/usr/bin/env bash
# For hosts with Docker but without the compose plugin.
# Host networking, since Docker's bridge has no outbound route on some hosts.
set -euo pipefail

USAGE="usage: deploy/deploy.sh <ssh-host> <bind-address>"
HOST="${1:?$USAGE}"
BIND="${2:?$USAGE}"
PORT=8787
REMOTE_DIR=flighty
SECRETS=container.env
TZ="${TZ:-America/Los_Angeles}"

copy_project() {
  rsync -az --delete \
    --exclude '.*' --exclude "$SECRETS" --exclude data --exclude docs \
    --exclude web/node_modules --exclude web/dist --exclude '**/__pycache__' \
    ./ "$HOST:$REMOTE_DIR/"
}

seed_data_once() {
  rsync -az --ignore-existing --exclude '*.sqlite-shm' --exclude '*.sqlite-wal' \
    data/ "$HOST:$REMOTE_DIR/data/"
}

build_image() {
  ssh "$HOST" "cd $REMOTE_DIR && docker build -q --network host -t flighty:latest ."
}

restart_container() {
  ssh "$HOST" "cd $REMOTE_DIR && touch $SECRETS && chmod 600 $SECRETS
    docker rm -f flighty 2>/dev/null; docker run -d --name flighty \
    --env-file $SECRETS \
    --restart unless-stopped --network host \
    -e FLIGHTY_HOST=$BIND -e FLIGHTY_PORT=$PORT -e TZ=$TZ \
    -v \$HOME/$REMOTE_DIR/data:/data flighty:latest"
}

main() {
  copy_project
  seed_data_once
  build_image
  restart_container
}

main "$@"
