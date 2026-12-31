#!/bin/sh
set -e
cd "$(dirname "$0")"
rm -rf pkg
mkdir -p pkg/DEBIAN pkg/opt/vifsync pkg/usr/bin pkg/usr/share/applications
cp -r app/*.py app/lang pkg/opt/vifsync/
cp windows/vifsync.png pkg/opt/vifsync/
mkdir -p pkg/usr/share/doc/vifsync
cp LICENSE pkg/usr/share/doc/vifsync/copyright
mkdir -p pkg/usr/share/icons/hicolor/scalable/apps
cp vifsync.svg pkg/usr/share/icons/hicolor/scalable/apps/
printf '#!/bin/sh\nexec /usr/bin/python3 /opt/vifsync/main.py "$@"\n' > pkg/usr/bin/vifsync
cat > pkg/DEBIAN/control <<EOT
Package: vifsync
Version: 1.0.4
Architecture: all
Maintainer: Philippe LEVEQUE <ph.leveque@outlook.fr>
Depends: python3, python3-pyqt5, pkexec | policykit-1
Recommends: qtwayland5
Replaces: syncfichiers
Conflicts: syncfichiers
Section: utils
Priority: optional
Description: Synchronisation de dossiers
EOT
cat > pkg/usr/share/applications/vifsync.desktop <<EOT
[Desktop Entry]
Type=Application
Name=VifSync
Icon=vifsync
StartupWMClass=vifsync
Exec=vifsync
Terminal=false
Categories=Utility;
EOT
chmod -R u=rwX,go=rX pkg
chmod 755 pkg/usr/bin/vifsync
dpkg-deb --build --root-owner-group pkg vifsync_1.0.4_all.deb
rm -rf pkg
