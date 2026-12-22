#!/bin/bash
# Build the native libraries Pillow links against with a macOS 12.0 deployment target.
# Usage: build_pillow_deps.sh <install-prefix> [work-directory]
set -euo pipefail

PREFIX_IN=${1:?usage: build_pillow_deps.sh <install-prefix> [work-directory]}
mkdir -p "$PREFIX_IN"
PREFIX=$(cd "$PREFIX_IN" && pwd -P)
WORK=${2:-$(mktemp -d "${TMPDIR:-/tmp}/pillow-deps.XXXXXX")}
mkdir -p "$WORK"
cd "$WORK"

export MACOSX_DEPLOYMENT_TARGET=12.0
export CMAKE_OSX_DEPLOYMENT_TARGET=12.0
export CMAKE_OSX_ARCHITECTURES=x86_64
export CFLAGS="-O2 -arch x86_64 -mmacosx-version-min=12.0"
export CXXFLAGS="$CFLAGS"
export LDFLAGS="-arch x86_64 -mmacosx-version-min=12.0"
JOBS=$(sysctl -n hw.ncpu 2>/dev/null || echo 4)

fetch_extract() {
  local url=$1 dir=${2:-}
  local file=${url##*/}
  if [ ! -f "$file" ]; then
    echo "fetch $url"
    curl -fL --retry 3 --retry-delay 2 -o "$file" "$url"
  fi
  if [ -n "$dir" ] && [ -d "$dir" ]; then
    return 0
  fi
  tar -xzf "$file"
}

cmake_install() {
  local src=$1 build=$2
  shift 2
  cmake -S "$src" -B "$build" -G Ninja \
    -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_INSTALL_PREFIX="$PREFIX" \
    -DCMAKE_INSTALL_LIBDIR=lib \
    -DCMAKE_INSTALL_NAME_DIR="$PREFIX/lib" \
    -DCMAKE_OSX_DEPLOYMENT_TARGET=12.0 \
    -DCMAKE_OSX_ARCHITECTURES=x86_64 \
    -DCMAKE_PREFIX_PATH="$PREFIX" \
    "$@"
  cmake --build "$build" --parallel "$JOBS"
  cmake --build "$build" --target install
}

# zlib
fetch_extract https://github.com/madler/zlib/archive/refs/tags/v1.3.1.tar.gz zlib-1.3.1
( cd zlib-1.3.1 && CFLAGS="$CFLAGS" LDFLAGS="$LDFLAGS" ./configure --prefix="$PREFIX" --shared   && make -j"$JOBS" && make install )

# libjpeg-turbo
fetch_extract https://github.com/libjpeg-turbo/libjpeg-turbo/releases/download/3.1.2/libjpeg-turbo-3.1.2.tar.gz
cmake_install libjpeg-turbo-3.1.2 build-jpeg \
  -DENABLE_SHARED=ON -DENABLE_STATIC=OFF -DWITH_TURBOJPEG=OFF -DWITH_TOOLS=OFF -DWITH_TESTS=OFF -DWITH_12BIT=OFF

# libpng
fetch_extract https://github.com/pnggroup/libpng/archive/refs/tags/v1.6.50.tar.gz libpng-1.6.50
cmake_install libpng-1.6.50 build-png -DPNG_SHARED=ON -DPNG_STATIC=OFF -DPNG_TESTS=OFF -DZLIB_ROOT="$PREFIX"

# libwebp (and libwebpdemux/libwebpmux/libsharpyuv needed by Pillow)
fetch_extract https://storage.googleapis.com/downloads.webmproject.org/releases/webp/libwebp-1.6.0.tar.gz
cmake_install libwebp-1.6.0 build-webp \
  -DWEBP_BUILD_ANIM_UTILS=OFF -DWEBP_BUILD_CWEBP=OFF -DWEBP_BUILD_DWEBP=OFF -DWEBP_BUILD_GIF2WEBP=OFF \
  -DWEBP_BUILD_IMG2WEBP=OFF -DWEBP_BUILD_VWEBP=OFF -DWEBP_BUILD_WEBPINFO=OFF -DWEBP_BUILD_WEBPMUX=OFF \
  -DWEBP_BUILD_EXTRAS=OFF -DBUILD_SHARED_LIBS=ON

# Little CMS 2
fetch_extract https://github.com/mm2/Little-CMS/releases/download/lcms2.17/lcms2-2.17.tar.gz lcms2-2.17
( cd lcms2-2.17 && ./configure --prefix="$PREFIX" --enable-shared --disable-static CFLAGS="$CFLAGS" LDFLAGS="$LDFLAGS" \
  && make -j"$JOBS" && make install )

# FreeType (uses our zlib and libpng)
fetch_extract https://github.com/freetype/freetype/archive/refs/tags/VER-2-13-3.tar.gz freetype-VER-2-13-3
cmake_install freetype-VER-2-13-3 build-freetype \
  -DBUILD_SHARED_LIBS=ON -DFT_DISABLE_BROTLI=ON -DFT_DISABLE_HARFBUZZ=ON -DFT_DISABLE_BZIP2=ON \
  -DFT_REQUIRE_ZLIB=TRUE -DFT_REQUIRE_PNG=TRUE -DZLIB_ROOT="$PREFIX"

# libtiff (JPEG + zlib only; skip extra codecs so no foreign dylibs are pulled in)
fetch_extract https://download.osgeo.org/libtiff/tiff-4.7.0.tar.gz tiff-4.7.0
cmake_install tiff-4.7.0 build-tiff \
  -Dtiff-tools=OFF -Dtiff-tests=OFF -Dtiff-contrib=OFF -Dtiff-docs=OFF \
  -Djbig=OFF -Dlerc=OFF -Dlzma=OFF -Dzstd=OFF -Dwebp=OFF -Dlibdeflate=OFF -Djpeg=ON -Dzlib=ON \
  -DCMAKE_DISABLE_FIND_PACKAGE_WebP=TRUE -DCMAKE_DISABLE_FIND_PACKAGE_LZMA=TRUE \
  -DCMAKE_DISABLE_FIND_PACKAGE_ZSTD=TRUE -DCMAKE_DISABLE_FIND_PACKAGE_LibDeflate=TRUE \
  -DCMAKE_DISABLE_FIND_PACKAGE_LERC=TRUE -DCMAKE_DISABLE_FIND_PACKAGE_JBIG=TRUE

echo "Pillow dependencies installed in $PREFIX"