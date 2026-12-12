#!/usr/bin/env bash
# Build and resume content-addressed GHCR checkpoints with the real BuildKit.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
repository=${IMAGE_REPOSITORY:-ghcr.io/eneadim/flexsoc/flexsoc-1.0.0}
[[ "$repository" =~ ^ghcr\.io/[a-z0-9._/-]+/flexsoc-1\.0\.0$ ]]
jobs=${FLEXSOC_JOBS:-2}
source_url=${SOURCE_URL:-https://github.com/EneaDim/flexsoc}
label=org.flexsoc.checkpoint.identity
native=(rtl formal analysis sv2v)

# Distinguish an absent tag from registry/authentication/network errors.
registry_digest() {
    local ref=$1 result status
    if result=$(docker buildx imagetools inspect "$ref" --format '{{.Manifest.Digest}}' 2>&1); then
        [[ "$result" =~ ^sha256:[a-f0-9]{64}$ ]] || { echo "Invalid digest for $ref: $result" >&2; return 2; }
        printf '%s\n' "$result"
    else
        status=$?
        printf '%s\n' "$result" >&2
        if grep -Eiq 'manifest unknown|(^|: )[^ ]+ not found$|404 Not Found' <<< "$result"; then
            return 3
        fi
        echo "Registry lookup failed ($status): $ref" >&2
        return 2
    fi
}

key() {
    python3 deploy/scripts/checkpoint.py "$1" "${UBUNTU_IMAGE:?pinned Ubuntu image required}" "$jobs" "$source_url" "${@:2}"
}

checkpoint_tag() {
    printf '%s:checkpoint-%s-%s\n' "$repository" "$1" "$2"
}

# Validate metadata against the requested identity, then return an immutable ref.
resolve() {
    local stage=$1 identity tag digest ref config status
    shift
    identity=$(key "$stage" "$@") || return 2
    tag=$(checkpoint_tag "$stage" "$identity")
    digest=$(registry_digest "$tag") || { status=$?; return "$status"; }
    ref="$repository@$digest"
    config=$(docker buildx imagetools inspect "$ref" --format '{{json .Image}}') || return 2
    if ! jq -e --arg label "$label" --arg identity "$identity" \
        '.architecture == "amd64" and .os == "linux" and .config.Labels[$label] == $identity' \
        <<< "$config" >/dev/null; then
        echo "Invalid checkpoint identity/platform: $ref (expected $identity)" >&2
        return 2
    fi
    printf '%s\n' "$ref"
}

# Persist each completed target before its dependents are allowed to run.
build() {
    local stage=$1 identity tag target ref status cache expected group i deps_ref
    shift
    local -a parents=("$@") contexts=() extra=()
    identity=$(key "$stage" "${parents[@]}")
    tag=$(checkpoint_tag "$stage" "$identity")
    case "$stage" in
        rtl|formal|analysis|sv2v|openroad) target="$stage-checkpoint" ;;
        implementation-deps|runtime) target="$stage" ;;
        *) return 2 ;;
    esac
    # Reject unrelated digest inputs rather than silently accepting a different parent.
    case "$stage" in
        openroad)
            expected=$(resolve implementation-deps)
            test "$expected" = "${parents[0]}" || { echo 'OpenROAD dependency digest mismatch' >&2; return 2; } ;;
        runtime)
            i=0
            for group in "${native[@]}"; do
                expected=$(resolve "$group")
                test "$expected" = "${parents[i]}" || { echo "Parent digest mismatch: $group" >&2; return 2; }
                i=$((i + 1))
            done
            deps_ref=$(resolve implementation-deps)
            expected=$(resolve openroad "$deps_ref")
            test "$expected" = "${parents[i]}" || { echo 'OpenROAD parent digest mismatch' >&2; return 2; } ;;
    esac
    if ref=$(resolve "$stage" "${parents[@]}"); then
        if [[ "$stage" != runtime || "${FORCE_REBUILD:-false}" != true ]]; then
            echo "REUSE $stage: $ref" >&2
            printf '%s\n' "$ref"
            return
        fi
    else
        status=$?
        [[ "$status" == 3 ]] || return "$status"
    fi
    if [[ "$stage" == runtime && "${FORCE_REBUILD:-false}" == true ]]; then
        extra+=(--no-cache-filter runtime)
    fi
    case "$stage" in
        openroad) contexts+=(--build-context "implementation-deps=docker-image://${parents[0]}") ;;
        runtime)
            i=0
            for group in "${native[@]}" openroad; do
                contexts+=(--build-context "$group-checkpoint=docker-image://${parents[i]}")
                i=$((i + 1))
            done ;;
    esac
    cache="$repository:buildcache-$stage"
    echo "BUILD $stage: $tag" >&2
    docker buildx build --platform linux/amd64 --progress plain --push \
        --provenance=false --sbom=false --file deploy/dockerfile --target "$target" \
        --tag "$tag" --label "$label=$identity" \
        --build-arg "UBUNTU_IMAGE=$UBUNTU_IMAGE" --build-arg "FLEXSOC_JOBS=$jobs" \
        --build-arg "SOURCE_URL=$source_url" \
        --cache-from "type=registry,ref=$cache" \
        --cache-to "type=registry,ref=$cache,mode=max,ignore-error=true" \
        "${contexts[@]}" "${extra[@]}" . >&2
    ref=$(resolve "$stage" "${parents[@]}")
    echo "SAVED $stage: $ref" >&2
    printf '%s\n' "$ref"
}

# Verify pinned direct inputs before spending hours compiling. No fake or HEAD-only checks.
preflight() (
    local work group ref status deps_ref openroad_ref missing=false
    local -a refs=()
    source src/flexsoc/tasks/core/toolchain/toolchain.lock
    source deploy/runtime.lock
    work=$(mktemp -d)
    trap 'rm -rf -- "$work"' EXIT
    archive() {
        echo "Preflight download: $1" >&2
        curl --fail --location --retry 3 "$1" -o "$work/archive"
        printf '%s  %s\n' "$2" "$work/archive" | sha256sum --check --strict
        rm "$work/archive"
    }
    revision() {
        echo "Preflight revision: $1 @ $2" >&2
        git init -q "$work/revision"
        git -C "$work/revision" fetch -q --depth=1 --filter=blob:none "$1" "$2"
        test "$(git -C "$work/revision" rev-parse FETCH_HEAD)" = "$2"
        rm -rf "$work/revision"
    }
    df -h; free -h
    for group in "${native[@]}" implementation-deps; do
        if ref=$(resolve "$group"); then
            echo "Preflight REUSE $group: $ref"
            if [[ "$group" == implementation-deps ]]; then deps_ref=$ref; else refs+=("$ref"); fi
            continue
        else
            status=$?; [[ "$status" == 3 ]] || return "$status"
        fi
        missing=true
        case "$group" in
            rtl)
                archive "$VERIBLE_URL" "$VERIBLE_SHA256"
                archive "$IVERILOG_URL" "$IVERILOG_SHA256"
                revision "$SLANG_REPO" "$SLANG_REF"
                revision "$VERILATOR_REPO" "$VERILATOR_REF" ;;
            formal)
                archive "$BOOST_URL" "$BOOST_SHA256"
                archive "$BOOLECTOR_URL" "$BOOLECTOR_SHA256"
                revision "$YOSYS_REPO" "$YOSYS_REF"
                revision "$SBY_REPO" "$SBY_REF"
                revision "$EQY_REPO" "$EQY_REF"
                revision "$BITWUZLA_REPO" "$BITWUZLA_REF" ;;
            analysis)
                archive "$CUDD_DEPLOY_URL" "$CUDD_SHA256"
                archive "$GTKWAVE_URL" "$GTKWAVE_SHA256"
                archive "$SURFER_URL" "$SURFER_SHA256"
                test "$OPENSTA_REF" = "$OPENSTA_ENGINEERING_REF"
                revision "$OPENSTA_DEPLOY_REPO" "$OPENSTA_DEPLOY_REF" ;;
            sv2v)
                archive "$STACK_URL" "$STACK_SHA256"
                revision "$SV2V_REPO" "$SV2V_REF" ;;
            implementation-deps)
                revision "$ORFS_REPO" "$ORFS_REF_PREFIX"
                revision "$OPENROAD_REPO" "$OPENROAD_REF_PREFIX" ;;
        esac
    done
    if [[ -n "${deps_ref:-}" ]]; then
        if openroad_ref=$(resolve openroad "$deps_ref"); then
            refs+=("$openroad_ref")
        else
            status=$?; [[ "$status" == 3 ]] || return "$status"
            missing=true
        fi
    fi
    if [[ "$missing" == false && "${FORCE_REBUILD:-false}" != true ]]; then
        if ref=$(resolve runtime "${refs[@]}"); then
            echo "Preflight REUSE runtime: $ref"
            return
        else
            status=$?; [[ "$status" == 3 ]] || return "$status"
        fi
    fi
    echo "Preflight download: $KLAYOUT_URL" >&2
    curl --fail --location --retry 3 "$KLAYOUT_URL" -o "$work/klayout.deb"
    printf '%s  %s\n' "$KLAYOUT_MD5" "$work/klayout.deb" | md5sum --check --strict
)

case ${1:-} in
    base) digest=$(registry_digest ubuntu:24.04); printf 'ubuntu:24.04@%s\n' "$digest" ;;
    digest) registry_digest "${2:?image reference required}" ;;
    key) shift; key "$@" ;;
    resolve) shift; resolve "$@" ;;
    build) shift; build "$@" ;;
    preflight) preflight ;;
    *) echo 'Usage: build.sh {base|digest REF|key STAGE [PARENTS...]|resolve STAGE [PARENTS...]|build STAGE [PARENTS...]|preflight}' >&2; exit 2 ;;
esac
