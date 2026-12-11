//! The 21 document contracts, embedded at compile time.
//!
//! The Python implementation resolves `contracts/*.schema.json` at runtime and
//! fails when the directory is missing. Embedding removes that failure mode:
//! the verifier binary and the wasm module carry their contracts with them.

pub const BUNDLE_SCHEMA: &str = "ovo.acceptance-bundle/1";
pub const TASK_SCHEMA: &str = "ovo.task-contract/1";
pub const TASK_STATE_SCHEMA: &str = "ovo.task-state/1";
pub const TRACE_SCHEMA: &str = "ovo.execution-trace/1";
pub const LEDGER_SCHEMA: &str = "ovo.evidence-ledger/1";
pub const ACCEPTANCE_SCHEMA: &str = "ovo.acceptance-record/1";
pub const ESCALATION_SCHEMA: &str = "ovo.escalation-record/1";
pub const AGENT_E2E_SCHEMA: &str = "ovo.agent-e2e-run/1";
pub const RESULT_RECEIPT_SCHEMA: &str = "ovo.result-receipt/1";
pub const DELEGATED_TASK_SCHEMA: &str = "ovo.delegated-task/1";
pub const SERVICE_CAPABILITY_SCHEMA: &str = "ovo.service-capability/1";
pub const EXPERIMENT_SCHEMA: &str = "ovo.experiment-contract/1";
pub const TASK_RESULT_SCHEMA: &str = "ovo.task-result/1";
pub const EVAL_SCENARIO_SCHEMA: &str = "ovo.eval-scenario/1";
pub const EVAL_RUN_SCHEMA: &str = "ovo.eval-run/1";
pub const EVAL_DATASET_SCHEMA: &str = "ovo.eval-dataset/1";
pub const CAPABILITY_USAGE_V2_SCHEMA: &str = "ovo.capability-usage/2";
pub const TELEMETRY_BATCH_SCHEMA: &str = "ovo.telemetry-batch/1";
pub const TELEMETRY_CONSENT_SCHEMA: &str = "ovo.telemetry-consent/1";
pub const FEEDBACK_EVENT_SCHEMA: &str = "ovo.feedback-event/1";
pub const DIAGNOSTIC_BUNDLE_SCHEMA: &str = "ovo.diagnostic-bundle/1";
pub const PARTNER_CONSENT_SCHEMA: &str = "ovo.partner-consent/1";

pub const PROOF_SCHEMA: &str = "ovo.proof/1";
pub const CHECKS_SCHEMA: &str = "ovo.proof-checks/1";
pub const REPLAY_SCHEMA: &str = "ovo.replay-manifest/1";

pub const KINDS: [&str; 21] = [
    "task",
    "task_state",
    "trace",
    "evidence",
    "acceptance",
    "escalation",
    "agent_e2e",
    "result_receipt",
    "delegated_task",
    "service_capability",
    "experiment",
    "task_result",
    "eval_scenario",
    "eval_run",
    "eval_dataset",
    "capability_usage_v2",
    "telemetry_batch",
    "telemetry_consent",
    "feedback_event",
    "diagnostic_bundle",
    "partner_consent",
];

/// kind -> schema URI, in the order the Python `KIND_BY_SCHEMA` declares.
pub fn schema_id(kind: &str) -> Option<&'static str> {
    Some(match kind {
        "task" => TASK_SCHEMA,
        "task_state" => TASK_STATE_SCHEMA,
        "trace" => TRACE_SCHEMA,
        "evidence" => LEDGER_SCHEMA,
        "acceptance" => ACCEPTANCE_SCHEMA,
        "escalation" => ESCALATION_SCHEMA,
        "agent_e2e" => AGENT_E2E_SCHEMA,
        "result_receipt" => RESULT_RECEIPT_SCHEMA,
        "delegated_task" => DELEGATED_TASK_SCHEMA,
        "service_capability" => SERVICE_CAPABILITY_SCHEMA,
        "experiment" => EXPERIMENT_SCHEMA,
        "task_result" => TASK_RESULT_SCHEMA,
        "eval_scenario" => EVAL_SCENARIO_SCHEMA,
        "eval_run" => EVAL_RUN_SCHEMA,
        "eval_dataset" => EVAL_DATASET_SCHEMA,
        "capability_usage_v2" => CAPABILITY_USAGE_V2_SCHEMA,
        "telemetry_batch" => TELEMETRY_BATCH_SCHEMA,
        "telemetry_consent" => TELEMETRY_CONSENT_SCHEMA,
        "feedback_event" => FEEDBACK_EVENT_SCHEMA,
        "diagnostic_bundle" => DIAGNOSTIC_BUNDLE_SCHEMA,
        "partner_consent" => PARTNER_CONSENT_SCHEMA,
        _ => return None,
    })
}

/// schema URI -> kind.
pub fn kind_of(schema: &str) -> Option<&'static str> {
    KINDS
        .iter()
        .copied()
        .find(|kind| schema_id(kind) == Some(schema))
}

pub const TASK_JSON: &str = include_str!("../../../../contracts/task-contract.schema.json");
pub const TASK_STATE_JSON: &str = include_str!("../../../../contracts/task-state.schema.json");
pub const TRACE_JSON: &str = include_str!("../../../../contracts/execution-trace.schema.json");
pub const LEDGER_JSON: &str = include_str!("../../../../contracts/evidence-ledger.schema.json");
pub const ACCEPTANCE_JSON: &str =
    include_str!("../../../../contracts/acceptance-record.schema.json");
pub const ESCALATION_JSON: &str =
    include_str!("../../../../contracts/escalation-record.schema.json");
pub const AGENT_E2E_JSON: &str = include_str!("../../../../contracts/agent-e2e-run.schema.json");
pub const RESULT_RECEIPT_JSON: &str =
    include_str!("../../../../contracts/result-receipt.schema.json");
pub const DELEGATED_TASK_JSON: &str =
    include_str!("../../../../contracts/delegated-task.schema.json");
pub const SERVICE_CAPABILITY_JSON: &str =
    include_str!("../../../../contracts/service-capability.schema.json");
pub const EXPERIMENT_JSON: &str =
    include_str!("../../../../contracts/experiment-contract.schema.json");
pub const TASK_RESULT_JSON: &str = include_str!("../../../../contracts/task-result.schema.json");
pub const EVAL_SCENARIO_JSON: &str =
    include_str!("../../../../contracts/eval-scenario.schema.json");
pub const EVAL_RUN_JSON: &str = include_str!("../../../../contracts/eval-run.schema.json");
pub const EVAL_DATASET_JSON: &str = include_str!("../../../../contracts/eval-dataset.schema.json");
pub const CAPABILITY_USAGE_V2_JSON: &str =
    include_str!("../../../../contracts/capability-usage-v2.schema.json");
pub const TELEMETRY_BATCH_JSON: &str =
    include_str!("../../../../contracts/telemetry-batch.schema.json");
pub const TELEMETRY_CONSENT_JSON: &str =
    include_str!("../../../../contracts/telemetry-consent.schema.json");
pub const FEEDBACK_EVENT_JSON: &str =
    include_str!("../../../../contracts/feedback-event.schema.json");
pub const DIAGNOSTIC_BUNDLE_JSON: &str =
    include_str!("../../../../contracts/diagnostic-bundle.schema.json");
pub const PARTNER_CONSENT_JSON: &str =
    include_str!("../../../../contracts/partner-consent.schema.json");

/// Raw schema text for a document kind.
pub fn schema_text(kind: &str) -> Option<&'static str> {
    Some(match kind {
        "task" => TASK_JSON,
        "task_state" => TASK_STATE_JSON,
        "trace" => TRACE_JSON,
        "evidence" => LEDGER_JSON,
        "acceptance" => ACCEPTANCE_JSON,
        "escalation" => ESCALATION_JSON,
        "agent_e2e" => AGENT_E2E_JSON,
        "result_receipt" => RESULT_RECEIPT_JSON,
        "delegated_task" => DELEGATED_TASK_JSON,
        "service_capability" => SERVICE_CAPABILITY_JSON,
        "experiment" => EXPERIMENT_JSON,
        "task_result" => TASK_RESULT_JSON,
        "eval_scenario" => EVAL_SCENARIO_JSON,
        "eval_run" => EVAL_RUN_JSON,
        "eval_dataset" => EVAL_DATASET_JSON,
        "capability_usage_v2" => CAPABILITY_USAGE_V2_JSON,
        "telemetry_batch" => TELEMETRY_BATCH_JSON,
        "telemetry_consent" => TELEMETRY_CONSENT_JSON,
        "feedback_event" => FEEDBACK_EVENT_JSON,
        "diagnostic_bundle" => DIAGNOSTIC_BUNDLE_JSON,
        "partner_consent" => PARTNER_CONSENT_JSON,
        _ => return None,
    })
}
