# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
# What a COPR project (https://copr.fedorainfracloud.org) runs to make the source package
# for Fedora, when its build method is "make srpm":  make -f .copr/Makefile srpm outdir=DIR
# The source is this checkout at its version's tag, so the package is exactly a release.
SPEC := packaging/fedora/phosphor-local-ai.spec
VERSION := $(shell sed -n 's/^Version:[[:space:]]*//p' $(SPEC))
outdir ?= $(CURDIR)/dist

srpm:
	command -v git >/dev/null || dnf -y install git-core
	command -v rpmbuild >/dev/null || dnf -y install rpm-build
	mkdir -p $(outdir) build/copr
	git config --global --add safe.directory "$(CURDIR)" || true
	git archive --format=tar.gz --prefix=phosphor-$(VERSION)/ -o build/copr/phosphor-$(VERSION).tar.gz HEAD
	chmod 0644 build/copr/phosphor-$(VERSION).tar.gz  # whatever the builder's umask: rpmlint minds
	rpmbuild -bs $(SPEC) --define "_sourcedir $(CURDIR)/build/copr" --define "_srcrpmdir $(outdir)"

.PHONY: srpm
