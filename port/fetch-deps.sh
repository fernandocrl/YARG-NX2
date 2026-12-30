#!/bin/bash
# Gets what the build needs and this WSL lacks, into <work folder> only: no
# root, nothing installed in the system.   fetch-deps.sh <work folder>
#   devkitPro (pkg.devkitpro.org): Switch portlibs, with dkp-pacman
#   Debian (apt): bison, flex, m4, zstd, for Wine's headers and the packages
#   GitHub: Box64 and FFmpeg, at the revisions Autorun pins
set -euo pipefail
work="$(cd "$1" && pwd)"; D=/opt/devkitpro
portlibs=(freetype harfbuzz libpng libjpeg-turbo bzip2 libzstd curl mbedtls sdl2_ttf libexpat)
debs=(bison flex m4 libfl2 zstd)
mkdir -p "$work/debs" "$work/host" "$work/pkgs"

(cd "$work/debs" && apt-get download -qq "${debs[@]}")          # apt checks the signatures
for deb in "$work"/debs/*.deb; do dpkg -x "$deb" "$work/host"; done

dev="$work/devkitpro"                                           # /opt/devkitpro, plus the portlibs
mkdir -p "$dev/portlibs"
for name in "$D"/*; do n="$(basename "$name")"; [ "$n" = portlibs ] || ln -sfn "$name" "$dev/$n"; done
ln -sfn "$D/portlibs/switch2" "$dev/portlibs/switch2"
[ -d "$dev/portlibs/switch" ] || cp -a "$D/portlibs/switch" "$dev/portlibs/switch"
# devkitPro's own client gets the packages, with its signature and checksum
# checks. "unshare -r" gives it a root that exists only in its own process and
# can write only what this user can; the database it changes is a copy.
mkdir -p "$work/pkgs/db" "$work/pkgs/cache" "$work/pkgs/x"
cp -r "$D/pacman/var/lib/pacman/sync" "$D/pacman/var/lib/pacman/local" "$work/pkgs/db/"
unshare -r dkp-pacman -Swdd --noconfirm --dbpath "$work/pkgs/db" --cachedir "$work/pkgs/cache" \
  --logfile "$work/pkgs/log" "${portlibs[@]/#/switch-}"
for file in "$work"/pkgs/cache/*.pkg.tar.*; do
  case "$file" in
    *.sig) ;;
    *.zst) "$work/host/usr/bin/zstd" -dcq "$file" | tar -x -C "$work/pkgs/x" ;;
    *) tar -xf "$file" -C "$work/pkgs/x" ;;
  esac
done
cp -a "$work/pkgs/x/opt/devkitpro/portlibs/switch/." "$dev/portlibs/switch/"

sh "$work/autorun/horizon-wine/tools/bootstrap-box64-core.sh" & a=$!
sh "$work/autorun/horizon-wine/tools/bootstrap-wma.sh" & b=$!
wait $a; wait $b
echo "dependencies ready in $work"
