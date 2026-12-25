#!/bin/sh
# Installiert die Zeitmaschine systemweit (als root): Programm nach /usr/lib/visual-death-zeit, Starter, Rechteregeln, stündlicher Zeitplan.
#   sudo sh install.sh            installieren und Zeitplan einschalten
#   sudo sh install.sh --entfernen  wieder entfernen (Schnappschüsse unter /.zeitmaschine bleiben)
set -eu
[ "$(id -u)" -eq 0 ] || { echo "Bitte mit sudo starten." >&2; exit 1; }
HIER=$(cd "$(dirname "$0")" && pwd)
if [ "${1:-}" = "--entfernen" ]; then
  systemctl disable --now vd-zeit.timer 2>/dev/null || true
  rm -rf /usr/lib/visual-death-zeit /usr/bin/vd-zeit /usr/bin/vd-zeit-helfer /usr/bin/vd-zeit-sichern /usr/bin/visual-death-zeit \
         /usr/lib/systemd/system/vd-zeit.service /usr/lib/systemd/system/vd-zeit.timer \
         /usr/share/polkit-1/actions/eu.visualdeath.zeit.policy /usr/share/applications/visual-death-zeit.desktop \
         /usr/share/icons/hicolor/scalable/apps/visual-death-zeit.svg
  systemctl daemon-reload
  echo "Entfernt. Die Schnappschüsse unter /.zeitmaschine bleiben; löschen mit: btrfs subvolume delete /.zeitmaschine/*/*"
  exit 0
fi
mkdir -p /usr/lib/visual-death-zeit
rm -rf /usr/lib/visual-death-zeit/vdzeit
cp -r "$HIER/vdzeit" /usr/lib/visual-death-zeit/
find /usr/lib/visual-death-zeit -name __pycache__ -prune -exec rm -rf {} +
install -Dm755 "$HIER/system/vd-zeit" /usr/bin/visual-death-zeit
install -Dm755 "$HIER/system/vd-zeit-helfer" /usr/bin/vd-zeit-helfer
install -Dm755 "$HIER/system/vd-zeit-sichern" /usr/bin/vd-zeit-sichern
install -Dm644 "$HIER/system/vd-zeit.service" /usr/lib/systemd/system/vd-zeit.service
install -Dm644 "$HIER/system/vd-zeit.timer" /usr/lib/systemd/system/vd-zeit.timer
install -Dm644 "$HIER/system/eu.visualdeath.zeit.policy" /usr/share/polkit-1/actions/eu.visualdeath.zeit.policy
install -Dm644 "$HIER/visual-death-zeit.desktop" /usr/share/applications/visual-death-zeit.desktop
install -Dm644 "$HIER/vdzeit/assets/vdzeit.svg" /usr/share/icons/hicolor/scalable/apps/visual-death-zeit.svg
[ -e /etc/visual-death-zeit.conf ] || printf '# Visual Death Zeit – Einstellungen (Oberfläche: Einstellungen)\nquellen = home,system\nziel =\nstunden = 24\ntage = 14\nwochen = 8\nmonate = 12\n' > /etc/visual-death-zeit.conf
mkdir -p /.zeitmaschine && chmod 755 /.zeitmaschine
systemctl daemon-reload
systemctl enable --now vd-zeit.timer
gtk-update-icon-cache -q /usr/share/icons/hicolor 2>/dev/null || true
echo "Fertig. Zeitplan: stündlich (systemctl list-timers vd-zeit.timer). Starten: Visual Death Zeit im Menü oder 'visual-death-zeit'."
