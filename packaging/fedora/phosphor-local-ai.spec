# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
#
# Phosphor Local AI for Fedora, packaged Fedora's way (docs/PACKAGING.md, "The Fedora
# package"): the system's Python, Qt, llama.cpp and whisper.cpp, nothing carried that Fedora
# ships itself, and nothing downloaded that runs. The package for RHEL and Rocky Linux 10
# is another spec, packaging/rpm/: there Python and Qt have to be carried, because EL 10 has
# neither PySide6 nor a speech engine.
#
#   rpmbuild -ba packaging/fedora/phosphor-local-ai.spec     (Source0 from the release page)
#   make -f .copr/Makefile srpm outdir=DIR                   (what a COPR project runs)

# A package carries the name of the computer that built it (rpm -qp --qf '%{BUILDHOST}').
# This one never names a real machine, wherever it is built.
%global _buildhost localhost
%global appid io.github.the_cate_tech.Phosphor
%global srcname phosphor

# Fedora ships what it built itself, so by default this package fetches no programs: it
# runs Fedora's llama-server. `--with engine_downloads` builds one that may fetch llama.cpp
# and the picture engine as the other packages do (for a repository of your own, where
# NVIDIA cards would otherwise run on the processor: Fedora's llama.cpp has no CUDA).
%bcond engine_downloads 0

Name:           phosphor-local-ai
Version:        0.21.0
Release:        1%{?dist}
Summary:        Chat, talk and draw with offline AI

# Phosphor is GPL-3.0-or-later. OFL-1.1: the four fonts Fedora doesn't package (below).
License:        GPL-3.0-or-later AND OFL-1.1
URL:            https://github.com/The-Cate-Tech/phosphor
Source0:        %{url}/archive/v%{version}/%{srcname}-%{version}.tar.gz

BuildArch:      noarch

BuildRequires:  python3-devel
BuildRequires:  desktop-file-utils
BuildRequires:  libappstream-glib
# for the tests
BuildRequires:  python3dist(pytest)
BuildRequires:  python3dist(qrcode)

# Added by hand: what the Python metadata can't say.
# Speech to text: whisper.cpp stands in for faster-whisper, which Fedora doesn't have
Requires:       python3dist(pywhispercpp)
# The pairing code for a phone: qrcode stands in for segno
Requires:       python3dist(qrcode)
# The microphone and the speaker (pw-record, pw-play), and the stand-by voice
Requires:       pipewire-utils
Requires:       espeak-ng
Requires:       hicolor-icon-theme
# Fedora's own copies of three of the fonts /font offers
Requires:       rsms-inter-fonts
Requires:       ibm-plex-mono-fonts
Requires:       jetbrains-mono-fonts
# The engine: Fedora's llama.cpp. Weak, because Phosphor also talks to LM Studio, to
# another PC's Phosphor and to any OpenAI-style server, and llama-cpp is large (it brings
# AMD's ROCm libraries); without it Phosphor says how to install it.
Recommends:     llama-cpp
# Reads text out of PDFs; sound from a phone in other formats than WAV
Recommends:     poppler-utils
Suggests:       ffmpeg-free

# Fonts /font offers that Fedora has no package for, carried under the OFL
Provides:       bundled(font(vt323))
Provides:       bundled(font(sharetechmono))
Provides:       bundled(font(creepster))
Provides:       bundled(font(nosifer))

%description
Phosphor lets you talk to an AI model, type to it, or have it draw pictures,
all on your own computer. "Local" means the AI itself runs here, on your
processor and graphics card: your words, your voice, your files and the
answers never leave this machine, there is no account, and it keeps working
with the internet unplugged.

It suits anyone who wants an AI assistant without sending conversations to a
company: writers and students, small businesses with private data, people who
would rather speak than type, storytellers and role-players, and tinkerers who
want to see how fast each model runs on their hardware.

Phosphor picks and downloads a free model that suits the computer and runs it
with Fedora's llama.cpp. Before web search and other online tools are first
used, Phosphor says what each one sends and asks whether to keep them on.
There is no telemetry.

%prep
%autosetup -n %{srcname}-%{version}
# Not in Fedora, and Phosphor works without each (docs/PACKAGING.md): whisper.cpp stands in
# for faster-whisper, qrcode for segno, and model files are read without the gguf module.
sed -i -e '/^    "faster-whisper/d' -e '/^    "gguf/d' -e '/^    "segno/d' pyproject.toml

%generate_buildrequires
%pyproject_buildrequires

%build
%pyproject_wheel

%install
%pyproject_install
%pyproject_save_files -l %{srcname}
# Inter, IBM Plex Mono and JetBrains Mono are Fedora's (Requires above): Qt finds them by
# name. Their licence texts stay, with the notes /font shows.
rm %{buildroot}%{python3_sitelib}/%{srcname}/fontfiles/{Inter,IBMPlexMono,JetBrainsMono}-*.ttf
sed -i -E '/fontfiles\/(Inter|IBMPlexMono|JetBrainsMono)-[A-Za-z]+\.ttf$/d' %{pyproject_files}
# The menu entry, the store listing and the icons, the same in every package
scripts/install-data.sh %{buildroot}%{_datadir}
# How this copy was built, for the app (phosphor/howinstalled.py): where updates come
# from, and that programs come from Fedora, not from a download
%if %{with engine_downloads}
install -Dpm 0755 scripts/get-llama.sh %{buildroot}%{_datadir}/%{srcname}/get-llama.sh
install -Dpm 0644 scripts/pins.sh %{buildroot}%{_datadir}/%{srcname}/pins.sh
%endif
cat > %{buildroot}%{python3_sitelib}/%{srcname}/build.json <<EOF
{"package": "rpm", "flavour": "system", "for": "Fedora %{?fedora}%{!?fedora:Linux}",
 "engine_downloads": %{?with_engine_downloads:true}%{!?with_engine_downloads:false},
 "engine_package": "llama-cpp", "share": "%{_datadir}/%{srcname}"}
EOF

%check
desktop-file-validate %{buildroot}%{_datadir}/applications/%{appid}.desktop
appstream-util validate-relax --nonet %{buildroot}%{_metainfodir}/%{appid}.metainfo.xml
# The whole suite, on the source as unpacked (the installed copy is a distribution build,
# which the tests set up for themselves where they are about one). It needs no network and
# no display; tests that write model files skip themselves without the gguf module.
export QT_QPA_PLATFORM=offscreen PYTHONDONTWRITEBYTECODE=1
PYTHONPATH="$PWD" %{python3} -m pytest -q -p no:cacheprovider
# and the installed copy starts, and knows what it is (-P: not the source in this folder)
export PYTHONPATH=%{buildroot}%{python3_sitelib}
%{python3} -P -m phosphor --version
%{python3} -P -c "
from phosphor import howinstalled as h
assert h.system_build() and h.kind() == 'rpm' and not h.fetches_engines(), h.describe()
print(h.describe())"

%files -f %{pyproject_files}
%doc README.md CHANGELOG.md docs/PRIVACY.md docs/LICENSING.md docs/PACKAGING.md
%doc docs/INSTALL.md docs/USING.md docs/MODELS.md docs/PICTURES.md docs/CHARACTERS.md docs/WEB-TOOLS.md
%{_bindir}/phosphor
%{python3_sitelib}/%{srcname}/build.json
%if %{with engine_downloads}
%{_datadir}/%{srcname}/
%endif
%{_datadir}/applications/%{appid}.desktop
%{_metainfodir}/%{appid}.metainfo.xml
%{_datadir}/icons/hicolor/*/apps/%{appid}.*
%{_mandir}/man1/phosphor.1*

%changelog
* Fri Jan 01 2027 Dennis Godowsky <328848235+The-Cate-Tech@users.noreply.github.com> - 0.21.0-1
- First package for Fedora: the system's Python, Qt, llama.cpp and whisper.cpp
