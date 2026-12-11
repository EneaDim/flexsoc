#!/usr/bin/env bash
# Compute a deployment identity, validate a frozen digest, or write a new lock.
set -euo pipefail
root=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
cd "$root"

inputs_sha256() {
    sha256sum deploy/dockerfile deploy/dockerfile.dockerignore deploy/runtime.lock \
        deploy/scripts/install-toolchain.sh deploy/scripts/verify-toolchain.sh \
        deploy/scripts/image.sh deploy/scripts/build.sh deploy/scripts/checkpoint.py \
        .github/workflows/toolchain-image.yml \
        src/flexsoc/tasks/core/toolchain/toolchain.lock pyproject.toml uv.lock |
        sha256sum | cut -d' ' -f1
}

repository=${IMAGE_REPOSITORY:-ghcr.io/eneadim/flexsoc/flexsoc-1.0.0}
[[ "$repository" =~ ^ghcr\.io/[a-z0-9._/-]+/flexsoc-1\.0\.0$ ]]
identity=$(inputs_sha256)
case ${1:-} in
    inputs) printf '%s\n' "$identity" ;;
    tag) printf '%s:toolchain-%s\n' "$repository" "$identity" ;;
    resolve)
        mapfile -t lines < deploy/image.lock
        [[ ${#lines[@]} == 4 && ${lines[0]} == schema=1 && \
           ${lines[1]} == "inputs_sha256=$identity" && \
           ${lines[2]} == "repository=$repository" && \
           ${lines[3]} =~ ^digest=sha256:[a-f0-9]{64}$ ]] || {
            echo 'Image lock missing or stale; build and verify the image first.' >&2
            exit 2
        }
        printf '%s@%s\n' "$repository" "${lines[3]#digest=}"
        ;;
    freeze)
        digest=${2:?verified registry digest required}
        [[ "$digest" =~ ^sha256:[a-f0-9]{64}$ ]]
        # Atomic write; callers own the preceding build and verification.
        temp=$(mktemp deploy/.image-lock.XXXXXX)
        trap 'rm -f -- "$temp"' EXIT
        printf 'schema=1\ninputs_sha256=%s\nrepository=%s\ndigest=%s\n' \
            "$identity" "$repository" "$digest" > "$temp"
        mv "$temp" deploy/image.lock
        ;;
    *) echo 'Usage: image.sh {inputs|tag|resolve|freeze DIGEST}' >&2; exit 2 ;;
esac
