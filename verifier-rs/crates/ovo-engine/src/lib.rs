pub mod auth;
pub mod contract_audit;
pub mod delivery_gate;
pub mod lineage;
pub mod money;
pub mod scheduler;
pub mod store;
pub mod strategy;

pub use auth::{AuthAndIdempotencyGate, AuthorizationReceipt, AuthorizationRequest, ExecutionStatus};
pub use contract_audit::audit_registry;
pub use delivery_gate::{check_delivery, GateOptions};
pub use lineage::build_lineage_report;
pub use money::{Money, MultiCurrencyTotals};
pub use scheduler::{run_dag, DagNode, NodeOutcome};
pub use store::{atomic_write, ArtifactStore, WalLog};
pub use strategy::{
    ActionNode, ConflictFinding, DecisionSession, ExperienceCard, ExperienceLibrary,
    ParsedIntent, PlanProposal, RetrievalResult, SessionState, TradeoffNote,
};
