#!/usr/bin/env bash
# Install local renderer tooling from pinned upstream releases. Linux x86-64 only.
set -euo pipefail
cd "$(dirname "$0")"
module="$PWD"
toolchain="$module/.toolchain"
mkdir -p "$toolchain"
exec 9>"$toolchain/setup.lock"
flock 9
if [[ "$(uname -s)-$(uname -m)" != Linux-x86_64 ]]; then
    echo 'This research environment pins Linux x86-64 binaries.' >&2
    exit 1
fi
stage=$(mktemp -d "$toolchain/install.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
archive() {
    local name=$1 url=$2 checksum=$3 target="$toolchain/$1"
    if [[ ! -f "$target" ]]; then
        curl --proto '=https' --fail --location --silent --show-error --retry 2 "$url" -o "$stage/$name"
        printf '%s  %s\n' "$checksum" "$stage/$name" | sha256sum --check --status
        mv "$stage/$name" "$target"
    fi
    printf '%s  %s\n' "$checksum" "$target" | sha256sum --check
}

node_version=26.15.0
node_file="node-v$node_version-linux-x64.tar.xz"
archive "$node_file" "https://nodejs.org/dist/v$node_version/$node_file" \
    8cca2e7a67e8e7d21ba7929638b18c5ad1c77a3229c1105b687dd1522b7c3fc6
if [[ ! -x "$toolchain/node/bin/node" ]]; then
    mkdir "$stage/node"
    tar --extract --file "$toolchain/$node_file" --directory "$stage/node" --strip-components=1
    mv -T "$stage/node" "$toolchain/node"
fi
export PATH="$toolchain/node/bin:/usr/bin:/bin"
[[ "$(node --version)" == "v$node_version" ]]
export npm_config_cache="$toolchain/npm-cache"
export npm_config_update_notifier=false
npm ci --ignore-scripts --no-audit --no-fund

# Chrome for Testing publishes one Linux x64 archive for this Playwright revision.
chrome_version=160.0.8195.19
pw_revision=1259
metadata=$(node -e 'const row=require("./node_modules/playwright-core/browsers.json").browsers.find(b=>b.name==="chromium-headless-shell"); console.log(row.revision+" "+row.browserVersion)')
[[ "$metadata" == "$pw_revision $chrome_version" ]]
archive "chrome-$chrome_version.zip" \
    "https://storage.googleapis.com/chrome-for-testing-public/$chrome_version/linux64/chrome-headless-shell-linux64.zip" \
    0809928b7d89fff5fbb0f135afd93b950be8d4260631eda83f9ab7bda23e5e2b
browser_dir="browsers/chromium_headless_shell-$pw_revision/chrome-headless-shell-linux64"
if [[ ! -x "$toolchain/$browser_dir/chrome-headless-shell" ]]; then
    mkdir -p "$toolchain/$(dirname "$browser_dir")"
    python3 -m zipfile -e "$toolchain/chrome-$chrome_version.zip" "$stage"
    chmod 0755 "$stage/chrome-headless-shell-linux64/chrome-headless-shell"
    mv -T "$stage/chrome-headless-shell-linux64" "$toolchain/$browser_dir"
fi
ln -sfn "$browser_dir/chrome-headless-shell" "$toolchain/chromium"
"$toolchain/chromium" --version
node_modules/.bin/vite --version
