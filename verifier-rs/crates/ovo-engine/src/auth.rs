//! Intent-bound authorization, revocation, and idempotent side-effect ledger.
use ovo_verify_core::{canonical_json, sha256_prefixed};
use serde_json::json;
use std::collections::{BTreeMap, BTreeSet};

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
        if live_mode && !receipt.issuer_verified {
            reasons.push("issuer_not_cryptographically_verified".to_string());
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
}
