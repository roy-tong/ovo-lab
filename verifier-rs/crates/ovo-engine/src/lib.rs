pub mod auth;
pub mod contract_audit;
pub mod deep_schema;
pub mod delivery_gate;
pub mod lineage;
pub mod migrate;
pub mod money;
pub mod neural_embed;
pub mod proof_export;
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
pub use deep_schema::validate_against_schema;
pub use delivery_gate::{check_delivery, GateOptions};
pub use lineage::build_lineage_report;
#[cfg(all(feature = "sqlite", unix))]
pub use migrate::migrate_workspace_to_sqlite;
pub use money::{currency_scale, Money, MultiCurrencyTotals};
pub use neural_embed::{
    active_backend_name as active_embedding_backend, backend_diagnostics as embedding_diagnostics,
    segment_morphological_words, MultiAspectNeuralIndex,
};
pub use proof_export::{export_product_proof_bundle_dir, export_product_proof_pack};
pub use scheduler::{run_dag, DagNode, NodeOutcome};
#[cfg(all(feature = "sqlite", unix))]
pub use sqlite_store::{sqlite_version, IdempotencyClaim, SqliteStore};
pub use store::{atomic_write, ArtifactStore, WalLog};
pub use strategy::{
    canonical_card_slug, canonical_product_domain, ingest_natural_language_experience,
    matches_product_filter, windows_overlap, ActionNode, ConflictFinding, DecisionSession,
    ExperienceCard, ExperienceLibrary, ParsedIntent, PlanProposal, RetrievalResult, SessionState,
    StructuredQuery, TradeoffNote,
};
pub use vector::{extract_hybrid_tokens, hash_embed, HybridHit, HybridIndex};
