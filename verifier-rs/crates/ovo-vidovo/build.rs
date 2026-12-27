use std::env;
use std::fs;
use std::path::PathBuf;

fn main() {
    let target_os = env::var("CARGO_CFG_TARGET_OS").unwrap_or_default();
    if target_os == "macos" {
        let manifest_dir = PathBuf::from(env::var("CARGO_MANIFEST_DIR").unwrap());
        let out_dir = PathBuf::from(env::var("OUT_DIR").unwrap());
        let objc_src = manifest_dir.join("csrc/av_bridge.m");
        println!("cargo:rerun-if-changed={}", objc_src.display());

        let obj_path = out_dir.join("av_bridge.o");
        let lib_path = out_dir.join("libav_bridge.a");
        let st = std::process::Command::new("clang")
            .args([
                "-O3",
                "-fobjc-arc",
                "-c",
                objc_src.to_str().unwrap(),
                "-o",
                obj_path.to_str().unwrap(),
            ])
            .status()
            .expect("invoke clang for av_bridge.m");
        assert!(st.success(), "clang failed compiling av_bridge.m");

        let _ = fs::remove_file(&lib_path);
        let ar_st = std::process::Command::new("ar")
            .args([
                "crs",
                lib_path.to_str().unwrap(),
                obj_path.to_str().unwrap(),
            ])
            .status()
            .expect("invoke ar for libav_bridge.a");
        assert!(ar_st.success(), "ar failed creating libav_bridge.a");

        println!("cargo:rustc-link-search=native={}", out_dir.display());
        println!("cargo:rustc-link-lib=static=av_bridge");
        println!("cargo:rustc-link-lib=framework=Foundation");
        println!("cargo:rustc-link-lib=framework=AVFoundation");
        println!("cargo:rustc-link-lib=framework=CoreMedia");
        println!("cargo:rustc-link-lib=framework=CoreVideo");
        println!("cargo:rustc-link-lib=framework=CoreGraphics");
        println!("cargo:rustc-link-lib=framework=Accelerate");
    }
}
