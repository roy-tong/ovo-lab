"""Pure-stdlib RFC 8032 Ed25519 signing and strict verification.

Verification matches ``ed25519-dalek`` ``verify_strict``: canonical ``S < L``,
curve decompression, small-order rejection on both ``A`` and ``R``, and the
``[S]B - [k]A`` point equation. No third-party crypto package is required.
"""
from __future__ import annotations

import hashlib
import secrets
from typing import Optional, Tuple

FIELD_P = 2 ** 255 - 19
ORDER_L = 2 ** 252 + 27742317777372353535851937790883648493
CURVE_D = (-121665 * pow(121666, FIELD_P - 2, FIELD_P)) % FIELD_P
SQRT_M1 = pow(2, (FIELD_P - 1) // 4, FIELD_P)

Point = Tuple[int, int, int, int]


def _recover_x(y: int, odd: bool) -> Optional[int]:
    if y >= FIELD_P:
        y %= FIELD_P
    xx = (y * y - 1) * pow(CURVE_D * y * y + 1, FIELD_P - 2, FIELD_P) % FIELD_P
    x = pow(xx, (FIELD_P + 3) // 8, FIELD_P)
    if (x * x - xx) % FIELD_P != 0:
        x = x * SQRT_M1 % FIELD_P
    if (x * x - xx) % FIELD_P != 0:
        return None
    if bool(x & 1) != odd:
        x = (-x) % FIELD_P
    return x


def _basepoint() -> Point:
    by = 4 * pow(5, FIELD_P - 2, FIELD_P) % FIELD_P
    bx = _recover_x(by, False)
    assert bx is not None
    return (bx, by, 1, bx * by % FIELD_P)


BASE = _basepoint()
NEUTRAL: Point = (0, 1, 1, 0)


def _point_add(p: Point, q: Point) -> Point:
    x1, y1, z1, t1 = p
    x2, y2, z2, t2 = q
    a = (y1 - x1) * (y2 - x2) % FIELD_P
    b = (y1 + x1) * (y2 + x2) % FIELD_P
    c = 2 * CURVE_D * t1 * t2 % FIELD_P
    d = 2 * z1 * z2 % FIELD_P
    e = (b - a) % FIELD_P
    f = (d - c) % FIELD_P
    g = (d + c) % FIELD_P
    h = (b + a) % FIELD_P
    return (e * f % FIELD_P, g * h % FIELD_P, f * g % FIELD_P, e * h % FIELD_P)


def _point_scale(point: Point, scalar: int) -> Point:
    acc = NEUTRAL
    addend = point
    while scalar > 0:
        if scalar & 1:
            acc = _point_add(acc, addend)
        addend = _point_add(addend, addend)
        scalar >>= 1
    return acc


def _is_neutral(point: Point) -> bool:
    _, y, z, _ = point
    return point[0] % FIELD_P == 0 and (y - z) % FIELD_P == 0


def _small_order(point: Point) -> bool:
    doubled = _point_add(_point_add(point, point), _point_add(point, point))
    return _is_neutral(_point_add(doubled, doubled))


def _decompress(raw: bytes) -> Optional[Point]:
    if len(raw) != 32:
        return None
    y = int.from_bytes(raw, "little")
    odd = bool(y >> 255)
    y = (y & ((1 << 255) - 1)) % FIELD_P
    x = _recover_x(y, odd)
    if x is None:
        return None
    return (x, y, 1, x * y % FIELD_P)


def _compress(point: Point) -> bytes:
    x0, y0, z0, _ = point
    zi = pow(z0, FIELD_P - 2, FIELD_P)
    x = x0 * zi % FIELD_P
    y = y0 * zi % FIELD_P
    out = bytearray(y.to_bytes(32, "little"))
    out[31] |= (x & 1) << 7
    return bytes(out)


def _secret_scalar(seed: bytes) -> Tuple[int, bytes]:
    digest = hashlib.sha512(seed).digest()
    raw = int.from_bytes(digest[:32], "little")
    scalar = (raw & ((1 << 254) - 8)) | (1 << 254)
    return scalar, digest[32:]


def generate_seed_hex() -> str:
    return secrets.token_bytes(32).hex()


def public_key_hex(seed_hex: str) -> str:
    seed = bytes.fromhex(seed_hex)
    if len(seed) != 32:
        raise ValueError("Ed25519 seed must be 32 bytes (64 hex characters)")
    scalar, _ = _secret_scalar(seed)
    return _compress(_point_scale(BASE, scalar)).hex()


def sign_hex(seed_hex: str, message: bytes) -> str:
    seed = bytes.fromhex(seed_hex)
    if len(seed) != 32:
        raise ValueError("Ed25519 seed must be 32 bytes (64 hex characters)")
    scalar, prefix = _secret_scalar(seed)
    pub = _compress(_point_scale(BASE, scalar))
    nonce = int.from_bytes(hashlib.sha512(prefix + message).digest(), "little") % ORDER_L
    r_point = _compress(_point_scale(BASE, nonce))
    challenge = int.from_bytes(
        hashlib.sha512(r_point + pub + message).digest(), "little"
    ) % ORDER_L
    s_val = (nonce + challenge * scalar) % ORDER_L
    return (r_point + s_val.to_bytes(32, "little")).hex()


def verify(public_key: bytes, message: bytes, signature: bytes) -> bool:
    if len(public_key) != 32 or len(signature) != 64:
        return False
    s_val = int.from_bytes(signature[32:], "little")
    if s_val >= ORDER_L:
        return False
    r_bytes = signature[:32]
    r_point = _decompress(r_bytes)
    pub_point = _decompress(public_key)
    if r_point is None or pub_point is None:
        return False
    if _small_order(r_point) or _small_order(pub_point):
        return False
    challenge = int.from_bytes(
        hashlib.sha512(r_bytes + public_key + message).digest(), "little"
    ) % ORDER_L
    lhs = _point_scale(BASE, s_val)
    rhs = _point_scale(pub_point, challenge)
    neg_rhs = (FIELD_P - rhs[0] % FIELD_P, rhs[1], rhs[2], FIELD_P - rhs[3] % FIELD_P)
    expected_r = _point_add(lhs, neg_rhs)
    return _compress(expected_r) == r_bytes


def verify_hex(public_key_hex_value: str, message: bytes, signature_hex: str) -> bool:
    try:
        pub = bytes.fromhex(public_key_hex_value)
        sig = bytes.fromhex(signature_hex)
    except (TypeError, ValueError):
        return False
    if public_key_hex_value != pub.hex() or signature_hex != sig.hex():
        return False
    return verify(pub, message, sig)
