# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
# phosphor-release uses deps, test, tarballs and appimage (and finds the RPM spec by itself).
# The rest is for doing it by hand. Rocky/RHEL 10 with GNOME is the target (docs/PACKAGING.md).
.PHONY: deps test tarballs dist appimage rpm icons clean
VERSION := $(shell sed -n 's/^__version__ = "\(.*\)"/\1/p' phosphor/__init__.py)

deps:
	bash build-aux/setup-build-deps.sh

.venv/ready: pyproject.toml
	python3 -m venv .venv
	.venv/bin/pip install -q -e ".[dev]"
	touch $@

test: .venv/ready
	QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q -p no:cacheprovider

tarballs dist:
	bash build-aux/make-dist.sh

appimage:
	bash scripts/build-appimage.sh dist

rpm:
	[ -f dist/phosphor-$(VERSION)-vendored.tar ] || bash build-aux/make-dist.sh
	rpmbuild -bb --define "_topdir $(CURDIR)/build/rpm" --define "_sourcedir $(CURDIR)/dist" packaging/rpm/phosphor-local-ai.spec
	cp build/rpm/RPMS/x86_64/*.rpm dist/

icons:
	QT_QPA_PLATFORM=offscreen .venv/bin/python scripts/render-icons.py

clean:
	rm -rf build dist vendor
