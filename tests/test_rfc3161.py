"""RFC 3161 timestamp request, offline token verification and directory anchoring tests."""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "verifier-rs" / "conformance"))

import rfc3161_fixtures as fx  # noqa: E402
from ovo_acceptance import proof, receipt_chain, receipt_chain_io, rfc3161  # noqa: E402
from ovo_acceptance.der3161 import (  # noqa: E402
    OID_ATTR_CONTENT_TYPE,
    OID_ATTR_MESSAGE_DIGEST,
    OID_CN,
    OID_RSA,
    OID_SHA1,
    OID_SHA256,
    OID_SIGNED_DATA,
    OID_TST_INFO,
    children,
    decode_integer,
    der_generalized_time,
    der_integer,
    der_octet,
    der_oid,
    der_sequence,
    der_tlv,
    read_tlv,
    sha1_alg_id,
    sha256_alg_id,
    tlv_content,
)
import generate as proof_vectors  # noqa: E402

_DIGEST_INFO = {
    "sha1": bytes.fromhex("3021300906052b0e03021a05000414"),
    "sha256": bytes.fromhex("3031300d060960864801650304020105000420"),
}


def _rsa_sign(data: bytes, hash_name: str) -> bytes:
    digest = hashlib.new(hash_name, data).digest()
    t_bytes = _DIGEST_INFO[hash_name] + digest
    k = (fx.TEST_RSA_N.bit_length() + 7) // 8
    em = b"\x00\x01" + b"\xff" * (k - len(t_bytes) - 3) + b"\x00" + t_bytes
    return pow(int.from_bytes(em, "big"), fx.TEST_RSA_D, fx.TEST_RSA_N).to_bytes(k, "big")


def _alg_for_hash(hash_name: str) -> bytes:
    return sha256_alg_id() if hash_name == "sha256" else sha1_alg_id()


def _make_test_cert(*, serial: int = 7001) -> bytes:
    name = der_sequence(der_tlv(0x31, der_sequence(der_oid(OID_CN), der_tlv(0x0C, b"Test TSA Unit"))))
    nb = datetime(2020, 1, 1, tzinfo=timezone.utc)
    na = datetime(2040, 1, 1, tzinfo=timezone.utc)
    validity = der_sequence(der_generalized_time(nb), der_generalized_time(na))
    rsa_alg = der_sequence(der_oid(OID_RSA), der_tlv(0x05, b""))
    pub_seq = der_sequence(der_integer(fx.TEST_RSA_N), der_integer(fx.TEST_RSA_E))
    spki = der_sequence(rsa_alg, der_tlv(0x03, b"\x00" + pub_seq))
    tbs = der_sequence(
        der_tlv(0xA0, der_integer(2)), der_integer(serial), sha256_alg_id(),
        name, validity, name, spki,
    )
    return der_sequence(tbs, sha256_alg_id(), der_tlv(0x03, b"\x00" + _rsa_sign(tbs, "sha256")))


def build_test_tsr(
    imprint: bytes,
    nonce: int | None = 424242,
    *,
    hash_name: str = "sha256",
    sig_alg_oid: str = OID_RSA,
    bad_message_digest: bool = False,
    status_code: int = 0,
) -> bytes:
    cert = _make_test_cert()
    c_top = read_tlv(cert, 0)
    tbs = children(cert, c_top[2], c_top[3])[0]
    tb = children(cert, tbs[2], tbs[3])
    tb_fields = [x for x in tb if x[0] != 0xA0]
    issuer_tlv = cert[tb_fields[2][1]:tb_fields[2][3]]

    now_dt = datetime(2026, 12, 31, 12, 0, 0, tzinfo=timezone.utc)
    fields = [
        der_integer(1),
        der_oid("1.3.6.1.4.1.55555.1.1"),
        der_sequence(sha256_alg_id(), der_octet(imprint)),
        der_integer(987654321),
        der_generalized_time(now_dt),
    ]
    if nonce is not None:
        fields.append(der_integer(nonce))
    econtent = der_sequence(*fields)

    digest = hashlib.new(hash_name, econtent).digest()
    if bad_message_digest:
        digest = b"\x00" * len(digest)
    ct_attr = der_sequence(der_oid(OID_ATTR_CONTENT_TYPE), der_tlv(0x31, der_oid(OID_TST_INFO)))
    md_attr = der_sequence(der_oid(OID_ATTR_MESSAGE_DIGEST), der_tlv(0x31, der_octet(digest)))
    attrs_body = b"".join(sorted([ct_attr, md_attr]))
    sig_input = der_tlv(0x31, attrs_body)
    sig_bytes = _rsa_sign(sig_input, hash_name)

    serial_int = 7001
    sid = der_sequence(issuer_tlv, der_integer(serial_int))
    si = der_sequence(
        der_integer(1), sid, _alg_for_hash(hash_name),
        der_tlv(0xA0, attrs_body),
        der_sequence(der_oid(sig_alg_oid), der_tlv(0x05, b"")),
        der_octet(sig_bytes),
    )
    encap = der_sequence(der_oid(OID_TST_INFO), der_tlv(0xA0, der_octet(econtent)))
    sd = der_sequence(der_integer(3), der_tlv(0x31, _alg_for_hash(hash_name)), encap,
                      der_tlv(0xA0, cert), der_tlv(0x31, si))
    ci = der_sequence(der_oid(OID_SIGNED_DATA), der_tlv(0xA0, sd))
    status = der_sequence(der_integer(status_code))
    return der_sequence(status, ci)


def _parse_request(req_bytes: bytes) -> tuple[bytes, int]:
    top = read_tlv(req_bytes, 0)
    parts = children(req_bytes, top[2], top[3])
    mi = children(req_bytes, parts[1][2], parts[1][3])
    imprint = tlv_content(req_bytes, mi[1])
    nonce = decode_integer(req_bytes, parts[2])
    return imprint, nonce


class _FakeResp:
    def __init__(self, body: bytes, status: int = 200):
        self._body = body
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self, n: int = -1) -> bytes:
        return self._body if n < 0 else self._body[:n]


class Rfc3161TokenTests(unittest.TestCase):
    def test_recorded_real_apple_and_digicert_tokens_verify_offline(self):
        import base64

        imprint = bytes.fromhex(fx.REAL_IMPRINT_HEX)
        for b64, expected in ((fx.APPLE_TSR_B64, fx.APPLE_EXPECTED),
                              (fx.DIGICERT_TSR_B64, fx.DIGICERT_EXPECTED)):
            raw = base64.b64decode(b64)
            info = rfc3161.verify_timestamp_token(raw, expected_imprint=imprint)
            self.assertTrue(info["ok"])
            signer = info["signers"][0]
            self.assertEqual(expected["gen_time"], signer["gen_time"])
            self.assertEqual(expected["signer_cert_sha256"], signer["signer_cert_sha256"])
            pinned = rfc3161.verify_timestamp_token(
                raw, expected_imprint=imprint,
                cert_sha256_pins=["sha256:" + signer["signer_cert_sha256"]],
            )
            self.assertEqual("pinned-cert-sha256", pinned["trust_mode"])

    def test_negative_real_token_cases(self):
        import base64

        raw = base64.b64decode(fx.DIGICERT_TSR_B64)
        imprint = bytes.fromhex(fx.REAL_IMPRINT_HEX)
        pin = fx.DIGICERT_EXPECTED["signer_cert_sha256"]
        with self.assertRaisesRegex(ValueError, "TSA_IMPRINT_MISMATCH"):
            rfc3161.verify_timestamp_token(raw, expected_imprint=b"\x01" * 32)
        with self.assertRaisesRegex(ValueError, "TSA_CERT_PIN_MISMATCH"):
            rfc3161.verify_timestamp_token(raw, expected_imprint=imprint, cert_sha256_pins=["0" * 64])
        with self.assertRaisesRegex(ValueError, "TSA_PIN_FORMAT"):
            rfc3161.verify_timestamp_token(raw, expected_imprint=imprint, cert_sha256_pins=["zz"])
        with self.assertRaisesRegex(ValueError, "TSA_NONCE_MISMATCH"):
            rfc3161.verify_timestamp_token(raw, expected_imprint=imprint, expected_nonce=1)

        corrupted = bytearray(raw)
        corrupted[-40] ^= 0x40
        with self.assertRaisesRegex(ValueError, "TSA_SIGNATURE_INVALID"):
            rfc3161.verify_timestamp_token(bytes(corrupted), expected_imprint=imprint)

    def test_synthetic_token_sha1_and_sha256_and_structural_rejections(self):
        imprint = hashlib.sha256(b"synthetic imprint").digest()
        for hash_name in ("sha1", "sha256"):
            tok = build_test_tsr(imprint, nonce=777, hash_name=hash_name)
            info = rfc3161.verify_timestamp_token(tok, expected_imprint=imprint, expected_nonce=777)
            self.assertTrue(info["ok"])
            self.assertEqual(rfc3161.OID_SHA256 if hash_name == "sha256" else rfc3161.OID_SHA1,
                             info["signers"][0]["digest_algorithm_oid"])
        with self.assertRaisesRegex(ValueError, "TSA_NONCE_MISMATCH"):
            rfc3161.verify_timestamp_token(tok, expected_imprint=imprint, expected_nonce=778)
        with self.assertRaisesRegex(ValueError, "TSA_ATTR_DIGEST_MISMATCH"):
            rfc3161.verify_timestamp_token(
                build_test_tsr(imprint, bad_message_digest=True), expected_imprint=imprint)
        with self.assertRaisesRegex(ValueError, "TSA_SIG_ALG"):
            rfc3161.verify_timestamp_token(
                build_test_tsr(imprint, sig_alg_oid="1.2.840.113549.1.1.10"),
                expected_imprint=imprint)
        with self.assertRaisesRegex(ValueError, "TSA_REJECTED"):
            rfc3161.verify_timestamp_token(
                build_test_tsr(imprint, status_code=2), expected_imprint=imprint)

    def test_http_request_roundtrip_and_url_guard(self):
        imprint = hashlib.sha256(b"http flow").digest()
        calls = []

        def fake_urlopen(req, timeout=30.0):
            calls.append((req.full_url, req.headers.get("Content-type")))
            r_imp, r_nonce = _parse_request(req.data)
            self.assertEqual(imprint, r_imp)
            return _FakeResp(build_test_tsr(r_imp, r_nonce))

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            tok = rfc3161.request_timestamp(imprint, "http://tsa.test/tsr", timeout=5.0)
        self.assertEqual(1, len(calls))
        self.assertTrue(rfc3161.verify_timestamp_token(tok, expected_imprint=imprint)["ok"])
        with self.assertRaisesRegex(ValueError, "tsa_url"):
            rfc3161.request_timestamp(imprint, "file:///etc/passwd")


class Rfc3161DirectoryAndCliTests(unittest.TestCase):
    def _sealed_dir(self, tmp: str) -> Path:
        base, lock, chain, _ = proof_vectors._chain_base_sealed()
        self.assertIsInstance(chain.get("seal"), dict)
        files = receipt_chain.attach_to_files(base, lock=lock, chain=chain)
        root = Path(tmp) / "proof"
        for rel, text in files.items():
            target = root / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        return root

    def test_stamp_and_verify_directory_preserves_proof_and_chain_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self._sealed_dir(tmp)
            before = proof.validate_proof_bundle(root)
            self.assertEqual("PASS", before["contract_validation"]["status"])

            missing_default = rfc3161.verify_sealed_chain_tsa(root, required=False)
            self.assertTrue(missing_default["ok"])
            self.assertEqual("NOT_PRESENT", missing_default["status"])
            missing_req = rfc3161.verify_sealed_chain_tsa(root, required=True)
            self.assertFalse(missing_req["ok"])
            self.assertEqual("TSA_TOKEN_MISSING", missing_req["error_code"])

            imprint = rfc3161.sealed_chain_imprint(
                json.loads((root / receipt_chain.CHAIN_REL).read_text(encoding="utf-8")))

            def fake_urlopen(req, timeout=30.0):
                r_imp, r_nonce = _parse_request(req.data)
                self.assertEqual(imprint, r_imp)
                return _FakeResp(build_test_tsr(r_imp, r_nonce))

            with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen) as m:
                first = rfc3161.stamp_sealed_chain_dir(root, tsa_url="http://tsa.test/tsr")
                self.assertFalse(first["reused"])
                self.assertEqual(1, m.call_count)
                second = rfc3161.stamp_sealed_chain_dir(root, tsa_url="http://tsa.test/tsr")
                self.assertTrue(second["reused"])
                self.assertEqual(1, m.call_count)

            pin = first["tsa"]["signers"][0]["signer_cert_sha256"]
            after = proof.validate_proof_bundle(root)
            self.assertEqual("PASS", after["contract_validation"]["status"])
            good = rfc3161.verify_sealed_chain_tsa(root, required=True, cert_sha256_pins=[pin])
            self.assertTrue(good["ok"])

            rc = receipt_chain_io.main(["verify", str(root), "--require-tsa",
                                        "--tsa-cert-sha256", pin])
            self.assertEqual(0, rc)
            rc_missing = receipt_chain_io.main([
                "verify", str(Path(tmp) / "missing-proof"), "--require-tsa",
            ])
            self.assertNotEqual(0, rc_missing)

            with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
                self.assertEqual(0, receipt_chain_io.main([
                    "stamp", str(root), "--tsa-url", "http://tsa.test/tsr", "--force",
                ]))

            chain_path = root / receipt_chain.CHAIN_REL
            doc = json.loads(chain_path.read_text(encoding="utf-8"))
            doc["seal"]["head_hash"] = "sha256:" + "0" * 64
            chain_path.write_text(json.dumps(doc, ensure_ascii=False) + "\n", encoding="utf-8")
            mismatched = rfc3161.verify_sealed_chain_tsa(root, required=True)
            self.assertFalse(mismatched["ok"])
            self.assertEqual("TSA_IMPRINT_MISMATCH", mismatched["error_code"])

    def test_live_public_tsa_apple_roundtrip(self):
        imprint = hashlib.sha256(b"ovo-lab live rfc3161 test").digest()
        try:
            token = rfc3161.request_timestamp(imprint, "http://timestamp.apple.com/ts01", timeout=15.0)
        except (OSError, ValueError) as exc:
            if isinstance(exc, ValueError) and not str(exc).startswith("TSA_HTTP"):
                raise
            self.skipTest("public TSA network unreachable: %s" % exc)
            return
        info = rfc3161.verify_timestamp_token(token, expected_imprint=imprint)
        self.assertTrue(info["ok"])


if __name__ == "__main__":
    unittest.main()
