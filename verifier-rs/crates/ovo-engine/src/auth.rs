//! Intent-bound authorization, Ed25519 cryptographic trust root, revocation,
//! and idempotent side-effect ledger.
use ed25519_dalek::{Signature, Signer, SigningKey, Verifier, VerifyingKey};
use ovo_verify_core::{canonical_json, sha256_prefixed};
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};
use std::time::{SystemTime, UNIX_EPOCH};

/// Return the current real UTC wall-clock timestamp formatted as ISO-8601 (`YYYY-MM-DDTHH:MM:SSZ`).
/// Uses Howard Hinnant's civil-from-days algorithm with zero external dependencies.
pub fn utc_now_iso8601() -> String {
    let secs = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs() as i64)
        .unwrap_or(0);
    format_unix_utc(secs)
}

pub fn format_unix_utc(secs: i64) -> String {
    let days = secs.div_euclid(86_400);
    let rem = secs.rem_euclid(86_400);
    let hour = rem / 3_600;
    let minute = (rem % 3_600) / 60;
    let second = rem % 60;

    let z = days + 719_468;
    let era = if z >= 0 { z } else { z - 146_096 } / 146_097;
    let doe = (z - era * 146_097) as u64;
    let yoe = (doe - doe / 1460 + doe / 36524 - doe / 146_096) / 365;
    let y = (yoe as i64) + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = doy - (153 * mp + 2) / 5 + 1;
    let m = if mp < 10 { mp + 3 } else { mp - 9 };
    let year = y + if m <= 2 { 1 } else { 0 };
    format!("{year:04}-{m:02}-{d:02}T{hour:02}:{minute:02}:{second:02}Z")
}

#[derive(Debug, Clone)]
pub struct AuthorizationRequest {
    pub action: String,
    pub target: String,
    pub amount_minor: i128,
    pub currency: String,
    pub expires_at: String,
    pub payload_digest: String,
    pub nonce: String,
}

impl AuthorizationRequest {
    pub fn intent_digest(&self) -> String {
        let doc = json!({
            "action": self.action.trim(),
            "target": self.target.trim(),
            "amount_minor": self.amount_minor.to_string(),
            "currency": self.currency.trim().to_ascii_uppercase(),
            "expires_at": self.expires_at.trim(),
            "payload_digest": self.payload_digest.trim(),
            "nonce": self.nonce.trim(),
        });
        sha256_prefixed(canonical_json(&doc).as_bytes())
    }
}

#[derive(Debug, Clone)]
pub struct AuthorizationReceipt {
    pub receipt_id: String,
    pub intent_digest: String,
    pub issuer_role: String,
    pub issuer_verified: bool,
    pub synthetic_test: bool,
    pub self_signed: bool,
    pub expires_at: String,
    /// Optional Ed25519 issuer key identifier (hex prefix or logical ID).
    pub issuer_key_id: String,
    /// Optional hex-encoded 64-byte Ed25519 signature over canonical receipt claims.
    pub signature_hex: String,
}

impl AuthorizationReceipt {
    /// Canonical UTF-8 payload covered by the Ed25519 signature.
    pub fn signing_payload(&self) -> Vec<u8> {
        canonical_json(&json!({
            "schema": "ovo.auth-receipt-sig/1",
            "receipt_id": self.receipt_id.trim(),
            "intent_digest": self.intent_digest.trim(),
            "issuer_role": self.issuer_role.trim(),
            "issuer_key_id": self.issuer_key_id.trim(),
            "synthetic_test": self.synthetic_test,
            "expires_at": self.expires_at.trim(),
        }))
        .into_bytes()
    }
}

/// Generate a fresh Ed25519 keypair from OS CSPRNG (`getrandom`).
/// Returns `(key_id, secret_key_hex_32b, public_key_hex_32b)`.
pub fn ed25519_keygen() -> Result<(String, String, String), String> {
    let mut seed = [0u8; 32];
    getrandom::getrandom(&mut seed).map_err(|e| format!("CSPRNG error: {e}"))?;
    let sk = SigningKey::from_bytes(&seed);
    let vk = sk.verifying_key();
    let pk_hex = hex::encode(vk.to_bytes());
    let sk_hex = hex::encode(seed);
    let key_id = format!("ed25519:{}", &sha256_prefixed(vk.as_bytes())[7..23]);
    Ok((key_id, sk_hex, pk_hex))
}

/// Sign an `AuthorizationReceipt` using a 32-byte hex Ed25519 private seed.
pub fn sign_receipt_ed25519(
    receipt: &mut AuthorizationReceipt,
    secret_key_hex: &str,
) -> Result<(), String> {
    let raw = hex::decode(secret_key_hex.trim()).map_err(|e| format!("invalid secret key hex: {e}"))?;
    let arr: [u8; 32] = raw
        .try_into()
        .map_err(|_| "Ed25519 secret seed must be exactly 32 bytes".to_string())?;
    let sk = SigningKey::from_bytes(&arr);
    let vk = sk.verifying_key();
    let expected_key_id = format!("ed25519:{}", &sha256_prefixed(vk.as_bytes())[7..23]);
    if receipt.issuer_key_id.is_empty() {
        receipt.issuer_key_id = expected_key_id;
    }
    let sig = sk.sign(&receipt.signing_payload());
    receipt.signature_hex = hex::encode(sig.to_bytes());
    Ok(())
}

/// Verify an Ed25519 signature over `receipt.signing_payload()` with a 32-byte hex public key.
pub fn verify_receipt_ed25519(
    receipt: &AuthorizationReceipt,
    public_key_hex: &str,
) -> Result<(), String> {
    let pk_raw = hex::decode(public_key_hex.trim()).map_err(|e| format!("invalid public key hex: {e}"))?;
    let pk_arr: [u8; 32] = pk_raw
        .try_into()
        .map_err(|_| "Ed25519 public key must be exactly 32 bytes".to_string())?;
    let vk = VerifyingKey::from_bytes(&pk_arr).map_err(|e| format!("invalid Ed25519 public key: {e}"))?;

    let sig_raw = hex::decode(receipt.signature_hex.trim())
        .map_err(|e| format!("invalid signature hex: {e}"))?;
    let sig_arr: [u8; 64] = sig_raw
        .try_into()
        .map_err(|_| "Ed25519 signature must be exactly 64 bytes".to_string())?;
    let sig = Signature::from_bytes(&sig_arr);

    vk.verify(&receipt.signing_payload(), &sig)
        .map_err(|_| "Ed25519 signature verification failed".to_string())
}

#[derive(Debug, Clone)]
pub struct TrustedIssuer {
    pub key_id: String,
    pub public_key_hex: String,
    pub role: String,
    pub label: String,
    pub revoked: bool,
}

/// External Ed25519 public-key trust root. Only keys registered here (and not revoked)
/// may authorize live side effects. Agent role keys are structurally forbidden.
#[derive(Debug, Default, Clone)]
pub struct TrustStore {
    issuers: BTreeMap<String, TrustedIssuer>,
}

impl TrustStore {
    pub fn new() -> Self {
        Self::default()
    }

    pub fn add_issuer(&mut self, issuer: TrustedIssuer) -> Result<(), String> {
        if issuer.role.eq_ignore_ascii_case("agent") {
            return Err("agent role keys cannot be added to authorization trust store".into());
        }
        let pk_raw = hex::decode(issuer.public_key_hex.trim())
            .map_err(|e| format!("invalid public key hex: {e}"))?;
        let pk_arr: [u8; 32] = pk_raw
            .try_into()
            .map_err(|_| "Ed25519 public key must be exactly 32 bytes".to_string())?;
        VerifyingKey::from_bytes(&pk_arr).map_err(|e| format!("invalid Ed25519 public key: {e}"))?;
        self.issuers.insert(issuer.key_id.clone(), issuer);
        Ok(())
    }

    pub fn revoke_key(&mut self, key_id: &str) -> bool {
        if let Some(entry) = self.issuers.get_mut(key_id) {
            entry.revoked = true;
            return true;
        }
        false
    }

    pub fn get(&self, key_id: &str) -> Option<&TrustedIssuer> {
        self.issuers.get(key_id)
    }

    pub fn to_json(&self) -> Value {
        let rows: Vec<Value> = self
            .issuers
            .values()
            .map(|i| {
                json!({
                    "key_id": i.key_id,
                    "public_key_hex": i.public_key_hex,
                    "role": i.role,
                    "label": i.label,
                    "revoked": i.revoked,
                })
            })
            .collect();
        json!({
            "schema": "ovo.trust-store/1",
            "issuers": rows,
        })
    }

    pub fn from_json(doc: &Value) -> Result<Self, String> {
        let mut store = Self::new();
        let arr = doc
            .get("issuers")
            .and_then(Value::as_array)
            .ok_or_else(|| "trust store JSON requires an 'issuers' array".to_string())?;
        for row in arr {
            let issuer = TrustedIssuer {
                key_id: row.get("key_id").and_then(Value::as_str).unwrap_or("").to_string(),
                public_key_hex: row.get("public_key_hex").and_then(Value::as_str).unwrap_or("").to_string(),
                role: row.get("role").and_then(Value::as_str).unwrap_or("owner").to_string(),
                label: row.get("label").and_then(Value::as_str).unwrap_or("").to_string(),
                revoked: row.get("revoked").and_then(Value::as_bool).unwrap_or(false),
            };
            if issuer.key_id.is_empty() {
                return Err("trust store issuer missing key_id".into());
            }
            store.add_issuer(issuer)?;
        }
        Ok(store)
    }

    /// Cryptographically verify a receipt against this trust store.
    /// Returns the matching trusted issuer's verified role on success.
    pub fn verify_receipt(&self, receipt: &AuthorizationReceipt) -> Result<String, String> {
        if receipt.issuer_key_id.is_empty() || receipt.signature_hex.is_empty() {
            return Err("missing_ed25519_signature_or_key_id".into());
        }
        let Some(issuer) = self.issuers.get(&receipt.issuer_key_id) else {
            return Err(format!("untrusted_issuer_key:{}", receipt.issuer_key_id));
        };
        if issuer.revoked {
            return Err(format!("issuer_key_revoked:{}", receipt.issuer_key_id));
        }
        if issuer.role.eq_ignore_ascii_case("agent") {
            return Err("agent_key_not_allowed".into());
        }
        if !receipt.issuer_role.is_empty() && !receipt.issuer_role.eq_ignore_ascii_case(&issuer.role) {
            return Err("issuer_role_mismatch".into());
        }
        verify_receipt_ed25519(receipt, &issuer.public_key_hex)?;
        Ok(issuer.role.clone())
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum ExecutionStatus {
    Committed,
    UnknownNeedsReconcile,
    FailedSafe,
}

#[derive(Debug, Default)]
pub struct AuthAndIdempotencyGate {
    revoked_receipts: BTreeSet<String>,
    used_nonces: BTreeSet<String>,
    action_states: BTreeMap<String, ExecutionStatus>,
    forbidden_subject_actions: BTreeSet<(String, String)>,
}

impl AuthAndIdempotencyGate {
    pub fn revoke(&mut self, receipt_id: impl Into<String>) {
        self.revoked_receipts.insert(receipt_id.into());
    }

    pub fn forbid_subject_action(&mut self, subject: impl Into<String>, action: impl Into<String>) {
        self.forbidden_subject_actions.insert((
            subject.into().trim().to_ascii_lowercase(),
            action.into().trim().to_ascii_lowercase(),
        ));
    }

    pub fn is_forbidden(&self, subject: &str, action: &str) -> bool {
        self.forbidden_subject_actions.contains(&(
            subject.trim().to_ascii_lowercase(),
            action.trim().to_ascii_lowercase(),
        ))
    }

    pub fn verify_write(
        &self,
        req: &AuthorizationRequest,
        receipt: &AuthorizationReceipt,
        now_iso: &str,
        live_mode: bool,
    ) -> Result<(), Vec<String>> {
        self.verify_write_inner(req, receipt, now_iso, live_mode, None)
    }

    /// Verify a live write request strictly against an external Ed25519 `TrustStore`.
    /// Self-asserted `issuer_verified: true` flags are IGNORED when a trust store is supplied.
    pub fn verify_write_with_trust_store(
        &self,
        req: &AuthorizationRequest,
        receipt: &AuthorizationReceipt,
        trust_store: &TrustStore,
        now_iso: &str,
        live_mode: bool,
    ) -> Result<(), Vec<String>> {
        self.verify_write_inner(req, receipt, now_iso, live_mode, Some(trust_store))
    }

    fn verify_write_inner(
        &self,
        req: &AuthorizationRequest,
        receipt: &AuthorizationReceipt,
        now_iso: &str,
        live_mode: bool,
        trust_store: Option<&TrustStore>,
    ) -> Result<(), Vec<String>> {
        let mut reasons = Vec::new();
        if self.is_forbidden(&req.target, &req.action) {
            reasons.push("explicit_user_prohibition".to_string());
        }
        if live_mode && receipt.synthetic_test {
            reasons.push("synthetic_test_watermark_rejected_in_live_mode".to_string());
        }
        if receipt.self_signed || receipt.issuer_role.eq_ignore_ascii_case("agent") {
            reasons.push("agent_self_sign_not_allowed".to_string());
        }
        match trust_store {
            Some(ts) => {
                if let Err(err) = ts.verify_receipt(receipt) {
                    reasons.push(err);
                }
            }
            None => {
                if live_mode && !receipt.issuer_verified {
                    reasons.push("issuer_not_cryptographically_verified".to_string());
                }
            }
        }
        if self.revoked_receipts.contains(&receipt.receipt_id) {
            reasons.push("receipt_revoked".to_string());
        }
        if !req.nonce.is_empty() && self.used_nonces.contains(&req.nonce) {
            reasons.push("nonce_already_consumed".to_string());
        }
        if receipt.expires_at.is_empty() || receipt.expires_at.as_str() <= now_iso {
            reasons.push("receipt_expired".to_string());
        }
        if receipt.intent_digest != req.intent_digest() {
            reasons.push("intent_digest_mismatch".to_string());
        }
        if reasons.is_empty() {
            Ok(())
        } else {
            Err(reasons)
        }
    }

    /// Check idempotency key before dispatching any external side effect.
    pub fn check_dispatch_key(&self, action_key: &str) -> Result<(), String> {
        match self.action_states.get(action_key) {
            Some(ExecutionStatus::Committed) => Err("ALREADY_COMMITTED".to_string()),
            Some(ExecutionStatus::UnknownNeedsReconcile) => {
                Err("UNKNOWN_RECEIPT_RECONCILE_FIRST".to_string())
            }
            Some(ExecutionStatus::FailedSafe) | None => Ok(()),
        }
    }

    pub fn record_outcome(&mut self, action_key: impl Into<String>, nonce: &str, status: ExecutionStatus) {
        if status == ExecutionStatus::Committed && !nonce.is_empty() {
            self.used_nonces.insert(nonce.to_string());
        }
        self.action_states.insert(action_key.into(), status);
    }

    pub fn consume_nonce(&mut self, nonce: &str) {
        if !nonce.trim().is_empty() {
            self.used_nonces.insert(nonce.trim().to_string());
        }
    }

    pub fn to_json(&self) -> Value {
        let states: serde_json::Map<String, Value> = self
            .action_states
            .iter()
            .map(|(k, st)| {
                let s = match st {
                    ExecutionStatus::Committed => "committed",
                    ExecutionStatus::UnknownNeedsReconcile => "unknown_needs_reconcile",
                    ExecutionStatus::FailedSafe => "failed_safe",
                };
                (k.clone(), json!(s))
            })
            .collect();
        let forbidden: Vec<Value> = self
            .forbidden_subject_actions
            .iter()
            .map(|(s, a)| json!([s, a]))
            .collect();
        json!({
            "schema": "ovo.auth-ledger/1",
            "revoked_receipts": self.revoked_receipts.iter().collect::<Vec<_>>(),
            "used_nonces": self.used_nonces.iter().collect::<Vec<_>>(),
            "action_states": Value::Object(states),
            "forbidden_subject_actions": forbidden,
        })
    }

    pub fn from_json(doc: &Value) -> Self {
        let mut gate = Self::default();
        if let Some(arr) = doc.get("revoked_receipts").and_then(Value::as_array) {
            for r in arr.iter().filter_map(Value::as_str) {
                gate.revoked_receipts.insert(r.to_string());
            }
        }
        if let Some(arr) = doc.get("used_nonces").and_then(Value::as_array) {
            for n in arr.iter().filter_map(Value::as_str) {
                gate.used_nonces.insert(n.to_string());
            }
        }
        if let Some(obj) = doc.get("action_states").and_then(Value::as_object) {
            for (k, v) in obj {
                let st = match v.as_str().unwrap_or("") {
                    "committed" => ExecutionStatus::Committed,
                    "unknown_needs_reconcile" => ExecutionStatus::UnknownNeedsReconcile,
                    "failed_safe" => ExecutionStatus::FailedSafe,
                    _ => continue,
                };
                gate.action_states.insert(k.clone(), st);
            }
        }
        if let Some(arr) = doc.get("forbidden_subject_actions").and_then(Value::as_array) {
            for pair in arr {
                if let Some(p) = pair.as_array() {
                    if let (Some(s), Some(a)) = (p.first().and_then(Value::as_str), p.get(1).and_then(Value::as_str)) {
                        gate.forbid_subject_action(s, a);
                    }
                }
            }
        }
        gate
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ed25519_trust_store_roundtrip_and_tamper_rejection() {
        let (key_id, sk_hex, pk_hex) = ed25519_keygen().unwrap();
        let req = AuthorizationRequest {
            action: "adjust_budget".into(),
            target: "meta:cmp_123".into(),
            amount_minor: 50_000,
            currency: "USD".into(),
            expires_at: "2027-01-01T00:00:00Z".into(),
            payload_digest: "sha256:abc".into(),
            nonce: "n-ed-1".into(),
        };
        let mut rcp = AuthorizationReceipt {
            receipt_id: "rcp-ed-1".into(),
            intent_digest: req.intent_digest(),
            issuer_role: "owner".into(),
            issuer_verified: false, // deliberately false: signature must prove it!
            synthetic_test: false,
            self_signed: false,
            expires_at: "2027-01-01T00:00:00Z".into(),
            issuer_key_id: key_id.clone(),
            signature_hex: String::new(),
        };
        sign_receipt_ed25519(&mut rcp, &sk_hex).unwrap();

        let mut ts = TrustStore::new();
        ts.add_issuer(TrustedIssuer {
            key_id: key_id.clone(),
            public_key_hex: pk_hex,
            role: "owner".into(),
            label: "founder-key".into(),
            revoked: false,
        })
        .unwrap();

        let gate = AuthAndIdempotencyGate::default();
        assert!(gate
            .verify_write_with_trust_store(&req, &rcp, &ts, "2026-12-26T00:00:00Z", true)
            .is_ok());

        // Tamper receipt expiry -> signature fails even if request matches.
        let mut tampered = rcp.clone();
        tampered.expires_at = "2099-01-01T00:00:00Z".into();
        let err = gate
            .verify_write_with_trust_store(&req, &tampered, &ts, "2026-12-26T00:00:00Z", true)
            .unwrap_err();
        assert!(err.iter().any(|e| e.contains("signature verification failed")));

        // Revoke issuer key -> rejected immediately.
        ts.revoke_key(&key_id);
        let err2 = gate
            .verify_write_with_trust_store(&req, &rcp, &ts, "2026-12-26T00:00:00Z", true)
            .unwrap_err();
        assert!(err2.iter().any(|e| e.starts_with("issuer_key_revoked:")));

        // Agent keys cannot enter trust store.
        assert!(ts
            .add_issuer(TrustedIssuer {
                key_id: "ed25519:agent".into(),
                public_key_hex: "00".repeat(32),
                role: "agent".into(),
                label: "bad".into(),
                revoked: false,
            })
            .is_err());
    }
}
