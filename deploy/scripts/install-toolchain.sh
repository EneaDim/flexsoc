#!/usr/bin/env bash
# Build the native tools at the exact source revisions or archive digests in the lock.
set -euo pipefail

lock=${1:?native toolchain lock required}
prefix=${2:?installation prefix required}
group=${3:?tool group required}
jobs=${FLEXSOC_JOBS:-2}
source "$lock"
source "$(dirname "$lock")/runtime.lock"
export PATH="$prefix/bin:$PATH"
export CMAKE_PREFIX_PATH="$prefix"
export PKG_CONFIG_PATH="$prefix/lib/pkgconfig:$prefix/lib64/pkgconfig"
export LD_LIBRARY_PATH="$prefix/lib:$prefix/lib64"
mkdir -p "$prefix/bin" "$prefix/.flexsoc"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cd "$work"

# A source checkout must match the locked commit, including recursive submodules.
checkout() {
    local name=$1 repo=$2 ref=$3
    printf 'Checkout %s: %s @ %s\n' "$name" "$repo" "$ref"
    git init "$name"
    git -C "$name" remote add origin "$repo"
    git -C "$name" fetch --depth=1 origin "$ref"
    git -C "$name" checkout --detach FETCH_HEAD
    test "$(git -C "$name" rev-parse HEAD)" = "$ref"
    git -C "$name" submodule update --init --recursive
    printf '%s\n' "$ref" > "$prefix/.flexsoc/$name.ref"
}

# All downloaded tool archives are checked before extraction.
archive() {
    local url=$1 hash=$2 file=$3
    printf 'Download %s: %s\n' "$file" "$url"
    curl --fail --location --retry 3 "$url" -o "$file"
    printf '%s  %s\n' "$hash" "$file" | sha256sum --check --strict
}

cmake_install() {
    local src=$1
    shift
    cmake -S "$src" -B "$src/build-flexsoc" -G Ninja \
        -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$prefix" "$@"
    cmake --build "$src/build-flexsoc" --parallel "$jobs"
    cmake --install "$src/build-flexsoc" --strip
}

case "$group" in
    rtl)
        checkout slang "$SLANG_REPO" "$SLANG_REF"
        cmake_install slang -DSLANG_INCLUDE_TESTS=OFF -DSLANG_INCLUDE_TOOLS=ON
        rm -rf slang
        checkout verilator "$VERILATOR_REPO" "$VERILATOR_REF"
        (cd verilator; autoconf; ./configure --prefix="$prefix"; make -j"$jobs"; make install)
        rm -rf verilator
        archive "$VERIBLE_URL" "$VERIBLE_SHA256" verible.tar.gz
        mkdir verible
        tar -xzf verible.tar.gz -C verible --strip-components=1
        cp -a verible/bin/. "$prefix/bin/"
        archive "$IVERILOG_URL" "$IVERILOG_SHA256" iverilog.tar.gz
        mkdir iverilog
        tar -xzf iverilog.tar.gz -C iverilog --strip-components=1
        (cd iverilog; sh autoconf.sh; ./configure --prefix="$prefix"; make -j"$jobs"; make install)
        ;;
    formal)
        # Fail before the expensive Yosys build if the Python frontend or release pins are invalid.
        python3 -c 'import click, sqlite3'
        checkout sby "$SBY_REPO" "$SBY_REF"
        git -C sby fetch --depth=1 origin "refs/tags/v${SBY_VERSION}:refs/tags/v${SBY_VERSION}"
        test "$(git -C sby rev-parse "v${SBY_VERSION}^{commit}")" = "$SBY_REF"
        # Several Yosys compatibility tags can point to the same commit.
        # Set the verified release explicitly instead of trusting git describe's tag choice.
        make -C sby install PREFIX="$prefix" "YOSYS_RELEASE_VERSION=SBY v${SBY_VERSION}"
        test "$("$prefix/bin/sby" --version)" = "SBY v${SBY_VERSION}"
        checkout eqy "$EQY_REPO" "$EQY_REF"
        git -C eqy fetch --depth=1 origin "refs/tags/v${EQY_VERSION}:refs/tags/v${EQY_VERSION}"
        test "$(git -C eqy rev-parse "v${EQY_VERSION}^{commit}")" = "$EQY_REF"
        archive "$BOOST_URL" "$BOOST_SHA256" boost.tar.gz
        mkdir boost
        tar -xzf boost.tar.gz -C boost --strip-components=1
        checkout yosys "$YOSYS_REPO" "$YOSYS_REF"
        cmake_install yosys -DYOSYS_ENABLE_UNIT_TESTS=OFF -DBOOST_ROOT="$work/boost" -DBoost_INCLUDE_DIR="$work/boost"
        rm -rf yosys boost boost.tar.gz
        make -C eqy install PREFIX="$prefix" "YOSYS_RELEASE_VERSION=EQY v${EQY_VERSION}"
        test "$("$prefix/bin/eqy" --version)" = "EQY v${EQY_VERSION}"
        checkout bitwuzla "$BITWUZLA_REPO" "$BITWUZLA_REF"
        (cd bitwuzla; python3 configure.py release --prefix "$prefix" --no-testing --no-python; meson compile -C build -j "$jobs"; meson install -C build)
        rm -rf bitwuzla
        archive "$BOOLECTOR_URL" "$BOOLECTOR_SHA256" boolector.tar.gz
        mkdir boolector
        tar -xzf boolector.tar.gz -C boolector --strip-components=1
        (cd boolector; ./contrib/setup-lingeling.sh; ./contrib/setup-btor2tools.sh; ./configure.sh --prefix "$prefix"; cmake --build build --parallel "$jobs"; cmake --install build)
        # BTOR2Tools provides a simulator used by the formal witness pipeline.
        btorsim=$(find boolector -type f -name btorsim -executable -print -quit)
        test -n "$btorsim"
        install -m755 "$btorsim" "$prefix/bin/btorsim"
        ;;
    analysis)
        archive "$CUDD_DEPLOY_URL" "$CUDD_SHA256" cudd.tar.gz
        mkdir cudd
        tar -xzf cudd.tar.gz -C cudd --strip-components=1
        (cd cudd; autoreconf -fi; ./configure --prefix="$prefix"; make -j"$jobs"; make install)
        test "$OPENSTA_REF" = "$OPENSTA_ENGINEERING_REF"
        checkout opensta "$OPENSTA_DEPLOY_REPO" "$OPENSTA_DEPLOY_REF"
        grep -F "project(STA VERSION $OPENSTA_VERSION" opensta/CMakeLists.txt
        cmake_install opensta -DCUDD_DIR="$prefix/lib" -DUSE_TCL_READLINE=OFF -DCMAKE_INTERPROCEDURAL_OPTIMIZATION=OFF
        archive "$GTKWAVE_URL" "$GTKWAVE_SHA256" gtkwave.tar.gz
        mkdir gtkwave
        tar -xzf gtkwave.tar.gz -C gtkwave --strip-components=1
        (cd gtkwave; ./configure --prefix="$prefix" --enable-gtk3; make -j"$jobs"; make install)
        archive "$SURFER_URL" "$SURFER_SHA256" surfer.zip
        unzip -q surfer.zip -d surfer
        binary=$(find surfer -type f -name surfer -print -quit)
        test -n "$binary"
        install -m755 "$binary" "$prefix/bin/surfer"
        ;;
    sv2v)
        archive "$STACK_URL" "$STACK_SHA256" stack.tar.gz
        mkdir stack-bootstrap
        tar -xzf stack.tar.gz -C stack-bootstrap --strip-components=1
        stack_bin="$work/stack-bootstrap/stack"
        test "$("$stack_bin" --numeric-version)" = "$STACK_VERSION"
        checkout sv2v "$SV2V_REPO" "$SV2V_REF"
        # sv2v embeds the Git release tag at compile time. Check its peeled commit.
        git -C sv2v fetch --depth=1 origin "refs/tags/v${SV2V_VERSION}:refs/tags/v${SV2V_VERSION}"
        test "$(git -C sv2v rev-parse "v${SV2V_VERSION}^{commit}")" = "$SV2V_REF"
        (cd sv2v; "$stack_bin" --jobs "$jobs" install --local-bin-path "$prefix/bin")
        banner=$("$prefix/bin/sv2v" --version)
        printf '%s\n' "$banner"
        case "$banner" in
            "sv2v v${SV2V_VERSION}"|"sv2v ${SV2V_VERSION}") ;;
            *) printf 'Unexpected sv2v release identity: %s\n' "$banner" >&2; exit 1 ;;
        esac
        ;;
    *) echo "Unknown tool group: $group" >&2; exit 2 ;;
esac
