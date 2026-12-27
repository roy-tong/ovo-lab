//! Rational frame-exact TimeBase, bounded cut-plan builder, spherical
//! equirectangular <-> rectilinear reprojection math kernel, native hardware
//! `AVFoundation`/`VideoToolbox` MP4 transcode pipeline, and multi-host NLE exporters.
pub mod nle;
pub mod reproject;

pub use nle::{
    export_nle_project, generate_synthetic_equirect_mp4, probe_mp4_file,
    render_segmented_with_resume, transcode_reproject_mp4, verify_nle_readback,
};
pub use reproject::{
    decode_ppm_p6, encode_ppm_p6, equirect_uv_to_ray, interpolate_camera_pose,
    project_pixel_to_uv, project_probe_report, ray_to_equirect_uv, reproject_frame_rgb,
    sample_bilinear_rgb, seam_discontinuity_score, wrap_angle_deg, CameraKeyframe, CameraPose,
    Quat, Vec3,
};

use serde_json::{json, Value};
use std::collections::BTreeSet;

pub const MIN_HFOV_DEG: f64 = 45.0;
pub const MAX_HFOV_DEG: f64 = 120.0;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct TimeBase {
    pub num: i64,
    pub den: i64,
}

impl TimeBase {
    pub fn frame_to_ns(self, frame: i64) -> i128 {
        (frame as i128) * 1_000_000_000_i128 * (self.num as i128) / (self.den as i128)
    }

    pub fn ns_to_frame_rounded(self, ns: i128) -> i64 {
        let num = ns * (self.den as i128);
        let den = 1_000_000_000_i128 * (self.num as i128);
        if den == 0 {
            return 0;
        }
        ((num + den / 2) / den) as i64
    }
}

#[derive(Debug, Clone)]
pub struct CutSegment {
    pub id: String,
    pub start_ms: u64,
    pub end_ms: u64,
    pub hfov_deg: f64,
}

pub fn build_cut_plan(segments: &[CutSegment], reject_ids: &BTreeSet<String>) -> Value {
    let mut kept = Vec::new();
    let mut dropped = Vec::new();

    for seg in segments {
        if !seg.id.is_empty() && reject_ids.contains(&seg.id) {
            dropped.push(json!({"id": seg.id, "reason": "in_reject_list"}));
            continue;
        }
        if seg.end_ms <= seg.start_ms {
            dropped.push(json!({"id": seg.id, "reason": "invalid_duration"}));
            continue;
        }
        let clamped = seg.hfov_deg.clamp(MIN_HFOV_DEG, MAX_HFOV_DEG);
        let mut row = json!({
            "id": seg.id,
            "start_ms": seg.start_ms,
            "end_ms": seg.end_ms,
            "hfov_deg": clamped,
        });
        if (clamped - seg.hfov_deg).abs() > f64::EPSILON {
            row.as_object_mut()
                .unwrap()
                .insert("hfov_clamped_from".to_string(), json!(seg.hfov_deg));
        }
        kept.push(row);
    }

    json!({
        "mode": "auto_cut_plan",
        "kept_count": kept.len(),
        "dropped_count": dropped.len(),
        "hfov_bounds_deg": [MIN_HFOV_DEG, MAX_HFOV_DEG],
        "kept": kept,
        "dropped": dropped,
        "render_executed": false,
    })
}
