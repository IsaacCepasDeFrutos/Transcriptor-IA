#!/usr/bin/env python3
"""Create Linux tarball, Debian/RPM packages and an Arch PKGBUILD."""

import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]
APP_DIR = ROOT / "dist" / "TranscriptorIA"
OUT_DIR = ROOT / "dist"
VERSION = "1.0.0"
ARCH = "x86_64"
LAUNCHER = ROOT / "packaging" / "linux" / "transcriptor-ia"
DESKTOP = ROOT / "packaging" / "linux" / "transcriptor-ia.desktop"


def require_tool(name):
    if not shutil.which(name):
        raise SystemExit(f"No está disponible la herramienta requerida: {name}")


def make_tarball(target):
    with tarfile.open(target, "w:gz") as archive:
        archive.add(APP_DIR, arcname="TranscriptorIA")


def write_arch_recipe(tarball, target):
    digest = hashlib.sha256(tarball.read_bytes()).hexdigest()
    target.write_text(
        f"""pkgname=transcriptor-ia-bin
pkgver={VERSION}
pkgrel=1
pkgdesc='Local audio and video transcription application'
arch=('x86_64')
url='https://github.com/IsaacCepasDeFrutos/Transcriptor-IA'
license=('custom')
depends=('glibc' 'gcc-libs')
source=("TranscriptorIA-linux-{ARCH}.tar.gz")
sha256sums=('{digest}')

package() {{
  install -d "$pkgdir/opt/transcriptor-ia"
  cp -a "$srcdir/TranscriptorIA/." "$pkgdir/opt/transcriptor-ia/"
  install -Dm755 "$srcdir/transcriptor-ia" "$pkgdir/usr/bin/transcriptor-ia"
  install -Dm644 "$srcdir/transcriptor-ia.desktop" \\
    "$pkgdir/usr/share/applications/transcriptor-ia.desktop"
  install -Dm644 "$srcdir/TranscriptorIA/THIRD_PARTY_NOTICES.md" \\
    "$pkgdir/usr/share/licenses/transcriptor-ia/THIRD_PARTY_NOTICES.md"
  install -Dm644 "$srcdir/TranscriptorIA/FFmpeg-LICENSE.txt" \\
    "$pkgdir/usr/share/licenses/transcriptor-ia/FFmpeg-LICENSE.txt"
}}
""",
        encoding="utf-8",
    )


def build_deb(tarball):
    require_tool("dpkg-deb")
    with tempfile.TemporaryDirectory(prefix="transcriptor-deb-") as temp:
        root = Path(temp)
        app_target = root / "opt" / "transcriptor-ia"
        shutil.copytree(APP_DIR, app_target)
        (root / "usr" / "bin").mkdir(parents=True)
        shutil.copy2(LAUNCHER, root / "usr" / "bin" / "transcriptor-ia")
        (root / "usr" / "share" / "applications").mkdir(parents=True)
        shutil.copy2(DESKTOP, root / "usr" / "share" / "applications" / DESKTOP.name)
        control = root / "DEBIAN"
        control.mkdir()
        (control / "control").write_text(
            f"""Package: transcriptor-ia
Version: {VERSION}
Section: sound
Priority: optional
Architecture: amd64
Maintainer: Transcriptor IA
Description: Local audio and video transcription application
 Runs the bundled local backend and Angular web interface.
""",
            encoding="utf-8",
        )
        os.chmod(root / "usr" / "bin" / "transcriptor-ia", 0o755)
        target = OUT_DIR / f"transcriptor-ia_{VERSION}_amd64.deb"
        subprocess.run(["dpkg-deb", "--build", "--root-owner-group", str(root), str(target)], check=True)


def build_rpm(tarball):
    require_tool("rpmbuild")
    with tempfile.TemporaryDirectory(prefix="transcriptor-rpm-") as temp:
        top = Path(temp) / "rpmbuild"
        for directory in ("BUILD", "BUILDROOT", "RPMS", "SOURCES", "SPECS", "SRPMS"):
            (top / directory).mkdir(parents=True)
        shutil.copy2(tarball, top / "SOURCES" / tarball.name)
        shutil.copy2(LAUNCHER, top / "SOURCES" / "transcriptor-ia")
        shutil.copy2(DESKTOP, top / "SOURCES" / "transcriptor-ia.desktop")
        spec = top / "SPECS" / "transcriptor-ia.spec"
        spec.write_text(
            f"""Name: transcriptor-ia
Version: {VERSION}
Release: 1
Summary: Local audio and video transcription application
License: Unspecified
Source0: {tarball.name}
Source1: transcriptor-ia
Source2: transcriptor-ia.desktop
BuildArch: x86_64

%description
Runs the bundled local backend and Angular web interface.

%prep
%setup -q -c -T
tar -xzf %{{SOURCE0}}

%install
install -d %{{buildroot}}/opt/transcriptor-ia
cp -a TranscriptorIA/. %{{buildroot}}/opt/transcriptor-ia/
install -Dm755 %{{SOURCE1}} %{{buildroot}}/usr/bin/transcriptor-ia
install -Dm644 %{{SOURCE2}} %{{buildroot}}/usr/share/applications/transcriptor-ia.desktop

%files
/opt/transcriptor-ia
/usr/bin/transcriptor-ia
/usr/share/applications/transcriptor-ia.desktop
""",
            encoding="utf-8",
        )
        subprocess.run(
            [
                "rpmbuild", "-bb", str(spec),
                "--define", f"_topdir {top}",
            ],
            check=True,
        )
        rpm_files = list((top / "RPMS").rglob("*.rpm"))
        if len(rpm_files) != 1:
            raise RuntimeError(f"Se esperaba un RPM y se encontraron: {rpm_files}")
        shutil.copy2(rpm_files[0], OUT_DIR / f"transcriptor-ia-{VERSION}-1.x86_64.rpm")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    if not APP_DIR.is_dir() or not (APP_DIR / "TranscriptorIA").is_file():
        raise SystemExit("Falta dist/TranscriptorIA. Ejecuta primero packaging/build_native.py.")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    tarball = OUT_DIR / f"TranscriptorIA-linux-{ARCH}.tar.gz"
    make_tarball(tarball)
    build_deb(tarball)
    build_rpm(tarball)

    recipe_dir = OUT_DIR / "arch"
    recipe_dir.mkdir(exist_ok=True)
    write_arch_recipe(tarball, recipe_dir / "PKGBUILD")
    shutil.copy2(tarball, recipe_dir / tarball.name)
    shutil.copy2(LAUNCHER, recipe_dir / LAUNCHER.name)
    shutil.copy2(DESKTOP, recipe_dir / DESKTOP.name)


if __name__ == "__main__":
    main()
