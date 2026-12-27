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

    // On macOS, compile the native NaturalLanguage.framework neural word-embedding & morphological
    // word-segmentation C-ABI bridge directly via system clang + ar (zero extra Cargo crates).
    let target_os = env::var("CARGO_CFG_TARGET_OS").unwrap_or_default();
    if target_os == "macos" {
        let objc_src = manifest_dir.join("csrc/nl_bridge.m");
        println!("cargo:rerun-if-changed={}", objc_src.display());
        let obj_path = out_dir.join("nl_bridge.o");
        let lib_path = out_dir.join("libnl_bridge.a");
        let status = std::process::Command::new("clang")
            .args([
                "-O3",
                "-fobjc-arc",
                "-c",
                objc_src.to_str().unwrap(),
                "-o",
                obj_path.to_str().unwrap(),
            ])
            .status()
            .expect("invoke clang for nl_bridge.m");
        assert!(status.success(), "clang failed compiling nl_bridge.m");

        let _ = fs::remove_file(&lib_path);
        let ar_status = std::process::Command::new("ar")
            .args([
                "crs",
                lib_path.to_str().unwrap(),
                obj_path.to_str().unwrap(),
            ])
            .status()
            .expect("invoke ar for libnl_bridge.a");
        assert!(ar_status.success(), "ar failed creating libnl_bridge.a");

        println!("cargo:rustc-link-search=native={}", out_dir.display());
        println!("cargo:rustc-link-lib=static=nl_bridge");
        println!("cargo:rustc-link-lib=framework=Foundation");
        println!("cargo:rustc-link-lib=framework=NaturalLanguage");
    }
}
