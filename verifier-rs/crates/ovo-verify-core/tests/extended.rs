use serde_json::Value;

#[test]
fn extended_vectors_match_python() {
    let path = std::path::PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../conformance/extended-vectors.jsonl");
    let text = std::fs::read_to_string(path).unwrap();
    let mut count = 0;
    for line in text.lines().filter(|line| !line.trim().is_empty()) {
        let vector: Value = serde_json::from_str(line).unwrap();
        let actual = match vector["kind"].as_str().unwrap() {
            "ledger" => ovo_verify_core::ledger::verify(&vector["input"]).unwrap(),
            "usage" => ovo_verify_core::usage::validate_usage(&vector["input"]),
            other => panic!("unknown vector kind {other}"),
        };
        assert_eq!(ovo_verify_core::canonical_json(&actual), ovo_verify_core::canonical_json(&vector["output"]), "vector {}", vector["name"]);
        count += 1;
    }
    assert!(count >= 60, "expected >=60 extended vectors, got {count}");
}
