#!/usr/bin/env bash
# Build the Javis Docker image from a clean export of the current commit, check it, and publish it to
# git.javisos.com as <VERSION> and latest.
#
#   tools/image/build.sh                  build, check, publish
#   NO_PUBLISH=1 tools/image/build.sh     build and check only
#
# Publishing needs JAVIS_PUSH_TOKEN (or JAVIS_PUSH_TOKEN_FILE), see tools/image/publish.py.
# Behind a TLS-inspecting HTTPS proxy (a Claude Code cloud session): set PROXY_CA to the proxy's CA bundle with
# HTTPS_PROXY set; the RUN steps then reach the network through it, and the image keeps no trace of it.
# The previous `latest` is pulled first and used as build cache, so unchanged layers keep their digests and a release
# that only changes Javis's own code publishes a few tens of MB.
set -euo pipefail

ROOT=$(git rev-parse --show-toplevel)
IMAGE=${JAVIS_IMAGE:-git.javisos.com/javis-os}
VERSION=$(tr -d ' \n\r' < "$ROOT/VERSION")
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
mkdir -p "$WORK/ctx" "$WORK/oci"
git -C "$ROOT" archive HEAD | tar -x -C "$WORK/ctx"

semver='^[0-9]+\.[0-9]+\.[0-9]+$'
CODEX=$(npm view @openai/codex@latest version)
CLAUDE=$(npm view @anthropic-ai/claude-code@latest version)
[[ $CODEX =~ $semver && $CLAUDE =~ $semver ]] || { echo "bad CLI versions: codex=$CODEX claude=$CLAUDE"; exit 1; }

DOCKERFILE="$WORK/ctx/Dockerfile"
EXTRA=()
if [ -n "${PROXY_CA:-}" ]; then
  : "${HTTPS_PROXY:?PROXY_CA needs HTTPS_PROXY}"
  python3 "$ROOT/tools/image/proxy_dockerfile.py" "$DOCKERFILE" "$WORK/Dockerfile.proxy"
  printf '%s' "$HTTPS_PROXY" > "$WORK/proxy.url"
  base=$(sed -n 's/^FROM \([^ ]*\)$/\1/p' "$DOCKERFILE" | tail -1)
  docker pull -q "$base" >/dev/null
  docker run --rm "$base" cat /etc/apt/sources.list.d/debian.sources | sed 's#URIs: http://#URIs: https://#' \
    > "$WORK/debian.sources"
  printf 'Dir::Etc::SourceParts "/run/proxy/sources/";\nDir::Etc::SourceList "/dev/null";\nAcquire::https::CAInfo "/run/proxy/ca.pem";\nAcquire::https::Proxy "%s";\n' \
    "$HTTPS_PROXY" > "$WORK/apt.conf"
  EXTRA=(--network host --secret "id=proxyurl,src=$WORK/proxy.url" --secret "id=proxyca,src=$PROXY_CA"
         --secret "id=aptconf,src=$WORK/apt.conf"
         --secret "id=aptsrc,src=$WORK/debian.sources")
  DOCKERFILE="$WORK/Dockerfile.proxy"
fi

docker pull -q "$IMAGE:latest" >/dev/null 2>&1 && CACHE=(--cache-from "$IMAGE:latest") || CACHE=()
echo "building $IMAGE:$VERSION (claude $CLAUDE, codex $CODEX)"
docker build "${EXTRA[@]}" "${CACHE[@]}" -f "$DOCKERFILE" \
  --build-arg BUILDKIT_INLINE_CACHE=1 \
  --build-arg "CODEX_CLI_VERSION=$CODEX" --build-arg "CLAUDE_CLI_VERSION=$CLAUDE" \
  --build-arg "JAVIS_IMAGE_SOURCE=$IMAGE" \
  -t "$IMAGE:$VERSION" "$WORK/ctx"

# The image must start and answer /health before it is published.
docker run --rm --entrypoint sh "$IMAGE:$VERSION" -c 'test "$(cat /app/VERSION)" = "'"$VERSION"'" && claude --version && codex --version'
cid=$(docker run -d -p 127.0.0.1::7777 "$IMAGE:$VERSION")
port=$(docker port "$cid" 7777/tcp | head -1 | sed 's/.*://')
ok=""
for _ in $(seq 1 60); do
  curl -fs "http://127.0.0.1:$port/health" >/dev/null 2>&1 && { ok=1; break; }
  sleep 2
done
docker rm -f "$cid" >/dev/null
[ -n "$ok" ] || { echo "the image did not answer /health"; exit 1; }
echo "health ok"

[ -n "${NO_PUBLISH:-}" ] && exit 0
docker save "$IMAGE:$VERSION" -o "$WORK/image.tar"
tar -xf "$WORK/image.tar" -C "$WORK/oci"
rm -f "$WORK/image.tar"
JAVIS_REGISTRY="https://${IMAGE%%/*}" JAVIS_IMAGE_REPO="${IMAGE#*/}" \
  python3 "$ROOT/tools/image/publish.py" "$WORK/oci" "$VERSION" latest
