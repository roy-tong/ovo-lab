"""RFC 3161 external timestamp anchoring for sealed buyer receipt chains (stdlib only).

Buyer sealing (`receipt_chain.seal_chain`) stays 100% offline. After sealing, a buyer
may request an RFC 3161 TimeStampToken over ``sha256(canonical_bytes(seal))`` from an
external TSA and store the raw DER ``TimeStampResp`` at ``<bundle>/receipt-chain.tsr``
(outside ``proof.json`` artifacts and ``receipt-chain.json`` so chain findings, seal
signatures and Python/Rust/WASM parity vectors are unaffected).

Offline verification checks PKIStatus, SHA-256 message imprint binding to the signed
seal object, optional nonce, CMS contentType/messageDigest signed attributes, RSA
PKCS#1 v1.5 signature over the DER SET-encoded signedAttrs, signer certificate
validity at ``genTime``, critical-extension refusal and optional buyer-pinned TSA
certificate SHA-256 fingerprints. Certificates themselves are trusted through buyer
pins (``cert_sha256_pins``), never by self-signature alone.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .der3161 import (
    OID_ATTR_CONTENT_TYPE,
    OID_ATTR_MESSAGE_DIGEST,
    OID_RSA,
    OID_RSA_SHA1,
    OID_RSA_SHA256,
    OID_SHA1,
    OID_SHA256,
    OID_SIGNED_DATA,
    OID_SKI,
    OID_TST_INFO,
    children,
    decode_integer,
    decode_oid,
    der_integer,
    der_octet,
    der_sequence,
    der_tlv,
    expect_tag,
    read_tlv,
    sha256_alg_id,
    tlv_content,
    tlv_full,
)
from .receipt_chain import CHAIN_REL, canonical_bytes

TSR_REL = "receipt-chain.tsr"
KIND = "rfc3161-verification-v1"

_MAX_TOKEN_BYTES = 8 * 1024 * 1024
_DIGEST_ALG_OIDS = {OID_SHA1: "sha1", OID_SHA256: "sha256"}
_DIGEST_INFO_PREFIX = {
    "sha1": bytes.fromhex("3021300906052b0e03021a05000414"),
    "sha256": bytes.fromhex("3031300d060960864801650304020105000420"),
}
_RSA_SIG_ALG_OIDS = {OID_RSA, OID_RSA_SHA256, OID_RSA_SHA1}


def _err(code: str, message: str) -> ValueError:
    return ValueError("%s: %s" % (code, message))


def _parse_time_text(text: str) -> Tuple[datetime, str]:
    if not text.endswith("Z"):
        raise _err("TSA_TIME_ZONE", "TSA time must be UTC Z")
    body = text[:-1]
    if "." in body:
        body = body.split(".", 1)[0]
    try:
        dt = datetime.strptime(body, "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
    except ValueError as exc:
        raise _err("TSA_TIME_VALUE", text) from exc
    return dt, dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _decode_time(buf: bytes, item, label: str) -> Tuple[datetime, str]:
    raw = tlv_content(buf, item)
    try:
        text = raw.decode("ascii")
    except UnicodeDecodeError as exc:
        raise _err("TSA_TIME_ASCII", label) from exc
    if item[0] == 0x18:
        return _parse_time_text(text)
    if item[0] == 0x17:
        if not (text.endswith("Z") and len(text) in (11, 13)):
            raise _err("TSA_TIME_ENCODING", "%s invalid UTCTime" % label)
        year = int(text[:2])
        full_year = 1900 + year if year >= 50 else 2000 + year
        return _parse_time_text(str(full_year) + text[2:])
    raise _err("TSA_TIME_TAG", "%s unexpected time tag 0x%02x" % (label, item[0]))


def _alg_oid(buf: bytes, item, label: str) -> str:
    expect_tag(item, 0x30, label)
    parts = children(buf, item[2], item[3])
    if not parts or parts[0][0] != 0x06:
        raise _err("TSA_ALG_SHAPE", label)
    return decode_oid(tlv_content(buf, parts[0]))


def build_timestamp_request(imprint: bytes, nonce: int) -> bytes:
    if len(imprint) != 32:
        raise ValueError("SHA-256 imprint must be 32 bytes")
    if nonce <= 0:
        raise ValueError("nonce must be positive")
    imprint_struct = der_sequence(sha256_alg_id(), der_octet(imprint))
    return der_sequence(der_integer(1), imprint_struct, der_integer(nonce), der_tlv(0x01, b"\xff"))


def request_timestamp(imprint: bytes, tsa_url: str, *, timeout: float = 30.0) -> bytes:
    parsed = urllib.parse.urlsplit(str(tsa_url or ""))
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("tsa_url must be http(s) URL")
    nonce = secrets.randbits(63) | 1
    req = build_timestamp_request(imprint, nonce)
    http_req = urllib.request.Request(
        tsa_url,
        data=req,
        method="POST",
        headers={
            "Content-Type": "application/timestamp-query",
            "Accept": "application/timestamp-reply",
            "User-Agent": "ovo-lab-rfc3161/1",
        },
    )
    try:
        with urllib.request.urlopen(http_req, timeout=timeout) as resp:
            status_code = getattr(resp, "status", 200)
            body = resp.read(_MAX_TOKEN_BYTES + 1)
    except urllib.error.URLError as exc:
        raise _err("TSA_HTTP_UNREACHABLE", str(exc)) from exc
    if status_code != 200:
        raise _err("TSA_HTTP_STATUS", "HTTP %s" % status_code)
    if len(body) > _MAX_TOKEN_BYTES:
        raise _err("TSA_TOKEN_TOO_LARGE", "token exceeds size limit")
    verify_timestamp_token(body, expected_imprint=imprint, expected_nonce=nonce)
    return body


def _parse_tst_info(econtent: bytes) -> Dict[str, Any]:
    top_item = read_tlv(econtent, 0)
    expect_tag(top_item, 0x30, "TSTInfo")
    if top_item[3] != len(econtent):
        raise _err("TSA_TST_TRAILING", "TSTInfo trailing bytes")
    fields = children(econtent, top_item[2], top_item[3])
    if len(fields) < 5:
        raise _err("TSA_TST_SHORT", "TSTInfo missing mandatory fields")
    version = decode_integer(econtent, fields[0])
    if version != 1:
        raise _err("TSA_TST_VERSION", "TSTInfo version must be 1")
    expect_tag(fields[1], 0x06, "TSTInfo.policy")
    policy_oid = decode_oid(tlv_content(econtent, fields[1]))

    imp_item = fields[2]
    expect_tag(imp_item, 0x30, "messageImprint")
    imp_parts = children(econtent, imp_item[2], imp_item[3])
    if len(imp_parts) != 2:
        raise _err("TSA_IMPRINT_SHAPE", "messageImprint must have 2 fields")
    hash_alg = _alg_oid(econtent, imp_parts[0], "hashAlgorithm")
    if hash_alg != OID_SHA256:
        raise _err("TSA_IMPRINT_ALG", "expected SHA-256 imprint OID, got %s" % hash_alg)
    expect_tag(imp_parts[1], 0x04, "hashedMessage")
    imprint = tlv_content(econtent, imp_parts[1])
    if len(imprint) != 32:
        raise _err("TSA_IMPRINT_LEN", "SHA-256 imprint must be 32 bytes")

    serial = decode_integer(econtent, fields[3])
    gen_dt, gen_iso = _decode_time(econtent, fields[4], "genTime")
    nonce: Optional[int] = None
    accuracy_seconds: Optional[int] = None
    for extra in fields[5:]:
        if extra[0] == 0x30:
            acc_parts = children(econtent, extra[2], extra[3])
            if acc_parts and acc_parts[0][0] == 0x02:
                accuracy_seconds = decode_integer(econtent, acc_parts[0])
        elif extra[0] == 0x02:
            if nonce is not None:
                raise _err("TSA_NONCE_DUP", "duplicate nonce field")
            nonce = decode_integer(econtent, extra)
        elif extra[0] == 0xA0:
            pass
        elif extra[0] == 0xA1:
            ext_children = children(econtent, extra[2], extra[3])
            ext_list = (children(econtent, ext_children[0][2], ext_children[0][3])
                        if ext_children and ext_children[0][0] == 0x31 else ext_children)
            for ext in ext_list:
                expect_tag(ext, 0x30, "Extension")
                ep = children(econtent, ext[2], ext[3])
                if len(ep) < 2:
                    raise _err("TSA_EXT_SHAPE", "malformed Extension")
                for sub in ep[1:-1]:
                    if sub[0] == 0x01 and tlv_content(econtent, sub) != b"\x00":
                        raise _err("TSA_CRITICAL_EXTENSION", "unhandled critical TSTInfo extension")
        else:
            raise _err("TSA_TST_FIELD", "unexpected TSTInfo trailing tag 0x%02x" % extra[0])
    return {
        "policy_oid": policy_oid,
        "imprint": imprint,
        "serial": serial,
        "gen_dt": gen_dt,
        "gen_iso": gen_iso,
        "nonce": nonce,
        "accuracy_seconds": accuracy_seconds,
    }


def _parse_certificate(cert_tlv: bytes) -> Dict[str, Any]:
    top_item = read_tlv(cert_tlv, 0)
    expect_tag(top_item, 0x30, "Certificate")
    if top_item[3] != len(cert_tlv):
        raise _err("TSA_CERT_TRAILING", "Certificate trailing bytes")
    top = children(cert_tlv, top_item[2], top_item[3])
    if len(top) != 3:
        raise _err("TSA_CERT_SHAPE", "Certificate must have 3 fields")
    tbs = top[0]
    expect_tag(tbs, 0x30, "tbsCertificate")
    tb = children(cert_tlv, tbs[2], tbs[3])
    idx = 1 if (tb and tb[0][0] == 0xA0) else 0
    if len(tb) < idx + 6:
        raise _err("TSA_TBS_SHORT", "tbsCertificate too short")
    serial = decode_integer(cert_tlv, tb[idx])
    issuer_tlv = tlv_full(cert_tlv, tb[idx + 2])
    expect_tag(tb[idx + 3], 0x30, "validity")
    validity = children(cert_tlv, tb[idx + 3][2], tb[idx + 3][3])
    if len(validity) != 2:
        raise _err("TSA_CERT_VALIDITY", "validity needs notBefore/notAfter")
    nb_dt, not_before_iso = _decode_time(cert_tlv, validity[0], "notBefore")
    na_dt, not_after_iso = _decode_time(cert_tlv, validity[1], "notAfter")

    spki = tb[idx + 5]
    expect_tag(spki, 0x30, "subjectPublicKeyInfo")
    sp = children(cert_tlv, spki[2], spki[3])
    if len(sp) != 2:
        raise _err("TSA_SPKI_SHAPE", "bad SPKI")
    alg_oid = _alg_oid(cert_tlv, sp[0], "spki.algorithm")
    expect_tag(sp[1], 0x03, "subjectPublicKey")
    bits = tlv_content(cert_tlv, sp[1])
    if not bits or bits[0] != 0:
        raise _err("TSA_SPKI_BITS", "bad BIT STRING padding")
    key_der = bits[1:]
    ski_hex: Optional[str] = None
    for field in tb[idx + 6:]:
        if field[0] == 0xA3:
            ext_seq = children(cert_tlv, field[2], field[3])
            if ext_seq and ext_seq[0][0] == 0x30:
                for ext in children(cert_tlv, ext_seq[0][2], ext_seq[0][3]):
                    ep = children(cert_tlv, ext[2], ext[3])
                    if len(ep) >= 2 and ep[0][0] == 0x06 and decode_oid(tlv_content(cert_tlv, ep[0])) == OID_SKI:
                        ext_val = tlv_content(cert_tlv, ep[-1])
                        if ep[-1][0] == 0x04 and ext_val:
                            inner = read_tlv(ext_val, 0)
                            if inner[0] == 0x04 and inner[3] == len(ext_val):
                                ski_hex = tlv_content(ext_val, inner).hex()

    if alg_oid != OID_RSA:
        raise _err("TSA_KEY_ALG", "only RSA TSA keys supported, got %s" % alg_oid)
    k_top = read_tlv(key_der, 0)
    expect_tag(k_top, 0x30, "RSAPublicKey")
    kp = children(key_der, k_top[2], k_top[3])
    if len(kp) != 2:
        raise _err("TSA_RSA_KEY", "bad RSA public key sequence")
    modulus = decode_integer(key_der, kp[0])
    exponent = decode_integer(key_der, kp[1])
    return {
        "serial": serial,
        "issuer_tlv": issuer_tlv,
        "ski_hex": ski_hex,
        "modulus": modulus,
        "exponent": exponent,
        "not_before": nb_dt,
        "not_after": na_dt,
        "not_before_iso": not_before_iso,
        "not_after_iso": not_after_iso,
        "sha256_hex": hashlib.sha256(cert_tlv).hexdigest(),
    }


def _rsa_pkcs1_v15_verify(cert: Dict[str, Any], data: bytes, sig: bytes, hash_name: str) -> bool:
    modulus = cert["modulus"]
    k = (modulus.bit_length() + 7) // 8
    if len(sig) != k:
        return False
    sig_int = int.from_bytes(sig, "big")
    if sig_int >= modulus:
        return False
    em = pow(sig_int, cert["exponent"], modulus).to_bytes(k, "big")
    digest = hashlib.new(hash_name, data).digest()
    t_bytes = _DIGEST_INFO_PREFIX[hash_name] + digest
    pad_len = k - len(t_bytes) - 3
    if pad_len < 8:
        return False
    expected = b"\x00\x01" + b"\xff" * pad_len + b"\x00" + t_bytes
    return hmac.compare_digest(em, expected)


def _extract_econtent(encap_item, buf: bytes) -> bytes:
    expect_tag(encap_item, 0x30, "encapContentInfo")
    parts = children(buf, encap_item[2], encap_item[3])
    if len(parts) < 2 or parts[0][0] != 0x06:
        raise _err("TSA_ENCAP_SHAPE", "encapContentInfo shape invalid")
    ct_oid = decode_oid(tlv_content(buf, parts[0]))
    if ct_oid != OID_TST_INFO:
        raise _err("TSA_ECONTENT_TYPE", "eContentType is not id-smime-ct-TSTInfo")
    wrap = parts[1]
    expect_tag(wrap, 0xA0, "eContent [0]")
    inner = children(buf, wrap[2], wrap[3])
    if len(inner) == 1 and inner[0][0] == 0x04:
        return tlv_content(buf, inner[0])
    if inner and all(x[0] == 0x04 for x in inner):
        return b"".join(tlv_content(buf, x) for x in inner)
    raise _err("TSA_ECONTENT_SHAPE", "eContent is not an OCTET STRING")


def verify_timestamp_token(
    token_resp: bytes,
    *,
    expected_imprint: bytes,
    expected_nonce: Optional[int] = None,
    cert_sha256_pins: Optional[Iterable[str]] = None,
) -> Dict[str, Any]:
    if len(token_resp) > _MAX_TOKEN_BYTES:
        raise _err("TSA_TOKEN_TOO_LARGE", "token exceeds size limit")
    if len(expected_imprint) != 32:
        raise ValueError("expected_imprint must be 32 bytes")
    normalized_pins = None
    if cert_sha256_pins is not None:
        normalized_pins = set()
        for pin in cert_sha256_pins:
            cleaned = str(pin).strip().lower()
            if cleaned.startswith("sha256:"):
                cleaned = cleaned[len("sha256:"):]
            cleaned = cleaned.replace(":", "")
            if not re.fullmatch(r"[0-9a-f]{64}", cleaned):
                raise _err("TSA_PIN_FORMAT", "pin must be 64 hex chars of cert SHA-256")
            normalized_pins.add(cleaned)

    resp_item = read_tlv(bytes(token_resp), 0)
    expect_tag(resp_item, 0x30, "TimeStampResp")
    buf = bytes(token_resp)
    if resp_item[3] != len(buf):
        raise _err("TSA_RESP_TRAILING", "TimeStampResp trailing bytes")
    top = children(buf, resp_item[2], resp_item[3])
    if len(top) < 2:
        raise _err("TSA_RESP_SHAPE", "TimeStampResp missing token")
    status_seq = top[0]
    expect_tag(status_seq, 0x30, "PKIStatusInfo")
    st_parts = children(buf, status_seq[2], status_seq[3])
    status_code = decode_integer(buf, st_parts[0])
    if status_code not in (0, 1):
        raise _err("TSA_REJECTED", "TSA rejected request with pkiStatus=%s" % status_code)

    ci = top[1]
    expect_tag(ci, 0x30, "ContentInfo")
    ci_parts = children(buf, ci[2], ci[3])
    if len(ci_parts) != 2 or ci_parts[0][0] != 0x06:
        raise _err("TSA_CI_SHAPE", "ContentInfo shape invalid")
    if decode_oid(tlv_content(buf, ci_parts[0])) != OID_SIGNED_DATA:
        raise _err("TSA_CI_TYPE", "ContentInfo contentType is not signedData")
    ci_wrap = ci_parts[1]
    expect_tag(ci_wrap, 0xA0, "ContentInfo content [0]")
    ci_inner = children(buf, ci_wrap[2], ci_wrap[3])
    if len(ci_inner) != 1 or ci_inner[0][0] != 0x30:
        raise _err("TSA_CI_WRAP", "ContentInfo [0] must wrap SignedData")

    sd = ci_inner[0]
    sd_parts = children(buf, sd[2], sd[3])
    if len(sd_parts) < 4:
        raise _err("TSA_SD_SHORT", "SignedData missing required fields")
    econtent = _extract_econtent(sd_parts[2], buf)
    tst = _parse_tst_info(econtent)
    if tst["imprint"] != expected_imprint:
        raise _err("TSA_IMPRINT_MISMATCH", "TSTInfo hashedMessage does not equal sealed-chain imprint")
    if expected_nonce is not None and tst["nonce"] != expected_nonce:
        raise _err("TSA_NONCE_MISMATCH", "TSTInfo nonce does not match requested nonce")

    certs: List[bytes] = []
    signer_set = None
    for part in sd_parts[3:]:
        if part[0] == 0xA0:
            for child in children(buf, part[2], part[3]):
                if child[0] == 0x30:
                    certs.append(tlv_full(buf, child))
        elif part[0] == 0xA1:
            continue
        elif part[0] == 0x31:
            if signer_set is not None:
                raise _err("TSA_SIGNERS_DUP", "multiple signerInfos sets")
            signer_set = part
        else:
            raise _err("TSA_SD_FIELD", "unexpected SignedData trailing tag 0x%02x" % part[0])
    if signer_set is None:
        raise _err("TSA_SIGNERS_MISSING", "signerInfos SET missing")
    signer_items = children(buf, signer_set[2], signer_set[3])
    if not signer_items:
        raise _err("TSA_SIGNERS_EMPTY", "no SignerInfo present")

    parsed_certs = [_parse_certificate(c) for c in certs]
    summaries = []
    for signer in signer_items:
        expect_tag(signer, 0x30, "SignerInfo")
        si_parts = children(buf, signer[2], signer[3])
        if len(si_parts) < 5:
            raise _err("TSA_SI_SHORT", "SignerInfo too short")
        sid = si_parts[1]
        if sid[0] == 0x30:
            sid_parts = children(buf, sid[2], sid[3])
            if len(sid_parts) != 2:
                raise _err("TSA_SID_SHAPE", "bad issuerAndSerialNumber")
            sid_issuer = tlv_full(buf, sid_parts[0])
            sid_serial = decode_integer(buf, sid_parts[1])
            sid_ski = None
        elif sid[0] == 0x80:
            sid_issuer = None
            sid_serial = None
            sid_ski = tlv_content(buf, sid).hex()
        else:
            raise _err("TSA_SID_TAG", "unsupported SignerInfo sid tag 0x%02x" % sid[0])

        digest_alg = _alg_oid(buf, si_parts[2], "SignerInfo.digestAlgorithm")
        if digest_alg not in _DIGEST_ALG_OIDS:
            raise _err("TSA_DIGEST_ALG", "unsupported digest OID %s" % digest_alg)
        hash_name = _DIGEST_ALG_OIDS[digest_alg]
        idx = 3
        signed_attrs_content: Optional[bytes] = None
        if idx < len(si_parts) and si_parts[idx][0] == 0xA0:
            attrs_item = si_parts[idx]
            signed_attrs_content = tlv_content(buf, attrs_item)
            idx += 1
        if signed_attrs_content is None:
            raise _err("TSA_SIGNED_ATTRS_MISSING", "TSTInfo SignerInfo requires signedAttrs")

        sig_alg = _alg_oid(buf, si_parts[idx], "signatureAlgorithm") if idx < len(si_parts) else ""
        idx += 1
        if sig_alg not in _RSA_SIG_ALG_OIDS:
            raise _err("TSA_SIG_ALG", "unsupported signature algorithm %s" % sig_alg)
        if sig_alg == OID_RSA_SHA256 and hash_name != "sha256":
            raise _err("TSA_ALG_MISMATCH", "sha256WithRSAEncryption with non-SHA256 digest")
        if sig_alg == OID_RSA_SHA1 and hash_name != "sha1":
            raise _err("TSA_ALG_MISMATCH", "sha1WithRSAEncryption with non-SHA1 digest")
        if idx >= len(si_parts):
            raise _err("TSA_SIG_MISSING", "signature OCTET STRING missing")
        sig_item = si_parts[idx]
        expect_tag(sig_item, 0x04, "signature")
        signature = tlv_content(buf, sig_item)

        matched = None
        for cert in parsed_certs:
            if sid_issuer is not None and cert["issuer_tlv"] == sid_issuer and cert["serial"] == sid_serial:
                matched = cert
                break
            if sid_ski is not None and cert["ski_hex"] == sid_ski:
                matched = cert
                break
        if matched is None:
            raise _err("TSA_SIGNER_CERT_MISSING", "signer certificate not embedded in SignedData")

        ctype_val = None
        mdigest_val = None
        for attr in children(signed_attrs_content, 0, len(signed_attrs_content)):
            expect_tag(attr, 0x30, "Attribute")
            ap = children(signed_attrs_content, attr[2], attr[3])
            if len(ap) != 2:
                raise _err("TSA_ATTR_SHAPE", "bad Attribute")
            atype = decode_oid(tlv_content(signed_attrs_content, ap[0]))
            vals = children(signed_attrs_content, ap[1][2], ap[1][3])
            if not vals:
                continue
            if atype == OID_ATTR_CONTENT_TYPE and vals[0][0] == 0x06:
                ctype_val = decode_oid(tlv_content(signed_attrs_content, vals[0]))
            elif atype == OID_ATTR_MESSAGE_DIGEST and vals[0][0] == 0x04:
                mdigest_val = tlv_content(signed_attrs_content, vals[0])
        if ctype_val != OID_TST_INFO:
            raise _err("TSA_ATTR_CONTENT_TYPE", "signedAttrs contentType is not TSTInfo")
        expected_md = hashlib.new(hash_name, econtent).digest()
        if mdigest_val is None or not hmac.compare_digest(mdigest_val, expected_md):
            raise _err("TSA_ATTR_DIGEST_MISMATCH", "signedAttrs messageDigest mismatch")

        signed_attrs_tlv = der_tlv(0x31, signed_attrs_content)
        if not _rsa_pkcs1_v15_verify(matched, signed_attrs_tlv, signature, hash_name):
            raise _err("TSA_SIGNATURE_INVALID", "TSA RSA signature verification failed")
        if not (matched["not_before"] <= tst["gen_dt"] <= matched["not_after"]):
            raise _err(
                "TSA_CERT_NOT_VALID_AT_TST",
                "genTime %s outside cert validity %s..%s" % (
                    tst["gen_iso"], matched["not_before_iso"], matched["not_after_iso"]),
            )
        if normalized_pins is not None and matched["sha256_hex"] not in normalized_pins:
            raise _err("TSA_CERT_PIN_MISMATCH", "signer cert SHA-256 not in buyer-pinned certs")

        summaries.append({
            "policy_oid": tst["policy_oid"],
            "serial_number": str(tst["serial"]),
            "gen_time": tst["gen_iso"],
            "nonce": tst["nonce"],
            "accuracy_seconds": tst["accuracy_seconds"],
            "digest_algorithm_oid": digest_alg,
            "signature_algorithm_oid": sig_alg,
            "signer_cert_sha256": matched["sha256_hex"],
            "cert_valid_from": matched["not_before_iso"],
            "cert_valid_to": matched["not_after_iso"],
        })

    return {
        "kind": KIND,
        "ok": True,
        "imprint_sha256": expected_imprint.hex(),
        "trust_mode": "pinned-cert-sha256" if normalized_pins is not None else "signature-verified-cert-unpinned",
        "cert_count": len(certs),
        "signer_count": len(signer_items),
        "signers": summaries,
    }


def sealed_chain_imprint(chain_doc: Dict[str, Any]) -> bytes:
    seal = chain_doc.get("seal") if isinstance(chain_doc, dict) else None
    if not isinstance(seal, dict):
        raise ValueError("receipt chain is not sealed; seal with buyer key before TSA timestamping")
    return hashlib.sha256(canonical_bytes(seal)).digest()


def _safe_tsr_path(proof_dir: str | Path) -> Path:
    root = Path(proof_dir).expanduser().resolve()
    target = (root / TSR_REL).resolve()
    if target.parent != root:
        raise ValueError("unsafe TSA token path")
    return target


def _load_chain_doc(root: Path) -> Dict[str, Any]:
    target = (root / CHAIN_REL).resolve()
    if root not in target.parents or not target.is_file():
        raise ValueError("missing %s in proof directory" % CHAIN_REL)
    doc = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(doc, dict):
        raise ValueError("%s must be a JSON object" % CHAIN_REL)
    return doc


def stamp_sealed_chain_dir(
    proof_dir: str | Path,
    *,
    tsa_url: str,
    timeout: float = 30.0,
    force: bool = False,
) -> Dict[str, Any]:
    root = Path(proof_dir).expanduser().resolve()
    chain = _load_chain_doc(root)
    imprint = sealed_chain_imprint(chain)
    target = _safe_tsr_path(root)
    if target.is_file() and not force:
        try:
            info = verify_timestamp_token(target.read_bytes(), expected_imprint=imprint)
            return {
                "status": "already_stamped",
                "reused": True,
                "path": str(target),
                "tsr_sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
                "tsa": info,
            }
        except ValueError:
            pass
    token_resp = request_timestamp(imprint, tsa_url, timeout=timeout)
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_bytes(token_resp)
    os.replace(str(tmp), str(target))
    report = verify_sealed_chain_tsa(root, required=True)
    if not report["ok"]:
        raise _err("TSA_POSTWRITE_VERIFY", report.get("error") or "post-write verification failed")
    return {
        "status": "stamped",
        "reused": False,
        "path": str(target),
        "tsr_sha256": hashlib.sha256(token_resp).hexdigest(),
        "tsa": report,
    }


def verify_sealed_chain_tsa(
    proof_dir: str | Path,
    *,
    required: bool = False,
    cert_sha256_pins: Optional[Iterable[str]] = None,
) -> Dict[str, Any]:
    root = Path(proof_dir).expanduser().resolve()
    target = _safe_tsr_path(root)
    pins = list(cert_sha256_pins) if cert_sha256_pins is not None else None
    if not target.is_file():
        ok = not required
        return {
            "kind": KIND,
            "ok": ok,
            "present": False,
            "required": required,
            "status": "NOT_PRESENT" if ok else "FAIL",
            "error_code": None if ok else "TSA_TOKEN_MISSING",
            "error": None if ok else "%s missing" % TSR_REL,
        }
    try:
        chain = _load_chain_doc(root)
        imprint = sealed_chain_imprint(chain)
        raw = target.read_bytes()
        info = verify_timestamp_token(raw, expected_imprint=imprint, cert_sha256_pins=pins)
        return {
            **info,
            "present": True,
            "required": required,
            "status": "PASS",
            "tsr_sha256": hashlib.sha256(raw).hexdigest(),
        }
    except ValueError as exc:
        text = str(exc)
        code, sep, message = text.partition(": ")
        return {
            "kind": KIND,
            "ok": False,
            "present": True,
            "required": required,
            "status": "FAIL",
            "error_code": code if sep else "TSA_VERIFY_ERROR",
            "error": message if sep else text,
        }
