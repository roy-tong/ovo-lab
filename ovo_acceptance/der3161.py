"""Minimal strict DER primitives and OID helpers (stdlib only)."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import List, Tuple

_Tlv = Tuple[int, int, int, int]

OID_SHA1 = "1.3.14.3.2.26"
OID_SHA256 = "2.16.840.1.101.3.4.2.1"
OID_SIGNED_DATA = "1.2.840.113549.1.7.2"
OID_TST_INFO = "1.2.840.113549.1.9.16.1.4"
OID_ATTR_CONTENT_TYPE = "1.2.840.113549.1.9.3"
OID_ATTR_MESSAGE_DIGEST = "1.2.840.113549.1.9.4"
OID_RSA = "1.2.840.113549.1.1.1"
OID_RSA_SHA256 = "1.2.840.113549.1.1.11"
OID_RSA_SHA1 = "1.2.840.113549.1.1.5"
OID_CN = "2.5.4.3"
OID_SKI = "2.5.29.14"


def der_tlv(tag: int, content: bytes) -> bytes:
    n = len(content)
    if n < 0x80:
        header = bytes([tag, n])
    else:
        raw = n.to_bytes((n.bit_length() + 7) // 8, "big")
        header = bytes([tag, 0x80 | len(raw)]) + raw
    return header + content


def der_sequence(*parts: bytes) -> bytes:
    return der_tlv(0x30, b"".join(parts))


def der_set(*parts: bytes) -> bytes:
    return der_tlv(0x31, b"".join(sorted(parts)))


def der_oid(text: str) -> bytes:
    nums = [int(x) for x in text.split(".")]
    if len(nums) < 2 or nums[0] not in (0, 1, 2) or (nums[0] < 2 and not 0 <= nums[1] <= 39):
        raise ValueError("invalid OID: %s" % text)
    out = bytearray([40 * nums[0] + nums[1]])
    for value in nums[2:]:
        if value < 0:
            raise ValueError("negative OID arc")
        stack = [value & 0x7F]
        value >>= 7
        while value:
            stack.append(0x80 | (value & 0x7F))
            value >>= 7
        out.extend(reversed(stack))
    return der_tlv(0x06, bytes(out))


def der_integer(value: int) -> bytes:
    if value < 0:
        raise ValueError("negative integers are not used here")
    raw = value.to_bytes(max(1, (value.bit_length() + 7) // 8), "big")
    if raw[0] & 0x80:
        raw = b"\x00" + raw
    return der_tlv(0x02, raw)


def der_octet(raw: bytes) -> bytes:
    return der_tlv(0x04, raw)


def der_generalized_time(dt: datetime) -> bytes:
    dt = dt.astimezone(timezone.utc)
    return der_tlv(0x18, dt.strftime("%Y%m%d%H%M%SZ").encode("ascii"))


def sha256_alg_id() -> bytes:
    return der_sequence(der_oid(OID_SHA256), der_tlv(0x05, b""))


def sha1_alg_id() -> bytes:
    return der_sequence(der_oid(OID_SHA1), der_tlv(0x05, b""))


def read_tlv(buf: bytes, pos: int) -> _Tlv:
    start = pos
    if start < 0 or start >= len(buf):
        raise ValueError("DER truncated: TLV starts past buffer")
    tag = buf[pos]
    pos += 1
    if pos >= len(buf):
        raise ValueError("DER truncated: missing length byte")
    first = buf[pos]
    pos += 1
    if first == 0x80:
        raise ValueError("DER indefinite length is not allowed")
    if first & 0x80:
        count = first & 0x7F
        if count == 0 or count > 4 or pos + count > len(buf):
            raise ValueError("DER invalid long-form length")
        if buf[pos] == 0:
            raise ValueError("DER non-minimal length encoding")
        length = int.from_bytes(buf[pos:pos + count], "big")
        if length < 0x80:
            raise ValueError("DER non-minimal length value")
        pos += count
    else:
        length = first
    end = pos + length
    if end > len(buf):
        raise ValueError("DER truncated: TLV exceeds buffer")
    return tag, start, pos, end


def children(buf: bytes, start: int, end: int) -> List[_Tlv]:
    out: List[_Tlv] = []
    pos = start
    while pos < end:
        item = read_tlv(buf, pos)
        out.append(item)
        pos = item[3]
    if pos != end:
        raise ValueError("DER children overrun parent TLV")
    return out


def tlv_full(buf: bytes, item: _Tlv) -> bytes:
    return buf[item[1]:item[3]]


def tlv_content(buf: bytes, item: _Tlv) -> bytes:
    return buf[item[2]:item[3]]


def expect_tag(item: _Tlv, tag: int, label: str) -> None:
    if item[0] != tag:
        raise ValueError("%s expected tag 0x%02x got 0x%02x" % (label, tag, item[0]))


def decode_oid(raw: bytes) -> str:
    if not raw:
        raise ValueError("empty OID")
    nums: List[int] = []
    value = 0
    for index, byte in enumerate(raw):
        value = (value << 7) | (byte & 0x7F)
        if value > (1 << 32):
            raise ValueError("OID arc too large")
        if not (byte & 0x80):
            nums.append(value)
            value = 0
        elif index == 0:
            raise ValueError("unterminated first OID subidentifier")
    if value != 0 or not nums:
        raise ValueError("dangling OID subidentifier")
    first = nums[0]
    head = [0, first] if first < 40 else ([1, first - 40] if first < 80 else [2, first - 80])
    return ".".join(str(x) for x in head + nums[1:])


def decode_integer(buf: bytes, item: _Tlv) -> int:
    expect_tag(item, 0x02, "INTEGER")
    raw = tlv_content(buf, item)
    if not raw or (raw[0] & 0x80):
        raise ValueError("expected non-negative canonical INTEGER")
    return int.from_bytes(raw, "big")
