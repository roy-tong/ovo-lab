//! Pure-Rust spherical equirectangular <-> rectilinear reprojection math kernel.
//! Provides SO(3) camera rotation, quaternion SLERP keyframe interpolation,
//! antimeridian-wrapping bilinear RGB sampling, seam discontinuity metric, and
//! zero-dependency PPM P6 frame I/O.
use crate::{MAX_HFOV_DEG, MIN_HFOV_DEG};
use serde_json::{json, Value};
use std::f64::consts::{FRAC_PI_2, PI};

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Vec3 {
    pub x: f64,
    pub y: f64,
    pub z: f64,
}

impl Vec3 {
    pub fn new(x: f64, y: f64, z: f64) -> Self {
        Self { x, y, z }
    }

    pub fn dot(self, other: Self) -> f64 {
        self.x * other.x + self.y * other.y + self.z * other.z
    }

    pub fn len(self) -> f64 {
        self.dot(self).sqrt()
    }

    pub fn normalize(self) -> Self {
        let l = self.len();
        if l == 0.0 {
            Self::new(0.0, 0.0, 1.0)
        } else {
            Self::new(self.x / l, self.y / l, self.z / l)
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Quat {
    pub w: f64,
    pub x: f64,
    pub y: f64,
    pub z: f64,
}

impl Quat {
    pub fn identity() -> Self {
        Self { w: 1.0, x: 0.0, y: 0.0, z: 0.0 }
    }

    pub fn normalize(self) -> Self {
        let n = (self.w * self.w + self.x * self.x + self.y * self.y + self.z * self.z).sqrt();
        if n == 0.0 {
            Self::identity()
        } else {
            Self {
                w: self.w / n,
                x: self.x / n,
                y: self.y / n,
                z: self.z / n,
            }
        }
    }

    pub fn mul(self, rhs: Self) -> Self {
        Self {
            w: self.w * rhs.w - self.x * rhs.x - self.y * rhs.y - self.z * rhs.z,
            x: self.w * rhs.x + self.x * rhs.w + self.y * rhs.z - self.z * rhs.y,
            y: self.w * rhs.y - self.x * rhs.z + self.y * rhs.w + self.z * rhs.x,
            z: self.w * rhs.z + self.x * rhs.y - self.y * rhs.x + self.z * rhs.w,
        }
    }

    pub fn from_axis_angle(axis: Vec3, rad: f64) -> Self {
        let a = axis.normalize();
        let half = rad * 0.5;
        let s = half.sin();
        Self {
            w: half.cos(),
            x: a.x * s,
            y: a.y * s,
            z: a.z * s,
        }
        .normalize()
    }

    /// Build camera-to-world rotation from intrinsic Y (yaw) -> X (pitch) -> Z (roll).
    /// Convention: +Z forward, +X right, +Y up.
    pub fn from_ypr_deg(yaw_deg: f64, pitch_deg: f64, roll_deg: f64) -> Self {
        let qy = Self::from_axis_angle(Vec3::new(0.0, 1.0, 0.0), yaw_deg.to_radians());
        let qx = Self::from_axis_angle(Vec3::new(1.0, 0.0, 0.0), -pitch_deg.to_radians());
        let qz = Self::from_axis_angle(Vec3::new(0.0, 0.0, 1.0), roll_deg.to_radians());
        qy.mul(qx).mul(qz).normalize()
    }

    pub fn rotate_vec(self, v: Vec3) -> Vec3 {
        let qv = Self { w: 0.0, x: v.x, y: v.y, z: v.z };
        let conj = Self { w: self.w, x: -self.x, y: -self.y, z: -self.z };
        let r = self.mul(qv).mul(conj);
        Vec3::new(r.x, r.y, r.z)
    }

    /// Shortest-arc spherical linear interpolation (SLERP).
    pub fn slerp(self, mut other: Self, t: f64) -> Self {
        let t = t.clamp(0.0, 1.0);
        let mut dot = self.w * other.w + self.x * other.x + self.y * other.y + self.z * other.z;
        if dot < 0.0 {
            dot = -dot;
            other = Self {
                w: -other.w,
                x: -other.x,
                y: -other.y,
                z: -other.z,
            };
        }
        if dot > 0.9995 {
            return Self {
                w: self.w + t * (other.w - self.w),
                x: self.x + t * (other.x - self.x),
                y: self.y + t * (other.y - self.y),
                z: self.z + t * (other.z - self.z),
            }
            .normalize();
        }
        let theta_0 = dot.clamp(-1.0, 1.0).acos();
        let theta = theta_0 * t;
        let sin_theta = theta.sin();
        let sin_theta_0 = theta_0.sin();
        let s0 = theta.cos() - dot * sin_theta / sin_theta_0;
        let s1 = sin_theta / sin_theta_0;
        Self {
            w: s0 * self.w + s1 * other.w,
            x: s0 * self.x + s1 * other.x,
            y: s0 * self.y + s1 * other.y,
            z: s0 * self.z + s1 * other.z,
        }
        .normalize()
    }
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct CameraPose {
    pub yaw_deg: f64,
    pub pitch_deg: f64,
    pub roll_deg: f64,
    pub hfov_deg: f64,
}

impl CameraPose {
    pub fn clamped(self) -> Self {
        Self {
            yaw_deg: wrap_angle_deg(self.yaw_deg),
            pitch_deg: self.pitch_deg.clamp(-89.9, 89.9),
            roll_deg: wrap_angle_deg(self.roll_deg),
            hfov_deg: self.hfov_deg.clamp(MIN_HFOV_DEG, MAX_HFOV_DEG),
        }
    }

    pub fn rotation(self) -> Quat {
        Quat::from_ypr_deg(self.yaw_deg, self.pitch_deg, self.roll_deg)
    }

    pub fn vfov_deg(self, out_w: usize, out_h: usize) -> f64 {
        let hfov_rad = self.hfov_deg.clamp(MIN_HFOV_DEG, MAX_HFOV_DEG).to_radians();
        let aspect = (out_h.max(1) as f64) / (out_w.max(1) as f64);
        (2.0 * ((hfov_rad * 0.5).tan() * aspect).atan()).to_degrees()
    }
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct CameraKeyframe {
    pub time_ms: u64,
    pub pose: CameraPose,
}

pub fn wrap_angle_deg(deg: f64) -> f64 {
    let mut a = (deg + 180.0).rem_euclid(360.0) - 180.0;
    if a == -180.0 && deg > 0.0 {
        a = 180.0;
    }
    a
}

/// Convert a unit world ray (`+Z` forward, `+X` right, `+Y` up) into normalized
/// equirectangular UV coordinates in `[0, 1) x [0, 1]`.
/// `u = 0.5, v = 0.5` corresponds to `+Z` (yaw=0, pitch=0).
pub fn ray_to_equirect_uv(ray: Vec3) -> (f64, f64) {
    let r = ray.normalize();
    let lon = r.x.atan2(r.z); // [-pi, pi]
    let lat = r.y.clamp(-1.0, 1.0).asin(); // [-pi/2, pi/2]
    let u = (0.5 + lon / (2.0 * PI)).rem_euclid(1.0);
    let v = (0.5 - lat / PI).clamp(0.0, 1.0);
    (u, v)
}

/// Inverse of `ray_to_equirect_uv`.
pub fn equirect_uv_to_ray(u: f64, v: f64) -> Vec3 {
    let lon = (u.rem_euclid(1.0) - 0.5) * 2.0 * PI;
    let lat = (0.5 - v.clamp(0.0, 1.0)) * PI;
    let lat_c = lat.clamp(-FRAC_PI_2, FRAC_PI_2);
    let cos_lat = lat_c.cos();
    Vec3::new(cos_lat * lon.sin(), lat_c.sin(), cos_lat * lon.cos()).normalize()
}

/// Project an output pixel `(px, py)` through a rectilinear pinhole camera into
/// equirectangular UV coordinates.
pub fn project_pixel_to_uv(
    px: f64,
    py: f64,
    out_w: usize,
    out_h: usize,
    pose: CameraPose,
) -> (f64, f64) {
    let p = pose.clamped();
    let f = (out_w.max(1) as f64 * 0.5) / (p.hfov_deg.to_radians() * 0.5).tan();
    let cx = out_w as f64 * 0.5;
    let cy = out_h as f64 * 0.5;
    // Camera space: +X right, +Y up, +Z forward
    let cam_ray = Vec3::new(px + 0.5 - cx, -(py + 0.5 - cy), f).normalize();
    let world_ray = p.rotation().rotate_vec(cam_ray);
    ray_to_equirect_uv(world_ray)
}

/// Bilinear RGB sampling on an equirectangular buffer with horizontal antimeridian
/// wraparound and vertical pole clamping.
pub fn sample_bilinear_rgb(src: &[u8], src_w: usize, src_h: usize, u: f64, v: f64) -> [u8; 3] {
    if src_w == 0 || src_h == 0 || src.len() < src_w * src_h * 3 {
        return [0, 0, 0];
    }
    let gx = u.rem_euclid(1.0) * (src_w as f64) - 0.5;
    let gy = (v.clamp(0.0, 1.0) * (src_h as f64 - 1.0)).clamp(0.0, src_h as f64 - 1.0);

    let x0 = gx.floor() as isize;
    let y0 = gy.floor() as usize;
    let y1 = (y0 + 1).min(src_h - 1);
    let fx = gx - gx.floor();
    let fy = gy - y0 as f64;

    let wrap_x = |x: isize| -> usize { x.rem_euclid(src_w as isize) as usize };
    let wx0 = wrap_x(x0);
    let wx1 = wrap_x(x0 + 1);

    let px = |x: usize, y: usize| -> [f64; 3] {
        let idx = (y * src_w + x) * 3;
        [src[idx] as f64, src[idx + 1] as f64, src[idx + 2] as f64]
    };
    let c00 = px(wx0, y0);
    let c10 = px(wx1, y0);
    let c01 = px(wx0, y1);
    let c11 = px(wx1, y1);

    let mut out = [0u8; 3];
    for ch in 0..3 {
        let top = c00[ch] * (1.0 - fx) + c10[ch] * fx;
        let bot = c01[ch] * (1.0 - fx) + c11[ch] * fx;
        let val = top * (1.0 - fy) + bot * fy;
        out[ch] = val.round().clamp(0.0, 255.0) as u8;
    }
    out
}

/// Reproject an entire RGB24 equirectangular frame into a rectilinear pinhole frame.
pub fn reproject_frame_rgb(
    src: &[u8],
    src_w: usize,
    src_h: usize,
    out_w: usize,
    out_h: usize,
    pose: CameraPose,
) -> Result<Vec<u8>, String> {
    if src_w == 0 || src_h == 0 || out_w == 0 || out_h == 0 {
        return Err("image dimensions must be positive".into());
    }
    if src.len() != src_w * src_h * 3 {
        return Err(format!(
            "source buffer length {} does not match {}x{}x3 ({})",
            src.len(),
            src_w,
            src_h,
            src_w * src_h * 3
        ));
    }
    let p = pose.clamped();
    let rot = p.rotation();
    let f = (out_w as f64 * 0.5) / (p.hfov_deg.to_radians() * 0.5).tan();
    let cx = out_w as f64 * 0.5;
    let cy = out_h as f64 * 0.5;

    let mut out = vec![0u8; out_w * out_h * 3];
    for y in 0..out_h {
        let dy = -(y as f64 + 0.5 - cy);
        for x in 0..out_w {
            let dx = x as f64 + 0.5 - cx;
            let cam_ray = Vec3::new(dx, dy, f).normalize();
            let world_ray = rot.rotate_vec(cam_ray);
            let (u, v) = ray_to_equirect_uv(world_ray);
            let rgb = sample_bilinear_rgb(src, src_w, src_h, u, v);
            let idx = (y * out_w + x) * 3;
            out[idx] = rgb[0];
            out[idx + 1] = rgb[1];
            out[idx + 2] = rgb[2];
        }
    }
    Ok(out)
}

/// Measure mean absolute RGB discontinuity across the `x = width-1` <-> `x = 0` seam.
/// Returns a value in `[0.0, 255.0]`; lower indicates a cleaner 360 stitch seam.
pub fn seam_discontinuity_score(src: &[u8], src_w: usize, src_h: usize) -> f64 {
    if src_w < 2 || src_h == 0 || src.len() < src_w * src_h * 3 {
        return 0.0;
    }
    let mut sum = 0.0_f64;
    for y in 0..src_h {
        let l = (y * src_w) * 3;
        let r = (y * src_w + (src_w - 1)) * 3;
        sum += (src[l] as f64 - src[r] as f64).abs();
        sum += (src[l + 1] as f64 - src[r + 1] as f64).abs();
        sum += (src[l + 2] as f64 - src[r + 2] as f64).abs();
    }
    sum / ((src_h * 3) as f64)
}

/// Quaternion-SLERP interpolate camera pose across time-ordered keyframes.
pub fn interpolate_camera_pose(keyframes: &[CameraKeyframe], time_ms: u64) -> Option<(Quat, f64)> {
    if keyframes.is_empty() {
        return None;
    }
    if time_ms <= keyframes[0].time_ms {
        let p = keyframes[0].pose.clamped();
        return Some((p.rotation(), p.hfov_deg));
    }
    let last = keyframes.last().unwrap();
    if time_ms >= last.time_ms {
        let p = last.pose.clamped();
        return Some((p.rotation(), p.hfov_deg));
    }
    for win in keyframes.windows(2) {
        let a = win[0];
        let b = win[1];
        if time_ms >= a.time_ms && time_ms <= b.time_ms {
            let span = (b.time_ms.saturating_sub(a.time_ms)) as f64;
            let raw_t = if span == 0.0 {
                0.0
            } else {
                (time_ms - a.time_ms) as f64 / span
            };
            // Smoothstep easing for cinematic camera moves.
            let t = raw_t * raw_t * (3.0 - 2.0 * raw_t);
            let pa = a.pose.clamped();
            let pb = b.pose.clamped();
            let q = pa.rotation().slerp(pb.rotation(), t);
            let hfov = pa.hfov_deg + (pb.hfov_deg - pa.hfov_deg) * t;
            return Some((q, hfov.clamp(MIN_HFOV_DEG, MAX_HFOV_DEG)));
        }
    }
    None
}

/// Zero-dependency binary PPM (`P6`) encoder for frame verification.
pub fn encode_ppm_p6(rgb: &[u8], w: usize, h: usize) -> Result<Vec<u8>, String> {
    if rgb.len() != w * h * 3 {
        return Err("RGB buffer length mismatch".into());
    }
    let mut out = format!("P6\n{w} {h}\n255\n").into_bytes();
    out.extend_from_slice(rgb);
    Ok(out)
}

/// Zero-dependency binary PPM (`P6`) decoder (supports `#` comments).
pub fn decode_ppm_p6(bytes: &[u8]) -> Result<(usize, usize, Vec<u8>), String> {
    let mut i = 0usize;
    let mut tokens: Vec<&str> = Vec::with_capacity(4);
    while tokens.len() < 4 {
        while i < bytes.len() && bytes[i].is_ascii_whitespace() {
            i += 1;
        }
        if i < bytes.len() && bytes[i] == b'#' {
            while i < bytes.len() && bytes[i] != b'\n' {
                i += 1;
            }
            continue;
        }
        let start = i;
        while i < bytes.len() && !bytes[i].is_ascii_whitespace() {
            i += 1;
        }
        if start == i {
            return Err("truncated PPM header".into());
        }
        let tok = std::str::from_utf8(&bytes[start..i]).map_err(|_| "invalid PPM header UTF-8")?;
        tokens.push(tok);
    }
    if tokens[0] != "P6" {
        return Err(format!("unsupported PPM magic: {}", tokens[0]));
    }
    let w: usize = tokens[1].parse().map_err(|_| "invalid PPM width")?;
    let h: usize = tokens[2].parse().map_err(|_| "invalid PPM height")?;
    let maxval: usize = tokens[3].parse().map_err(|_| "invalid PPM maxval")?;
    if maxval != 255 {
        return Err("only 8-bit PPM (maxval=255) supported".into());
    }
    if i < bytes.len() && bytes[i].is_ascii_whitespace() {
        i += 1;
    }
    let expected = w.checked_mul(h).and_then(|n| n.checked_mul(3)).ok_or("PPM size overflow")?;
    if bytes.len() - i < expected {
        return Err("truncated PPM pixel data".into());
    }
    Ok((w, h, bytes[i..i + expected].to_vec()))
}

/// Produce a deterministic JSON projection report for a pose + output geometry.
pub fn project_probe_report(out_w: usize, out_h: usize, pose: CameraPose) -> Value {
    let p = pose.clamped();
    let center = project_pixel_to_uv(out_w as f64 * 0.5 - 0.5, out_h as f64 * 0.5 - 0.5, out_w, out_h, p);
    let tl = project_pixel_to_uv(0.0, 0.0, out_w, out_h, p);
    let br = project_pixel_to_uv((out_w.saturating_sub(1)) as f64, (out_h.saturating_sub(1)) as f64, out_w, out_h, p);
    json!({
        "pose_clamped": {
            "yaw_deg": p.yaw_deg,
            "pitch_deg": p.pitch_deg,
            "roll_deg": p.roll_deg,
            "hfov_deg": p.hfov_deg,
            "vfov_deg": (p.vfov_deg(out_w, out_h) * 1000.0).round() / 1000.0,
        },
        "output_resolution": [out_w, out_h],
        "center_uv": [center.0, center.1],
        "top_left_uv": [tl.0, tl.1],
        "bottom_right_uv": [br.0, br.1],
        "hw_codec_executed": false,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn equirect_uv_ray_roundtrip_is_exact() {
        for &u in &[0.0, 0.125, 0.25, 0.5, 0.75, 0.99] {
            for &v in &[0.1, 0.25, 0.5, 0.75, 0.9] {
                let ray = equirect_uv_to_ray(u, v);
                let (u2, v2) = ray_to_equirect_uv(ray);
                let du = (u2 - u).abs().min(1.0 - (u2 - u).abs());
                let dv = (v2 - v).abs();
                assert!(du < 1e-12 && dv < 1e-12, "u={u}->{u2}, v={v}->{v2}");
            }
        }
    }

    #[test]
    fn reproject_antimeridian_wrap_and_ppm_roundtrip() {
        // Synthetic 64x32 equirectangular frame with smooth horizontal cosine gradient (zero seam!).
        let (sw, sh) = (64usize, 32usize);
        let mut src = vec![0u8; sw * sh * 3];
        for y in 0..sh {
            for x in 0..sw {
                let angle = (x as f64 / sw as f64) * 2.0 * PI;
                let r = ((angle.cos() * 0.5 + 0.5) * 255.0).round() as u8;
                let g = ((y as f64 / (sh - 1) as f64) * 255.0).round() as u8;
                let b = ((angle.sin() * 0.5 + 0.5) * 255.0).round() as u8;
                let i = (y * sw + x) * 3;
                src[i] = r;
                src[i + 1] = g;
                src[i + 2] = b;
            }
        }
        let seam = seam_discontinuity_score(&src, sw, sh);
        assert!(seam < 10.0, "expected continuous seam, got {seam}");

        // Look straight at the antimeridian (yaw = 180 deg).
        let pose = CameraPose { yaw_deg: 180.0, pitch_deg: 0.0, roll_deg: 0.0, hfov_deg: 90.0 };
        let out = reproject_frame_rgb(&src, sw, sh, 32, 18, pose).unwrap();
        assert_eq!(out.len(), 32 * 18 * 3);

        // PPM P6 encode/decode round-trip.
        let ppm = encode_ppm_p6(&out, 32, 18).unwrap();
        let (dw, dh, decoded) = decode_ppm_p6(&ppm).unwrap();
        assert_eq!((dw, dh), (32, 18));
        assert_eq!(decoded, out);

        // SLERP interpolation across antimeridian stays unit length & clamps HFOV.
        let kfs = [
            CameraKeyframe { time_ms: 0, pose: CameraPose { yaw_deg: 170.0, pitch_deg: 0.0, roll_deg: 0.0, hfov_deg: 30.0 } },
            CameraKeyframe { time_ms: 1000, pose: CameraPose { yaw_deg: -170.0, pitch_deg: 0.0, roll_deg: 0.0, hfov_deg: 150.0 } },
        ];
        let (q, hfov) = interpolate_camera_pose(&kfs, 500).unwrap();
        let fwd = q.rotate_vec(Vec3::new(0.0, 0.0, 1.0));
        // Midpoint between +170 and -170 yaw MUST point backward (-Z), NOT forward (+Z)!
        assert!(fwd.z < -0.99, "SLERP took long arc: fwd={fwd:?}");
        assert!((hfov - 82.5).abs() < 1e-6);
    }
}
