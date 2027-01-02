#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
#
# Publishes the Fedora package of Phosphor Local AI in COPR (https://copr.fedorainfracloud.org),
# Fedora's build service for packages that aren't in Fedora itself.
#
# COPR fetches a release tag of this repository from GitHub, makes the source package with
# .copr/Makefile, builds it on its own machines for each Fedora release of the project, signs
# it and serves it as a repository for dnf, GNOME Software and KDE Discover. Nothing is built
# on this computer, and nothing leaves it but the request.
#
#   scripts/publish-fedora.sh            the newest release tag
#   scripts/publish-fedora.sh v0.21.1    that tag
#
# Needed once, and only the maintainer can do it:
#   1. a Fedora account:   https://accounts.fedoraproject.org
#   2. the COPR command:   sudo dnf install copr-cli     (on RHEL and Rocky it comes from EPEL)
#   3. the account's COPR token. The script asks for it the first time and says where it is.
#
# PHOSPHOR_COPR_PROJECT=name uses another project than "phosphor", for trying things out.
set -euo pipefail

PROJECT="${PHOSPHOR_COPR_PROJECT:-phosphor}"
PACKAGE=phosphor-local-ai
REPO=https://github.com/The-Cate-Tech/phosphor.git
SPEC=packaging/fedora/phosphor-local-ai.spec
FIRST=v0.21.0                 # the first release with a Fedora package
# The Fedora releases a new project is made for. Fedora 44 isn't one: it has no piper-tts 1.3
# or newer, which the package needs. COPR adds each later Fedora by itself when it branches.
CHROOTS=(fedora-45-x86_64 fedora-rawhide-x86_64)
TOKEN_PAGE=https://copr.fedorainfracloud.org/api/
CONFIG="$HOME/.config/copr"
PY="${PHOSPHOR_COPR_PYTHON:-/usr/bin/python3}"     # the Python that copr-cli's own library is in

die() { printf '\nSTOPPED: %s\n' "$*" >&2; exit 1; }

ask_for_token() {
    [ -t 0 ] || die "there is no COPR token in ~/.config/copr yet. Run this in a terminal: it asks for it."
    cat <<EOF

COPR needs a token that says this computer may ask for builds as you. Once:
  1. Sign in at $TOKEN_PAGE with your Fedora account.
  2. The page shows a few lines that begin with [copr-cli]. Copy all of them.
  3. Paste them here, press Enter, then Ctrl+D.

EOF
    if command -v xdg-open >/dev/null && [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; then
        xdg-open "$TOKEN_PAGE" >/dev/null 2>&1 || true
    fi
    local pasted
    pasted="$(cat)"
    case "$pasted" in
        *"[copr-cli]"*token*) ;;
        *) die "that wasn't it: the lines begin with [copr-cli], and one of them starts with token. Nothing was saved." ;;
    esac
    mkdir -p "$(dirname "$CONFIG")"
    ( umask 077; printf '%s\n' "$pasted" > "$CONFIG" )
    echo "Saved as ~/.config/copr, readable by you only."
}

who_am_i() {  # prints the Fedora name COPR knows this token by; fails when COPR refuses the token
    local answer
    answer="$("$PY" - 2>/dev/null <<'ASK' || true
try:
    from copr.v3 import Client
except Exception:
    print("SKIP")
else:
    try:
        print("OK " + (Client.create_from_config_file().base_proxy.auth_check().get("name") or ""))
    except Exception as err:
        print("NO " + " ".join(str(err).split())[:200])
ASK
)"
    case "$answer" in
        "OK "?*) printf '%s\n' "${answer#OK }" ;;
        NO*) answer="${answer#NO}"; printf 'COPR says: %s\n' "${answer# }" >&2; return 1 ;;
        *) copr-cli whoami ;;       # the library isn't where that Python looks: the name in the file
    esac
}

published() {  # NAME : the version-release of the newest build of ours that succeeded there, or nothing
    "$PY" - "$1" "$PROJECT" "$PACKAGE" 2>/dev/null <<'ASK' || true
import sys
try:
    from copr.v3 import Client
    package = Client.create_from_config_file().package_proxy.get(*sys.argv[1:4], with_latest_succeeded_build=True)
    print(package["builds"]["latest_succeeded"]["source_package"]["version"] or "")
except Exception:
    pass
ASK
}

how_to_install() {
    cat <<EOF
On a Fedora computer:
    sudo dnf copr enable $1/$PROJECT
    sudo dnf install $PACKAGE
The project's page: https://copr.fedorainfracloud.org/coprs/$1/$PROJECT/
EOF
}

command -v copr-cli >/dev/null || die "copr-cli isn't installed:  sudo dnf install copr-cli   (on RHEL and Rocky it comes from EPEL)"
[ -s "$CONFIG" ] || ask_for_token
me="$(who_am_i)" || die "COPR didn't accept the token in ~/.config/copr. Tokens run out after a while: delete that file and run this again, and it asks for a new one."
[ -n "$me" ] || die "there is no username line in ~/.config/copr. Delete that file and run this again."

TAG="${1:-}"
if [ -z "$TAG" ]; then
    TAG="$(git ls-remote --tags --refs --sort=-v:refname "$REPO" 'v[0-9]*' | head -1 | sed 's|.*refs/tags/||')" || true
    [ -n "$TAG" ] || die "couldn't read the newest release tag from GitHub."
else
    git ls-remote --exit-code --tags --refs "$REPO" "refs/tags/$TAG" >/dev/null 2>&1 || die "there is no tag $TAG on GitHub."
fi
[ "$(printf '%s\n' "$FIRST" "$TAG" | sort -V | head -1)" = "$FIRST" ] \
    || die "$TAG is older than $FIRST, the first release with a Fedora package."
VERSION="${TAG#v}"
echo "Fedora account: $me   project: $me/$PROJECT   release: $TAG"

have="$(published "$me")"
case "$have" in
    "$VERSION"-*)
        printf '\nPhosphor Local AI %s is published there already (build %s). Nothing to do.\n' "$VERSION" "$have"
        how_to_install "$me"
        exit 0 ;;
esac

projects="$(copr-cli list "$me" 2>/dev/null)" || die "couldn't ask COPR for your projects. Is this computer online?"
if grep -qx "Name: $PROJECT" <<<"$projects"; then
    echo "The project is there already."
else
    chroots=()
    for c in "${CHROOTS[@]}"; do chroots+=(--chroot "$c"); done
    copr-cli create "$PROJECT" "${chroots[@]}" --appstream on --follow-fedora-branching on \
        --description "Phosphor apps for Fedora, each built from its own release tag.

**Phosphor Local AI**: chat, talk and draw with AI models that run on your own computer. It uses Fedora's own Python, Qt, llama.cpp and whisper.cpp, and carries no programs of its own.

Source, documents and issues: https://github.com/The-Cate-Tech/phosphor (GPL-3.0-or-later). Written with AI assistance; AI-POLICY.md in the repository says how." \
        --instructions "sudo dnf copr enable $me/$PROJECT
sudo dnf install $PACKAGE

The package for RHEL and Rocky Linux 10 is a different one, in the Phosphor repository: https://the-cate-tech.github.io/phosphor-packages" \
        || die "COPR didn't make the project (its own words are above)."
    echo "Project made for: ${CHROOTS[*]}"
fi

cat <<EOF

Asking COPR to build $PACKAGE $VERSION from the tag $TAG.
It prints a link to follow, and this waits until COPR has finished: a quarter of an hour or
more, depending on how busy it is. Ctrl+C stops the waiting, not the build.

EOF
copr-cli buildscm "$PROJECT" --clone-url "$REPO" --commit "$TAG" --spec "$SPEC" --type git --method make_srpm \
    || die "the build didn't succeed. The link above leads to COPR's own log. A failed build publishes nothing."

printf '\nPublished: Phosphor Local AI %s for Fedora.\n' "$VERSION"
how_to_install "$me"
cat <<EOF

Not done by this script: docs/INSTALL.md still says the Fedora package isn't in a repository.
It needs the two lines above, with your Fedora name ($me) in them.
EOF
