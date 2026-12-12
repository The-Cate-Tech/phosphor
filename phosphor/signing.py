# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Signing releases, on the maintainer's computer only (scripts/sign-release.sh runs this).

    python -m phosphor.signing new-key           make the release key (once)
    python -m phosphor.signing sign FILE VERSION write FILE.minisig

The private key lives in ~/.config/phosphor-release/, encrypted with a passphrase, and
never goes to GitHub: that's the point, since a stolen GitHub account must not be able to
sign. The signature and the public key are minisign's format, so `minisign -V` checks them
too. Lose the key and Phosphors already out there can't take signed updates any more (they
would need one manual download of a release with the new key), so keep a copy offline.
"""
from __future__ import annotations

import base64
import getpass
import json
import os
import sys
import time
from pathlib import Path

from .updater import ASSET, KEY_FILE, file_hash, parse_public_key, verify_signature

KEY_DIR = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") \
    / "phosphor-release"
SECRET = KEY_DIR / "release.key"


def public_key_text(key_id: bytes, pub: bytes) -> str:
    kid = key_id[::-1].hex().upper()  # minisign shows the id as a little-endian number
    return (f"untrusted comment: minisign public key {kid}\n"
            + base64.b64encode(b"Ed" + key_id + pub).decode() + "\n")


def new_key(passphrase: bytes, secret: Path = SECRET, public: Path = KEY_FILE) -> str:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    if secret.exists():
        raise SystemExit(f"{secret} already exists: there is a release key. Making another "
                         "would lock out every Phosphor that trusts the first one.")
    if len(passphrase) < 8:
        raise SystemExit("use a passphrase of 8 characters or more")
    sk = Ed25519PrivateKey.generate()
    key_id = os.urandom(8)
    pem = sk.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                           serialization.BestAvailableEncryption(passphrase))
    pub = sk.public_key().public_bytes(serialization.Encoding.Raw,
                                       serialization.PublicFormat.Raw)
    secret.parent.mkdir(parents=True, exist_ok=True)
    secret.parent.chmod(0o700)
    fd = os.open(secret, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump({"key_id": key_id.hex(), "pem": pem.decode()}, f)
    text = public_key_text(key_id, pub)
    public.write_text(text)
    return text


def _load_secret(passphrase: bytes, secret: Path):
    from cryptography.hazmat.primitives import serialization
    try:
        data = json.loads(secret.read_text())
    except OSError as exc:
        raise SystemExit(f"no release key at {secret}: scripts/sign-release.sh --new-key "
                         "makes one") from exc
    try:
        sk = serialization.load_pem_private_key(data["pem"].encode(), passphrase)
    except (ValueError, TypeError) as exc:
        raise SystemExit("wrong passphrase") from exc
    return bytes.fromhex(data["key_id"]), sk


def sign(path: Path, version: str, passphrase: bytes, secret: Path = SECRET,
         public: Path = KEY_FILE, when: int | None = None) -> Path:
    """Write PATH.minisig, then check it the way Phosphor will, against public."""
    key_id, sk = _load_secret(passphrase, secret)
    sig = sk.sign(file_hash(path))
    trusted = f"timestamp:{when or int(time.time())}\tfile:{ASSET}\tversion:{version}"
    glob = sk.sign(sig + trusted.encode())
    out = path.with_name(path.name + ".minisig")
    out.write_text(f"untrusted comment: signature from the Phosphor release key\n"
                   f"{base64.b64encode(b'ED' + key_id + sig).decode()}\n"
                   f"trusted comment: {trusted}\n"
                   f"{base64.b64encode(glob).decode()}\n")
    verify_signature(path, out.read_text(), parse_public_key(public.read_text()))
    return out


def main(argv: list[str]) -> int:
    if argv[:1] == ["new-key"]:
        p1 = getpass.getpass("Passphrase for the new release key: ").encode()
        p2 = getpass.getpass("Again: ").encode()
        if p1 != p2:
            raise SystemExit("the two passphrases differ; nothing was made")
        print(new_key(p1), end="")
        print(f"Private key: {SECRET} (encrypted; back it up offline)")
        print(f"Public key:  {KEY_FILE}")
        return 0
    if len(argv) == 3 and argv[0] == "sign":
        # PHOSPHOR_RELEASE_PASSPHRASE: for the tests only; typing it keeps it out of
        # the shell's history and the environment
        pw = (os.environ.get("PHOSPHOR_RELEASE_PASSPHRASE")
              or getpass.getpass("Release key passphrase: ")).encode()
        print(sign(Path(argv[1]), argv[2], pw))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
