pub mod auth;
pub mod contract_audit;
pub mod delivery_gate;
pub mod lineage;
pub mod money;
pub mod scheduler;
pub mod sqlite_store;
pub mod store;
pub mod strategy;
pub mod vector;

pub use auth::{
    ed25519_keygen, format_unix_utc, sign_receipt_ed25519, utc_now_iso8601, verify_receipt_ed25519,
    AuthAndIdempotencyGate, AuthorizationReceipt, AuthorizationRequest, ExecutionStatus,
    TrustStore, TrustedIssuer,
};
pub use contract_audit::audit_registry;
pub use delivery_gate::{check_delivery, GateOptions};
pub use lineage::build_lineage_report;
pub use money::{Money, MultiCurrencyTotals};
pub use scheduler::{run_dag, DagNode, NodeOutcome};
#[cfg(all(feature = "sqlite", unix))]
pub use sqlite_store::{sqlite_version, SqliteStore};
pub use store::{atomic_write, ArtifactStore, WalLog};
pub use strategy::{
    canonical_card_slug, windows_overlap, ActionNode, ConflictFinding, DecisionSession,
    ExperienceCard, ExperienceLibrary, ParsedIntent, PlanProposal, RetrievalResult, SessionState,
    TradeoffNote,
};
pub use vector::{extract_hybrid_tokens, hash_embed, HybridHit, HybridIndex};
