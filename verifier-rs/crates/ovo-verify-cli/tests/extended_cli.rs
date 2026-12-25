use std::io::Write;
use std::process::{Command, Stdio};

#[test]
fn cli_replays_extended_vectors_via_stdin() {
    let path = std::path::PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../conformance/extended-vectors.jsonl");
    let text = std::fs::read_to_string(path).unwrap();
    let mut checked = 0;
    for line in text.lines().take(16) {
        let vector: serde_json::Value = serde_json::from_str(line).unwrap();
        let command = vector["kind"].as_str().unwrap();
        let mut child = Command::new(env!("CARGO_BIN_EXE_ovo-verify"))
            .arg(command).arg("-").stdin(Stdio::piped()).stdout(Stdio::piped())
            .spawn().unwrap();
        child.stdin.as_mut().unwrap().write_all(vector["input"].to_string().as_bytes()).unwrap();
        let output = child.wait_with_output().unwrap();
        let expected_code = if vector["output"]["status"] == "PASS" { 0 } else { 1 };
        assert_eq!(output.status.code(), Some(expected_code));
        let actual: serde_json::Value = serde_json::from_slice(&output.stdout).unwrap();
        assert_eq!(actual, vector["output"], "vector {}", vector["name"]);
        checked += 1;
    }
    assert_eq!(checked, 16);
}
