#!/usr/bin/env bash
set -euo pipefail

VERSION=7.0.2
SHA256=8646515b638a3ad303e23af6a3587734447cb8fc0a0c064ecdb8e95c4fd8b389
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TEMP_BASE="${RUNNER_TEMP:-${TMPDIR:-/tmp}}"
if command -v cygpath >/dev/null 2>&1; then
    TEMP_BASE="$(cygpath -u "$TEMP_BASE")"
fi
mkdir -p "$TEMP_BASE"
BUILD_DIR="$(mktemp -d "$TEMP_BASE/transcriptor-ffmpeg-$VERSION.XXXXXX")"
SOURCE_ARCHIVE="$BUILD_DIR/ffmpeg-$VERSION.tar.xz"

curl --fail --location --silent --show-error \
    "https://ffmpeg.org/releases/ffmpeg-$VERSION.tar.xz" \
    --output "$SOURCE_ARCHIVE"
if [[ "$(uname -s)" == Darwin ]]; then
    echo "$SHA256  $SOURCE_ARCHIVE" | shasum -a 256 -c -
else
    echo "$SHA256  $SOURCE_ARCHIVE" | sha256sum --check --status
fi
tar -xJf "$SOURCE_ARCHIVE" -C "$BUILD_DIR"

CONFIGURE_ARGS=(
    --prefix="$BUILD_DIR/install"
    --disable-gpl
    --disable-version3
    --disable-nonfree
    --disable-network
    --disable-autodetect
    --disable-x86asm
    --disable-doc
    --disable-debug
    --disable-ffplay
    --enable-static
    --disable-shared
)

if [[ "$(uname -s)" == MINGW* ]]; then
    CONFIGURE_ARGS+=(
        --target-os=mingw32
        --arch=x86_64
        --enable-cross-compile
        --cross-prefix=x86_64-w64-mingw32-
        # MSYS2 exposes these binutils without the target-triple prefix.
        --ar=ar
        --ranlib=ranlib
        --strip=strip
        --extra-ldflags=-static
    )
fi

cd "$BUILD_DIR/ffmpeg-$VERSION"
./configure "${CONFIGURE_ARGS[@]}"
make -j2

STAGING="$ROOT/packaging/staging"
mkdir -p "$STAGING/ffmpeg"
if [[ "$(uname -s)" == MINGW* ]]; then
    cp ffmpeg.exe "$STAGING/ffmpeg/ffmpeg.exe"
    cp ffprobe.exe "$STAGING/ffmpeg/ffprobe.exe"
else
    cp ffmpeg "$STAGING/ffmpeg/ffmpeg"
    cp ffprobe "$STAGING/ffmpeg/ffprobe"
    chmod 755 "$STAGING/ffmpeg/ffmpeg" "$STAGING/ffmpeg/ffprobe"
fi
cp "$SOURCE_ARCHIVE" "$STAGING/ffmpeg-$VERSION.tar.xz"
cp COPYING.LGPLv2.1 "$STAGING/FFmpeg-LICENSE.txt"
