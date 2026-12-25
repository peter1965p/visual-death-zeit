#!/bin/sh
# Release bauen: sh scripts/release.sh 0.1.0 notizen.md
# Setzt voraus: VERSION steht schon in vdzeit/__init__.py und ist committet. Tests brauchen PyQt6.
set -eu
cd "$(dirname "$0")/.."
V="$1"; NOTIZEN="$2"
grep -qx "VERSION = \"$V\"" vdzeit/__init__.py || { echo "VERSION in vdzeit/__init__.py ist nicht $V" >&2; exit 1; }
[ -z "$(git status --porcelain --untracked-files=no)" ] || { echo "Arbeitsverzeichnis ist nicht sauber" >&2; exit 1; }
QT_QPA_PLATFORM=offscreen "${PYTHON:-python3}" -W ignore -m unittest discover -s tests
D=$(mktemp -d); trap 'rm -rf "$D"' EXIT
git archive --format=tar.gz --prefix=VisualDeathZeit/ -o "$D/VisualDeathZeit-Linux.tar.gz" HEAD vdzeit system install.sh visual-death-zeit.desktop README.md LICENSE
(cd "$D" && sha256sum VisualDeathZeit-Linux.tar.gz > SHA256SUMS.txt)
git tag "v$V"
git push -q origin HEAD "v$V"
gh release create "v$V" --title "Visual Death Zeit $V" --notes-file "$NOTIZEN" "$D/VisualDeathZeit-Linux.tar.gz" "$D/SHA256SUMS.txt"
sh "$HOME/Dev/visual-death/tools/versionen-veroeffentlichen.sh" || echo "Hinweis: Versionsliste nicht aktualisiert (sh ~/Dev/visual-death/tools/versionen-veroeffentlichen.sh nachholen)" >&2
