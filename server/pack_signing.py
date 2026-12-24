"""Signed store packs (E3a): which Ed25519 keys Javis trusts, and whether a downloaded pack carries their signature.

What is signed
--------------
The publisher signs ONE line of ASCII text, built from the pack the store entry describes:

    javis-pack:v1:<pack id>:<version>:<sha256 of the zip, 64 lowercase hex characters>

UTF-8 bytes of that line, no trailing newline. Ed25519 (RFC 8032, pure Ed25519, no prehash). Binding the id and the
version, not only the hash, means a signature cannot be replayed for another pack or another version: the zip of
pack A 1.0 signed for A cannot be offered as pack B, nor as A 2.0. The line is unambiguous: a pack id never holds
`:` (`packs._ID_RE`), and the hash is a fixed 64 characters at the end, so whatever sits between them is the version.

Where the signature lives
-------------------------
In the store index, next to the hash it covers:

    "download": {"url": "dist/x-1.0.0.zip", "sha256": "<hex>", "size": 1234,
                 "sig": "<base64 of the 64-byte signature>", "key_id": "<name of the key>"}

Trusted keys
------------
`BUILTIN_KEYS` below (empty today: the license server, CL5, will publish the store's key and a release fills it in),
plus `JAVIS_PACK_KEYS` from the environment, for tests and for people who run their own store:

    JAVIS_PACK_KEYS="store-2027=<base64 raw 32-byte public key>, mine=<base64 ...>"

Entries are `key_id=base64`, separated by commas, semicolons or white space; a key from the environment with the same
id as a built-in one replaces it. A malformed entry is skipped (and logged), never trusted.

Paid packs (2026-12-24)
-----------------------
`PAID_KEYS` is a second, separate list: the key the Javis cloud signs paid packs with (a public key). It is used ONLY
for a pack installed from a paid entry (an index entry with `paid`, or the built-in catalog of `paid_packs.py`) or
downloaded from the Javis cloud (`paid_packs.API_ORIGIN`): `paid_keys()` and `check_paid()`. Such a pack must carry a
valid signature by one of these keys (or a `JAVIS_PACK_KEYS` key, for tests) or it is refused, missing signature
included. `trusted_keys()` and `enforced()` never read `PAID_KEYS`, so free Store packs behave exactly as before:
unsigned ones still install while `BUILTIN_KEYS` is empty.

Policy (`check_download`, `check_local`)
----------------------------------------
- No trusted key at all (today): nothing changes. The sha256 check against the store stays the gate and the screens
  show nothing new. Every function here returns state "off".
- At least one trusted key: a pack from the store (the dashboard passed the store's fingerprint, or the pack id or
  download address is one the store lists) must carry a valid signature by a trusted key over its own id, its own
  version and the hash of the bytes downloaded, or it is refused at install and at update.
- A pack from a link the store does not list, or a zip the owner uploads by hand, is never refused for lacking a
  signature: it installs as "unverified", and the consent screen says so above the install button.

Verification uses `cryptography` (already a dependency for the login vault). Without it every check fails closed
while keys are configured.
"""
from __future__ import annotations

import base64
import binascii
import os
import re
import sys

import localefmt

FORMAT_PREFIX = "javis-pack:v1"
ENV_KEYS = "JAVIS_PACK_KEYS"

# key_id -> base64 of a raw 32-byte Ed25519 public key. Empty until the license server (CL5) publishes the store key.
BUILTIN_KEYS: dict = {}

# key_id -> base64 public key, trusted for paid packs only (see "Paid packs" above). Never read by enforced().
PAID_KEYS: dict = {"store-2026-12": "NkB4Cxzz9DOB/aEXM/HmwcXJPW9ask+4S7NgPLei5y0="}

_KEY_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_SHA_RE = re.compile(r"^[0-9a-f]{64}$")
MAX_SIG = 200

OFF, VERIFIED, UNVERIFIED, REFUSED = "off", "verified", "unverified", "refused"
_WARNED: set = set()


def signed_message(pack_id: str, version: str, sha256: str) -> bytes:
    """The exact bytes a publisher signs for this pack, version and zip hash."""
    return f"{FORMAT_PREFIX}:{pack_id}:{version}:{str(sha256 or '').lower()}".encode("utf-8")


def _b64(text: str) -> bytes:
    s = re.sub(r"\s+", "", str(text or "")).replace("-", "+").replace("_", "/")
    return base64.b64decode(s + "=" * (-len(s) % 4), validate=True)


def _parse_keys(raw: str, source: str) -> dict:
    out = {}
    for part in re.split(r"[,;\s]+", str(raw or "").strip()):
        if not part:
            continue
        kid, _, b64 = part.partition("=")
        try:
            key = _b64(b64)
        except (binascii.Error, ValueError):
            key = b""
        if not _KEY_ID_RE.match(kid) or len(key) != 32:
            if (source, part) not in _WARNED:      # keys are read on every check: say it once per entry
                _WARNED.add((source, part))
                print(f"[pack signing] skipped a malformed key in {source}: {kid[:64]!r}", file=sys.stderr)
            continue
        out[kid] = key
    return out


def trusted_keys() -> dict:
    """{key_id: 32 raw public key bytes}: the built-in keys, then `JAVIS_PACK_KEYS` (read live, so tests can set it)."""
    keys = _parse_keys(" ".join(f"{k}={v}" for k, v in BUILTIN_KEYS.items()), "BUILTIN_KEYS")
    keys.update(_parse_keys(os.getenv(ENV_KEYS, ""), ENV_KEYS))
    return keys


def enforced() -> bool:
    """True when at least one trusted key exists, so store packs must be signed."""
    return bool(trusted_keys())


def paid_keys() -> dict:
    """{key_id: key bytes} a paid pack may be signed with: `PAID_KEYS`, then `JAVIS_PACK_KEYS` (tests)."""
    keys = _parse_keys(" ".join(f"{k}={v}" for k, v in PAID_KEYS.items()), "PAID_KEYS")
    keys.update(_parse_keys(os.getenv(ENV_KEYS, ""), ENV_KEYS))
    return keys


def verify(pack_id: str, version: str, sha256: str, sig: str, key_id: str, keys: dict = None) -> str:
    """"" when `sig` is a valid signature by trusted key `key_id` over this pack, else a reason code."""
    keys = trusted_keys() if keys is None else keys
    if not sig or not key_id:
        return "no_signature"
    if key_id not in keys:
        return "unknown_key"
    if not _SHA_RE.match(str(sha256 or "").lower()):
        return "bad_signature"
    try:
        raw = _b64(str(sig)[:MAX_SIG])
    except (binascii.Error, ValueError):
        return "bad_signature"
    if len(raw) != 64:
        return "bad_signature"
    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    except Exception:  # noqa: BLE001 - no library: fail closed while keys are configured
        return "no_crypto"
    try:
        Ed25519PublicKey.from_public_bytes(keys[key_id]).verify(raw, signed_message(pack_id, version, sha256))
    except InvalidSignature:
        return "bad_signature"
    except Exception:  # noqa: BLE001
        return "bad_signature"
    return ""


def _entry_sig(entry: dict) -> tuple:
    dl = (entry or {}).get("download") or {}
    return str(dl.get("sig") or ""), str(dl.get("key_id") or "")


def _verdict_for(entry: dict, inspected: dict, keys: dict) -> dict:
    pid, version, sha = str(inspected.get("id") or ""), str(inspected.get("version") or ""), \
        str(inspected.get("sha256") or "").lower()
    if str((entry.get("download") or {}).get("sha256") or "").lower() != sha:
        return {"state": REFUSED, "reason": "other_file"}
    if str(entry.get("version") or "") != version:
        return {"state": REFUSED, "reason": "other_version"}
    sig, kid = _entry_sig(entry)
    why = verify(pid, version, sha, sig, kid, keys)
    if why:
        return {"state": REFUSED, "reason": why}
    return {"state": VERIFIED, "key_id": kid}


def check_download(inspected: dict, url: str, entries, from_store: bool, alternates=()) -> dict:
    """Verdict for a pack downloaded from an address (`/packs/install-url`), after it was inspected.

    `inspected`: the `pack_install.soi` result (id, version, sha256 of the bytes). `entries`: the cleaned store index
    (`packs_store`). `from_store`: the dashboard sent the store's fingerprint, i.e. it installs a store card.
    Returns {"state": off | verified | unverified | refused, "reason"?, "key_id"?}."""
    keys = trusted_keys()
    if not keys:
        return {"state": OFF}
    entries = [e for e in (entries or []) if isinstance(e, dict)]
    pid = str(inspected.get("id") or "")
    by_id = next((e for e in entries if e.get("id") == pid), None)
    urls = {str(url or "")} | {str(a) for a in alternates or ()}
    by_url = next((e for e in entries if str((e.get("download") or {}).get("url") or "") in urls), None)
    if by_id is None and by_url is None:
        return {"state": REFUSED, "reason": "not_listed"} if from_store else {"state": UNVERIFIED}
    if by_url is not None and by_url is not by_id:
        return {"state": REFUSED, "reason": "other_pack"}
    return _verdict_for(by_id, inspected, keys)


def check_paid(inspected: dict, entry, url: str = "", entries=()) -> dict:
    """Verdict for a paid pack (`/packs/install-url`): `entry` is the paid entry it was installed from (index or
    built-in), None when there is none. Always checked, whatever `enforced()` says, and only against `paid_keys()`.
    A download address that another catalog entry lists for a different pack is refused, as in check_download."""
    if not isinstance(entry, dict):
        return {"state": REFUSED, "reason": "not_listed"}
    pid = str(inspected.get("id") or "")
    u = str(url or "")
    if u and any(isinstance(e, dict) and e.get("id") != pid and str((e.get("download") or {}).get("url") or "") == u
                 for e in entries or ()):
        return {"state": REFUSED, "reason": "other_pack"}
    if str(entry.get("id") or "") != pid:
        return {"state": REFUSED, "reason": "other_pack"}
    return _verdict_for(entry, inspected, paid_keys())


def check_local(inspected: dict, entries) -> dict:
    """Verdict for a zip the owner uploaded by hand: verified when it is exactly a signed store release, otherwise
    unverified (never refused here; the consent screen says it is unverified)."""
    keys = trusted_keys()
    if not keys:
        return {"state": OFF}
    pid = str(inspected.get("id") or "")
    entry = next((e for e in entries or [] if isinstance(e, dict) and e.get("id") == pid), None)
    if entry is not None:
        v = _verdict_for(entry, inspected, keys)
        if v["state"] == VERIFIED:
            return v
    return {"state": UNVERIFIED}


def refusal_text(reason: str) -> str:
    """The message shown when a store pack is refused for its signature."""
    why = {
        "no_signature": localefmt.chu("kho không kèm chữ ký cho gói này", "the store lists no signature for it"),
        "unknown_key": localefmt.chu("gói được ký bằng một khoá Javis không tin", "it was signed with a key this Javis does not trust"),
        "bad_signature": localefmt.chu("chữ ký không khớp với tệp", "the signature does not match the file"),
        "other_file": localefmt.chu("tệp tải về không phải tệp kho đã ký", "the downloaded file is not the one the store signed"),
        "other_version": localefmt.chu("phiên bản trong gói khác phiên bản kho công bố", "the version inside differs from the one the store lists"),
        "other_pack": localefmt.chu("địa chỉ tải thuộc về một gói khác trong kho", "the download address belongs to another pack in the store"),
        "not_listed": localefmt.chu("kho không có gói này", "the store does not list this pack"),
        "no_crypto": localefmt.chu("máy này thiếu thư viện cryptography để kiểm chữ ký", "this machine lacks the cryptography library to check signatures"),
    }.get(reason) or str(reason or "")
    return localefmt.chu("Gói này không có chữ ký hợp lệ của Javis nên không được cài: {why}.",
                         "This pack has no valid Javis signature, so it was not installed: {why}.", why=why)
