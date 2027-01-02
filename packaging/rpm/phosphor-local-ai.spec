# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
#
# RPM for Rocky Linux / RHEL 10 with GNOME (docs/PACKAGING.md). Listed in GNOME Software as
# "Phosphor Local AI"; the command is `phosphor`. Builds with no network from the vendored
# tarball:
#   make tarballs && make rpm            (or: rpmbuild -ta dist/phosphor-VERSION-vendored.tar)
# One package carries its own Python and Qt (docs/DECISIONS.md, "The RPM"), because PySide6,
# faster-whisper and Piper are not in BaseOS or AppStream, and nothing outside those may be required.

# Prebuilt official binaries inside: nothing to strip, split into debuginfo or rewrite.
%global debug_package %{nil}
%global _build_id_links none
%global __os_install_post %{nil}
# The bundled libraries are private: never offered to other packages, never asked of the system.
# What is really needed from the system is listed by hand below (docs/PACKAGING.md says how).
%global __provides_exclude_from ^%{_libdir}/%{name}/.*$
%global __requires_exclude_from ^%{_libdir}/%{name}/.*$
# A package carries the name of the computer that built it (rpm -qp --qf '%{BUILDHOST}').
# This one never names a real machine, wherever it is built.
%global _buildhost localhost
%global appid io.github.the_cate_tech.Phosphor
%global srcname phosphor

Name:           phosphor-local-ai
Version:        0.21.0
Release:        1%{?dist}
Summary:        Chat, talk and draw with offline AI
# Phosphor is GPL-3.0-or-later. The rest are the bundled parts (THIRD-PARTY.md); every licence text
# is in the package.
License:        GPL-3.0-or-later AND LGPL-3.0-only AND LGPL-3.0-or-later AND LGPL-2.1-or-later AND GPL-2.0-or-later AND GPL-3.0-or-later WITH GCC-exception-3.1 AND PSF-2.0 AND MIT AND MIT-0 AND BSD-3-Clause AND BSD-2-Clause AND 0BSD AND Apache-2.0 AND (Apache-2.0 OR BSD-3-Clause) AND MPL-2.0 AND Zlib AND OFL-1.1 AND CC0-1.0
URL:            https://github.com/The-Cate-Tech/phosphor
Source0:        %{url}/releases/download/v%{version}/%{srcname}-%{version}-vendored.tar

ExclusiveArch:  x86_64

BuildRequires:  python3
BuildRequires:  tar
BuildRequires:  gzip
BuildRequires:  desktop-file-utils
BuildRequires:  libappstream-glib
# the build's start-up test loads Qt, which needs these
BuildRequires:  mesa-libGL
BuildRequires:  mesa-libEGL
BuildRequires:  fontconfig
BuildRequires:  libxkbcommon
BuildRequires:  dbus-libs
# What the bundle loads from the system, by soname: every one is in BaseOS or AppStream
# (docs/PACKAGING.md says how this list is made and checked).
Requires:       ld-linux-x86-64.so.2()(64bit)
Requires:       libEGL.so.1()(64bit)
Requires:       libGL.so.1()(64bit)
Requires:       libX11-xcb.so.1()(64bit)
Requires:       libX11.so.6()(64bit)
Requires:       libbrotlicommon.so.1()(64bit)
Requires:       libbrotlidec.so.1()(64bit)
Requires:       libc.so.6()(64bit)
Requires:       libdbus-1.so.3()(64bit)
Requires:       libdl.so.2()(64bit)
Requires:       libfontconfig.so.1()(64bit)
Requires:       libfreetype.so.6()(64bit)
Requires:       libgcc_s.so.1()(64bit)
Requires:       libgio-2.0.so.0()(64bit)
Requires:       libglib-2.0.so.0()(64bit)
Requires:       libgobject-2.0.so.0()(64bit)
Requires:       libgssapi_krb5.so.2()(64bit)
Requires:       libgthread-2.0.so.0()(64bit)
Requires:       libm.so.6()(64bit)
Requires:       libmvec.so.1()(64bit)
Requires:       libpthread.so.0()(64bit)
Requires:       libresolv.so.2()(64bit)
Requires:       librt.so.1()(64bit)
Requires:       libstdc++.so.6()(64bit)
Requires:       libutil.so.1()(64bit)
Requires:       libwayland-client.so.0()(64bit)
Requires:       libwayland-cursor.so.0()(64bit)
Requires:       libwayland-egl.so.1()(64bit)
Requires:       libxcb-cursor.so.0()(64bit)
Requires:       libxcb-glx.so.0()(64bit)
Requires:       libxcb-icccm.so.4()(64bit)
Requires:       libxcb-image.so.0()(64bit)
Requires:       libxcb-keysyms.so.1()(64bit)
Requires:       libxcb-randr.so.0()(64bit)
Requires:       libxcb-render-util.so.0()(64bit)
Requires:       libxcb-render.so.0()(64bit)
Requires:       libxcb-shape.so.0()(64bit)
Requires:       libxcb-shm.so.0()(64bit)
Requires:       libxcb-sync.so.1()(64bit)
Requires:       libxcb-util.so.1()(64bit)
Requires:       libxcb-xfixes.so.0()(64bit)
Requires:       libxcb-xkb.so.1()(64bit)
Requires:       libxcb.so.1()(64bit)
Requires:       libxkbcommon-x11.so.0()(64bit)
Requires:       libxkbcommon.so.0()(64bit)
Requires:       libz.so.1()(64bit)
Requires:       libzstd.so.1()(64bit)
# Phosphor runs these itself: the microphone and speaker tools, and get-llama.sh's downloads.
Requires:       pipewire-utils
Requires:       bash
Requires:       curl
Requires:       tar
Requires:       gzip
Requires:       unzip
Requires:       hicolor-icon-theme
# llama.cpp, which get-llama.sh fetches on the first start, runs on these (OpenMP; Vulkan for
# AMD and Intel graphics)
Requires:       libgomp
Requires:       vulkan-loader
# Phosphor's own voice for reading answers aloud when the Kokoro or Piper voice isn't there
Requires:       espeak-ng
# Reads text out of PDFs you hand it; the feature says how to get it when it's missing.
Recommends:     poppler-utils

Provides:       bundled(python3) = 3.12.16
Provides:       bundled(qt6-qtbase) = 6.12.1
Provides:       bundled(python3dist(faster-whisper))
Provides:       bundled(python3dist(piper-tts))
Provides:       bundled(python3dist(ctranslate2))
Provides:       bundled(python3dist(onnxruntime))
Provides:       bundled(espeak-ng)
Provides:       bundled(ffmpeg)

%description
Phosphor lets you talk to an AI model, type to it, or have it draw pictures, all on your own
computer. "Local" means the AI itself runs here, on your processor and graphics card: your words,
your voice, your files and the answers never leave this machine, there is no account, and it keeps
working with the internet unplugged.

It suits anyone who wants an AI assistant without sending conversations to a company: writers and
students, small businesses with private data, people who would rather speak than type, storytellers
and role-players, and tinkerers who want to see how fast each model runs on their hardware.

Phosphor picks and downloads a free model that suits the computer and runs it with llama.cpp,
fetched on the first start and checked before it runs. Before web search and other online tools
are first used, Phosphor says what each one sends and asks whether to keep them on.
There is no telemetry.

%prep
%autosetup -n %{srcname}-%{version}

%build
scripts/build-bundle.sh "$PWD/bundle"

%install
mkdir -p %{buildroot}%{_libdir} %{buildroot}%{_bindir}
cp -a bundle %{buildroot}%{_libdir}/%{name}
ln -s ../%{_lib}/%{name}/bin/phosphor %{buildroot}%{_bindir}/phosphor
scripts/install-data.sh %{buildroot}%{_datadir}

%check
desktop-file-validate %{buildroot}%{_datadir}/applications/%{appid}.desktop
appstream-util validate-relax --nonet %{buildroot}%{_metainfodir}/%{appid}.metainfo.xml
%{buildroot}%{_libdir}/%{name}/bin/phosphor --version

%files
%license LICENSE THIRD-PARTY.md TRADEMARKS.md
%doc README.md CHANGELOG.md docs/PRIVACY.md docs/LICENSING.md docs/PACKAGING.md
%doc docs/INSTALL.md docs/USING.md docs/MODELS.md docs/PICTURES.md docs/CHARACTERS.md docs/WEB-TOOLS.md
%{_bindir}/phosphor
%{_libdir}/%{name}/
%{_datadir}/applications/%{appid}.desktop
%{_metainfodir}/%{appid}.metainfo.xml
%{_datadir}/icons/hicolor/*/apps/%{appid}.*
%{_mandir}/man1/phosphor.1*

%changelog
* Fri Jan 01 2027 Dennis Godowsky - 0.21.0-1
- The update check asks the software service (Software and Discover); a second package, for Fedora
- What Phosphor keeps survives a power cut; the model server is never asked through a proxy

* Wed Dec 30 2026 Dennis Godowsky - 0.20.0-1
- The model can use other Phosphor apps once linked; CH7 shows their guides; CH8 CAST

* Tue Dec 29 2026 Dennis Godowsky - 0.19.3-1
- Checked downloads: the engine against shipped checksums, the archive on every use

* Mon Dec 28 2026 Dennis Godowsky - 0.19.2-1
- ROCm on Rocky and RHEL 10: /gpu rocm, /llama install rocm, the gfx override

* Fri Dec 25 2026 Dennis Godowsky - 0.19.1-1
- The version button asks the Phosphor repository for a newer version and opens Software's Updates

* Thu Dec 24 2026 Dennis Godowsky - 0.19.0-1
- First RPM: Phosphor Local AI in the Phosphor repository, for GNOME Software and dnf
