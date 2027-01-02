#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
# Publish the version in phosphor/__init__.py: tag it with its CHANGELOG.md entry and push
# the tag. GitHub then builds the AppImage from that tag and makes the Release
# (.github/workflows/appimage.yml); watch it under the repository's Actions tab. When the
# build is done, scripts/sign-release.sh signs it (it waits, and asks for the passphrase).
#
#   scripts/tag-release.sh          run from your copy of the repository, on main
#   scripts/tag-release.sh --anyway the same, without waiting for GitHub's checks
#
# It refuses when there's no CHANGELOG entry for the version, when the tag exists, when
# you have uncommitted changes, or when your main isn't exactly GitHub's main. Since
# 0.21.0 also when a commit since the last release names an AI tool as its author
# (AI-POLICY.md: a person answers for a release; a cloud workspace that had lost its git
# identity once published another app's commit as "Claude"), and when GitHub's checks
# haven't passed on the commit: four times while 0.21.0 was made, a test failed only on
# GitHub's machines. When the checks can't be read (no gh, not signed in), it says so
# and goes on. And it refuses when git has no name and address of its own to sign the tag
# with, or one that is this computer's: a tag says who made it, in public, for good.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
ANYWAY=0
[ "${1:-}" = "--anyway" ] && ANYWAY=1
VERSION="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' phosphor/__init__.py)"
TAG="v$VERSION"
die() { echo "tag-release: $*" >&2; exit 1; }
[ -z "$(git status --porcelain)" ] || die "you have uncommitted changes; commit or stash them first"
git fetch -q origin main --tags
[ "$(git rev-parse HEAD)" = "$(git rev-parse origin/main)" ] \
    || die "your copy isn't GitHub's main: git pull --ff-only origin main"
git rev-parse -q --verify "refs/tags/$TAG" >/dev/null && die "$TAG already exists"
notes="$(python3 scripts/release_notes.py "$VERSION")" || die "no CHANGELOG.md entry for $VERSION"

# who wrote what is about to be released
last="$(git describe --tags --abbrev=0 --match 'v[0-9]*' 2>/dev/null || true)"
since=("HEAD")
[ -n "$last" ] && since=("$last..HEAD")
tools='claude|anthropic|chatgpt|openai|codex|copilot|gemini|cursor|\[bot\]'
bad="$(git log --format='%an <%ae>' "${since[@]}" | sort -u | grep -Ei "$tools|^phosphor <" || true)"
[ -z "$bad" ] || die "a commit since ${last:-the start} names a tool as its author, not a person:
$bad
The author of a release is whoever answers for it (AI-POLICY.md). Nothing was tagged."
if git log --format='%B' "${since[@]}" | grep -Eiq "^co-authored-by:.*($tools)"; then
    die "a commit since ${last:-the start} has Co-Authored-By: for an AI tool; the suite uses Assisted-by: (AI-POLICY.md). Nothing was tagged."
fi

# who the tag will say made it. Left to itself git signs a tag as ACCOUNT@COMPUTER, which put
# a computer's network name into fourteen old tags (docs/DECISIONS.md, "No computer's own name")
tagger_name="$(git config user.name || true)"
tagger_mail="$(git config user.email || true)"
this_pc="$(hostname 2>/dev/null | tr 'A-Z' 'a-z' || true)"
mail_host="$(printf '%s' "${tagger_mail##*@}" | tr 'A-Z' 'a-z')"
local_mail=0
case "$mail_host" in
    ""|*.lan|*.local|*.localdomain|*.internal|*.home|*.home.arpa|*.ts.net|localhost) local_mail=1 ;;
    *.*) ;;
    *) local_mail=1 ;;
esac
[ -n "$this_pc" ] && { [ "$mail_host" = "$this_pc" ] || [ "$mail_host" = "${this_pc%%.*}" ]; } && local_mail=1
if [ -z "$tagger_name" ] || [ -z "$tagger_mail" ] || [ "$local_mail" = 1 ]; then
    die "git would sign this tag with a name made from this account and this computer, and a tag is public for good. Give git a name and an address that aren't the computer's, then run this again:
  git config --global user.name \"YOUR NAME\"
  git config --global user.email \"ID+LOGIN@users.noreply.github.com\"
(GitHub shows that address under Settings, Emails.) Nothing was tagged."
fi

# GitHub's checks on this very commit
if [ "$ANYWAY" = 1 ]; then
    echo "tag-release: not waiting for GitHub's checks (--anyway)."
elif ! command -v gh >/dev/null 2>&1; then
    echo "tag-release: gh isn't installed, so GitHub's checks weren't read. Going on."
else
    state="$(gh run list --workflow check.yml --commit "$(git rev-parse HEAD)" --limit 1 \
        --json status,conclusion -q '.[0] | "\(.status) \(.conclusion)"' 2>/dev/null || true)"
    case "$state" in
        "completed success") echo "GitHub's checks passed on this commit." ;;
        "") echo "tag-release: GitHub's checks for this commit couldn't be read (is gh signed in?). Going on." ;;
        "null null") die "GitHub has no check run for this commit yet. Try again in a minute; scripts/tag-release.sh --anyway doesn't wait." ;;
        completed*) die "GitHub's checks did not pass on this commit (${state#completed }). Look at the Actions tab; scripts/tag-release.sh --anyway tags it all the same." ;;
        *) die "GitHub's checks are still running on this commit (${state%% *}). Try again in a few minutes; scripts/tag-release.sh --anyway doesn't wait." ;;
    esac
fi
printf '%s\n' "$notes" | sed '1s/\*\*//g' | git tag -a "$TAG" -F -
git push origin "$TAG"
echo "Pushed $TAG. GitHub is building it: https://github.com/The-Cate-Tech/phosphor/actions"
# then sign what GitHub builds, here, with the key that never goes there (0.18.13)
if [ -f "${XDG_CONFIG_HOME:-$HOME/.config}/phosphor-release/release.key" ]; then
    exec scripts/sign-release.sh "$VERSION"
elif [ -s phosphor/release.pub ]; then
    echo "This release must be signed, and the release key isn't on this computer: run"
    echo "scripts/sign-release.sh $VERSION where the key is."
else
    echo "Not signed: there's no release key yet (scripts/sign-release.sh --new-key makes one)."
fi
