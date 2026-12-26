//! Compile-time embedding of `contracts/family-schemas.json` and all `contracts/*.schema.json`
//! so the single `ovo` binary validates all 881 schemas & 50 JSON Schemas even when moved
//! to an isolated empty directory with zero repo files present.
use std::env;
use std::fs;
use std::path::PathBuf;

fn main() {
    let manifest_dir = PathBuf::from(env::var("CARGO_MANIFEST_DIR").unwrap());
    let contracts_dir = manifest_dir.join("../../../contracts");
    println!("cargo:rerun-if-changed={}", contracts_dir.display());

    let mut schema_files: Vec<(String, String)> = Vec::new();
    if let Ok(rd) = fs::read_dir(&contracts_dir) {
        let mut names: Vec<String> = rd
            .flatten()
            .filter_map(|e| {
                let p = e.path();
                if p.is_file() {
                    let name = e.file_name().to_string_lossy().to_string();
                    if name.ends_with(".schema.json") {
                        return Some(name);
                    }
                }
                None
            })
            .collect();
        names.sort();
        for name in names {
            let full = contracts_dir.join(&name);
            println!("cargo:rerun-if-changed={}", full.display());
            if let Ok(content) = fs::read_to_string(&full) {
                schema_files.push((name, content));
            }
        }
    }

    let reg_path = contracts_dir.join("family-schemas.json");
    println!("cargo:rerun-if-changed={}", reg_path.display());
    let reg_content = fs::read_to_string(&reg_path).unwrap_or_else(|_| "{}".to_string());

    let mut code = String::new();
    code.push_str("pub const EMBEDDED_FAMILY_SCHEMAS: &str = ");
    code.push_str(&format!("{:?}", reg_content));
    code.push_str(";\n\n");
    code.push_str("pub fn embedded_contract_schema(file_name: &str) -> Option<&'static str> {\n");
    code.push_str("    match file_name {\n");
    for (name, content) in &schema_files {
        code.push_str(&format!("        {:?} => Some({:?}),\n", name, content));
    }
    code.push_str("        _ => None,\n");
    code.push_str("    }\n}\n\n");
    code.push_str(&format!(
        "pub const EMBEDDED_SCHEMA_FILE_COUNT: usize = {};\n",
        schema_files.len()
    ));

    let out_dir = PathBuf::from(env::var("OUT_DIR").unwrap());
    fs::write(out_dir.join("embedded_contracts.rs"), code).expect("write embedded_contracts.rs");
}
