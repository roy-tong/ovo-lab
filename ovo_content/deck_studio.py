"""Studio-grade aesthetic deck composer for Folovo and OVO content products.

Replaces bare text-box decks with 12 anti-void, multimodal slide archetypes
(hero split, hero bento, table+chart, architecture+cards, table+KPIs, dual
showcase, KPI bento, icon pillars, 2x2 matrix, roadmap track, split media,
closing CTA), paired with 16 curated 2026 design systems, dual-polarity rhythm
choreography, inline SVG icons, and vector data/architecture diagrams.
"""
from __future__ import annotations

import base64
import copy
import hashlib
import json
import mimetypes
import os
import re
import tempfile
from html import escape
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from . import art_director, deck_routes, design_systems, interactive_widgets, slide_renderer, svg_advanced, svg_visuals

SCHEMA = "ovo.deck-studio/1"

LAYOUTS: tuple[str, ...] = (
    "hero_split",
    "hero_bento",
    "split_media",
    "table_chart",
    "arch_cards",
    "table_kpis",
    "kpi_bento",
    "dual_showcase",
    "icon_pillars",
    "matrix_2x2",
    "roadmap_track",
    "cinema_dashboard",
    "closing_cta",
)

from .deck_studio_blocks import (
    STUDIO_CSS,
    _build_slide_body,
    _chrome_foot,
    _chrome_head,
    _inline_image_src,
    _render_bullets,
    _render_callout,
    _render_card,
    _render_kpi_cards,
    _render_media_box,
    _render_table,
    _rich_text,
    _title_block,
)


def _resolve_bound_asset_refs(slides: List[Dict[str, Any]], binding: Dict[str, Any]) -> List[Dict[str, Any]]:
    assets = {
        str(a.get("asset_id") or ""): str(a.get("ref") or a.get("path") or "")
        for a in (binding.get("assets") or []) if isinstance(a, dict)
    }

    def resolve(value: Any) -> Any:
        if isinstance(value, dict):
            out = {k: resolve(v) for k, v in value.items()}
            asset_id = str(out.get("asset_id") or "")
            if asset_id in assets and assets[asset_id] and not (out.get("src") or out.get("image")):
                out["src"] = assets[asset_id]
            return out
        if isinstance(value, list):
            return [resolve(v) for v in value]
        return value

    return [resolve(copy.deepcopy(slide)) for slide in slides]


def _verify_rendered_media(
    rendered_slides: List[Dict[str, Any]],
    binding: Dict[str, Any],
    report: Dict[str, Any],
) -> None:
    assets = {
        str(a.get("asset_id") or ""): str(a.get("sha256") or "")
        for a in (binding.get("assets") or []) if isinstance(a, dict)
    }
    by_slide: Dict[str, set[str]] = {}
    roles_by_slide: Dict[str, Dict[str, set[str]]] = {}
    for row in binding.get("bindings") or []:
        if isinstance(row, dict) and str(row.get("target_kind") or "") == "slide":
            digest = assets.get(str(row.get("asset_id") or ""), "")
            if digest:
                slide_id = str(row.get("target_id") or "")
                by_slide.setdefault(slide_id, set()).add(digest)
                role = str(row.get("role") or "").strip().lower()
                if role in ("before", "after"):
                    roles_by_slide.setdefault(slide_id, {}).setdefault(role, set()).add(digest)
    for slide in rendered_slides:
        slide_id = str(slide.get("label") or "")
        expected = by_slide.get(slide_id, set())
        if not expected:
            continue
        tags = re.findall(r"<img\b[^>]*>", str(slide.get("html") or ""))
        actual: set[str] = set()
        actual_roles: Dict[str, set[str]] = {}
        unresolved: List[str] = []
        for tag in tags:
            src_match = re.search(r'\bsrc=["\']([^"\']+)["\']', tag)
            role_match = re.search(r'\bdata-ovo-media-role=["\']([^"\']+)["\']', tag)
            if not src_match:
                continue
            src = src_match.group(1)
            match = re.match(r"^data:[^;]+;base64,(.+)$", src, re.DOTALL)
            if not match:
                unresolved.append(src[:160])
                continue
            try:
                digest = "sha256:" + hashlib.sha256(base64.b64decode(match.group(1))).hexdigest()
            except (ValueError, TypeError):
                unresolved.append(src[:160])
                continue
            actual.add(digest)
            if role_match:
                actual_roles.setdefault(role_match.group(1), set()).add(digest)
        expected_roles = roles_by_slide.get(slide_id, {})
        roles_match = all(expected_roles[role] <= actual_roles.get(role, set()) for role in expected_roles)
        if unresolved or expected != actual or not roles_match:
            report["ok"] = False
            report["verdict"] = "FAIL"
            report["raw_verdict"] = "FAIL"
            report.setdefault("errors", []).append({
                "code": "RENDERED_MEDIA_MISMATCH",
                "target_id": slide.get("label"),
                "expected_sha256": sorted(expected),
                "actual_sha256": sorted(actual),
                "expected_roles": {role: sorted(values) for role, values in expected_roles.items()},
                "actual_roles": {role: sorted(values) for role, values in actual_roles.items()},
                "unresolved_refs": unresolved,
                "detail": "final slide bytes and before/after roles must match the bound media assets",
            })


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".%s." % path.name, suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def render_component_studio_html(
    component: str,
    data: Dict[str, Any],
    *,
    theme: str = "cyber-mint",
    brand: str = "FOLOVO",
    index: int = 1,
    total: int = 1,
) -> str:
    """Upgrade any of the 5 standard My Taste components into rich Studio HTML."""
    payload = data if isinstance(data, dict) else {}
    comp = str(component or "").strip()
    spec = design_systems.get_theme(theme)
    colors = spec["colors"]
    series = spec["chart_series"]
    slide: Dict[str, Any] = {
        "eyebrow": str(payload.get("eyebrow") or comp),
        "title": str(payload.get("title") or payload.get("statement") or ""),
        "lead": str(payload.get("lede") or payload.get("subtitle") or ""),
        "source": str(payload.get("source") or ""),
        "tag": str(payload.get("tag") or ""),
    }
    if comp == "brand.hero-statement":
        slide["layout"] = "hero_bento"
        slide["kpis"] = [
            {"value": str(p.get("value") or ""), "label": str(p.get("label") or ""), "sub": str(p.get("sub") or "")}
            for p in (payload.get("proof_points") or []) if isinstance(p, dict)
        ]
        slide["meta"] = list(payload.get("meta") or [])
    elif comp == "workflow.animated-flow":
        slide["layout"] = "arch_cards"
        steps = [s for s in (payload.get("steps") or []) if isinstance(s, dict)]
        slide["visual"] = {"kind": "pipeline", "steps": steps[:5]}
        slide["cards"] = [
            {"icon": ("workflow", "cpu", "shield", "check")[i % 4], "kicker": str(s.get("no") or f"{i + 1:02d}"),
             "title": str(s.get("title") or s.get("name") or ""), "desc": str(s.get("desc") or s.get("detail") or ""),
             "foot": str(s.get("output") or "")}
            for i, s in enumerate(steps[:4])
        ]
    elif comp == "product.business-bento":
        slide["layout"] = "kpi_bento"
        items = [x for x in (payload.get("items") or []) if isinstance(x, dict)]
        slide["cards"] = [
            {"icon": ("target", "chart", "layers", "zap", "shield", "globe")[i % 6],
             "kicker": str(it.get("label") or f"项 {i + 1}"), "metric": str(it.get("value") or ""),
             "title": str(it.get("title") or ""), "desc": str(it.get("desc") or it.get("text") or "")}
            for i, it in enumerate(items[:5])
        ]
    elif comp == "roadmap.milestone-story":
        slide["layout"] = "roadmap_track"
        ms = [m for m in (payload.get("milestones") or []) if isinstance(m, dict)]
        slide["milestones"] = ms[:5]
        slide["cards"] = [
            {"icon": ("clock", "rocket", "target", "award")[i % 4], "kicker": str(m.get("phase") or f"P{i + 1}"),
             "title": str(m.get("name") or m.get("title") or ""), "desc": str(m.get("desc") or ""),
             "foot": str(m.get("evidence") or "")}
            for i, m in enumerate(ms[:4])
        ]
        if payload.get("focus"):
            slide["callout"] = {"badge": "当前重点", "text": str(payload["focus"])}
    else:
        slide["layout"] = "icon_pillars"
        facts = [f for f in (payload.get("facts") or []) if isinstance(f, dict)]
        slide["cards"] = [
            {"icon": ("file_check", "chart", "shield", "globe")[i % 4],
             "kicker": str(f.get("id") or f"F{i + 1:02d}"),
             "title": str(f.get("source") or "关键实证"),
             "desc": str(f.get("claim") or f.get("text") or "")}
            for i, f in enumerate(facts[:4])
        ]
        if payload.get("gap"):
            slide["callout"] = {"badge": "边界与缺口", "text": str(payload["gap"])}

    body = _build_slide_body(slide, colors, series)
    return (
        f'<div class="ds-slide" data-polarity="{escape(spec["polarity"])}">'
        f'{_chrome_head(brand, slide["eyebrow"], slide["tag"])}'
        f'{body}'
        f'{_chrome_foot(slide["source"], f"{index:02d}", total)}'
        f'</div>'
    )


def render_studio_deck(
    spec: Dict[str, Any],
    *,
    out_path: Optional[Path] = None,
    base_dir: Optional[Path] = None,
    extra_css: str = "",
) -> Dict[str, Any]:
    """Compile a declarative ``ovo.deck-studio/1`` deck spec into measured 16:9 HTML."""
    if not isinstance(spec, dict):
        raise ValueError("studio deck spec must be a JSON object")
    raw_slides = [s for s in (spec.get("slides") or []) if isinstance(s, dict)]
    if not raw_slides:
        raise ValueError("studio deck spec requires at least one slide")
    if isinstance(spec.get("media_binding"), dict):
        raw_slides = _resolve_bound_asset_refs(raw_slides, spec["media_binding"])

    title = str(spec.get("title") or "Folovo Studio Deck")
    brand = str(spec.get("brand") or title.split("·")[0].strip()[:24] or "FOLOVO")
    # 3-Stage Creative Director: Content -> Style -> Unified Palette -> Per-Page Routes
    direction = art_director.direct_deck(spec)
    s1_style = direction["stage_1_style"]
    s2_palette = direction["stage_2_palette"]
    s3_routes = direction["stage_3_page_routes"]
    master_theme = s2_palette["theme"]
    rhythm = str(spec.get("rhythm") or "unified").strip().lower()
    pair = design_systems.paired_themes(master_theme)
    hero_theme = pair["hero"] if rhythm == "editorial-contrast" else master_theme
    content_theme = pair["content"] if rhythm == "editorial-contrast" else master_theme
    total = len(raw_slides)
    footer_default = str(spec.get("footer") or f"{brand} · {title[:40]}")
    tonal = s2_palette["tonal"]
    tonal_css = (
        f":root{{--band-bg:{tonal['band_bg']};--band-ink:{tonal['band_ink']};"
        f"--band-muted:{tonal['band_muted']};--band-accent:{tonal['band_accent']};"
        f"--band-line:{tonal['band_line']};--wash-bg:{tonal['wash_bg']};"
        f"--style-radius:{s1_style['radius']};}}"
    )

    rendered_slides: List[Dict[str, Any]] = []
    themes_used: List[str] = []
    visual_kinds: List[str] = []
    route_names: List[str] = []
    interactive_used: List[Dict[str, Any]] = []
    legacy_card_slides: List[int] = []
    palette_collection = str((design_systems.DESIGN_SYSTEMS.get(master_theme) or {}).get("collection") or "")
    frameless_mode = bool(
        spec.get("frameless")
        if spec.get("frameless") is not None
        else (
            s1_style.get("frameless_widgets")
            or palette_collection in ("haute-couture", "fashion-architecture", "quiet-luxury")
            or s1_style.get("border_mode") in (*art_director.EDITORIAL_BORDER_MODES, "hairline", "swiss-rule")
        )
    )
    style_id = str(s1_style.get("style") or "")
    border_mode = str(s1_style.get("border_mode") or "")
    if palette_collection in ("haute-couture", "fashion-architecture") and border_mode not in art_director.EDITORIAL_BORDER_MODES:
        border_mode = "poster-spine"
    for idx, slide in enumerate(raw_slides, start=1):
        layout = str(slide.get("layout") or ("hero_bento" if idx == 1 else "icon_pillars")).strip().lower()
        explicit_theme = str(slide.get("theme") or "").strip().lower()
        if explicit_theme == "dark":
            s_theme = pair["hero"]
        elif explicit_theme == "light":
            s_theme = pair["content"]
        elif explicit_theme in design_systems.DESIGN_SYSTEMS:
            s_theme = explicit_theme
        elif idx == 1 or layout in ("hero_split", "hero_bento", "closing_cta"):
            s_theme = hero_theme
        else:
            s_theme = content_theme
        themes_used.append(s_theme)
        vis_obj = slide.get("visual") or slide.get("interactive") or slide.get("left_visual")
        vk = str(vis_obj.get("kind") or vis_obj.get("type") or "").strip().lower() if isinstance(vis_obj, dict) else ""
        if not vk and slide.get("milestones"):
            vk = "roadmap"
        visual_kinds.append(vk)
        norm_ik = interactive_widgets.normalize_widget_kind(vis_obj)
        if norm_ik:
            interactive_used.append({"slide": idx, "label": str(slide.get("label") or f"{idx:02d}"), "kind": norm_ik})

        t_spec = design_systems.get_theme(s_theme)
        label = str(slide.get("label") or f"{idx:02d}")
        source = str(slide.get("source") or footer_default)
        route_entry = s3_routes[idx - 1] if idx - 1 < len(s3_routes) else {"route": "big_stat_canvas"}
        page_route = str(route_entry["route"])
        if layout == "keynote_motion" or (norm_ik and not slide.get("cards") and style_id not in art_director.EDITORIAL_EXHIBITION_STYLES):
            page_route = "keynote_motion"
        elif norm_ik:
            interactive_routes = (
                ("lookbook_bleed", "gallery_spread", "frameless_stage")
                if style_id in art_director.EDITORIAL_EXHIBITION_STYLES
                else ("frameless_stage", "big_stat_canvas", "full_bleed_diagram")
            )
            if page_route not in interactive_routes or (route_names and route_names[-1] == page_route):
                page_route = interactive_routes[(len(interactive_used) - 1) % len(interactive_routes)]
                if route_names and route_names[-1] == page_route:
                    page_route = interactive_routes[len(interactive_used) % len(interactive_routes)]
        route_names.append(page_route)
        if slide.get("legacy_cards"):
            legacy_card_slides.append(idx)
            eyebrow = str(slide.get("eyebrow") or f"{idx:02d}")
            tag = str(slide.get("tag") or "")
            body = _build_slide_body(slide, t_spec["colors"], t_spec["chart_series"], base_dir=base_dir)
            slide_html = (
                f'<div class="ds-slide" data-polarity="{escape(t_spec["polarity"])}">'
                f'{_chrome_head(brand, eyebrow, tag)}{body}{_chrome_foot(source, label, total)}</div>'
            )
        else:
            slide_html = deck_routes.render_routed_slide(
                page_route,
                slide,
                brand=brand,
                label=label,
                total=total,
                source=source,
                polarity=t_spec["polarity"],
                colors=t_spec["colors"],
                chart_series=t_spec["chart_series"],
                media_fallback=lambda m, c=t_spec["colors"], s=t_spec["chart_series"]: _render_media_box(m, c, s, base_dir=base_dir),
                style_id=style_id,
                border_mode=border_mode,
                frameless=frameless_mode,
            )
        role = str(slide.get("role") or ("cover" if idx == 1 else ("decision" if layout == "closing_cta" else "argument")))
        rendered_slides.append({
            "label": label,
            "title": str(slide.get("title") or f"Slide {idx}"),
            "role": role,
            "theme": s_theme,
            "motif": str(slide.get("motif") or t_spec["motif"]),
            "track": str(slide.get("track") or ""),
            "notes": str(slide.get("notes") or ""),
            "html": slide_html,
        })

    css_all = (
        STUDIO_CSS + "\n" + deck_routes.ROUTE_CSS + "\n" + tonal_css + "\n"
        + svg_advanced.SVG_MOTION_CSS
        + ("\n" + interactive_widgets.INTERACTIVE_CSS if interactive_used else "")
        + ("\n" + extra_css if extra_css else "")
    )
    extra_js = interactive_widgets.INTERACTIVE_JS if interactive_used else ""
    html_doc, safety = slide_renderer.render_measured_deck_with_report(
        title,
        css_all,
        rendered_slides,
        {"width": 1600, "height": 900},
        theme=master_theme,
        deck_mode="studio",
        trusted_html=True,
        source="ovo_content.deck_studio",
        source_version="1.1.0",
        extra_script=extra_js,
    )
    media_binding_report: Optional[Dict[str, Any]] = None
    if isinstance(spec.get("media_binding"), dict):
        try:
            from ovo_acceptance import media_binding as mb_mod
            media_binding_report = mb_mod.verify_media_bindings(
                spec["media_binding"],
                base_dir=base_dir,
                verify_files=True,
                known_slides=[s["label"] for s in rendered_slides],
            )
            if base_dir is None:
                media_binding_report["ok"] = False
                media_binding_report["verdict"] = "FAIL"
                media_binding_report["raw_verdict"] = "FAIL"
                media_binding_report.setdefault("errors", []).append({
                    "code": "BASE_DIR_REQUIRED",
                    "detail": "local media binding requires a spec or binding file root for byte verification",
                })
            else:
                _verify_rendered_media(rendered_slides, spec["media_binding"], media_binding_report)
        except Exception as exc:
            media_binding_report = {"ok": False, "verdict": "FAIL", "errors": [{"code": "BINDING_CHECK_ERROR", "detail": str(exc)}]}
    meta_pages = []
    for slide in raw_slides:
        layout_norm = str(slide.get("layout") or "").strip().lower()
        mp = {k: slide[k] for k in ("notes", "metrics", "covers", "claim", "role") if slide.get(k) is not None}
        vis_obj = slide.get("visual") or slide.get("interactive") or slide.get("left_visual")
        wkind = interactive_widgets.normalize_widget_kind(vis_obj)
        if wkind == "scenario_morph":
            sim_metrics = list(mp.get("metrics") or [])
            scs = [s for s in (vis_obj.get("scenarios") or []) if isinstance(s, dict)]
            if scs:
                init_i = max(0, min(len(scs) - 1, int(vis_obj.get("initial_index", 0))))
                init_sc = scs[init_i]
                for m_item in (init_sc.get("metrics") or []):
                    if isinstance(m_item, dict) and m_item.get("label"):
                        val = float(m_item.get("value", 0))
                        dec = int(m_item.get("decimals", 0 if abs(val) >= 100 else 2))
                        formatted = interactive_widgets._format_num(
                            val,
                            prefix=str(m_item.get("prefix") or ""),
                            unit=str(m_item.get("unit") or ""),
                            decimals=dec,
                        )
                        sim_metrics.append({
                            "value": formatted,
                            "label": str(m_item["label"]),
                            "scope": str(init_sc.get("label") or "演示场景"),
                            "source": str(slide.get("source") or "Folovo Keynote 场景演进"),
                        })
            if sim_metrics:
                mp["metrics"] = sim_metrics
        elif wkind == "param_simulator":
            sim_metrics = list(mp.get("metrics") or [])
            sim_env: Dict[str, float] = {}
            for ctrl in (vis_obj.get("controls") or []):
                if isinstance(ctrl, dict) and ctrl.get("id"):
                    cmin = float(ctrl.get("min", 0))
                    cmax = float(ctrl.get("max", 100))
                    val = max(cmin, min(cmax, float(ctrl.get("value", (cmin + cmax) / 2.0))))
                    sim_env[str(ctrl["id"]).strip()] = val
            for out_item in (vis_obj.get("outputs") or []):
                if isinstance(out_item, dict) and out_item.get("label") and out_item.get("expr"):
                    oid = str(out_item.get("id") or "").strip()
                    computed = interactive_widgets.evaluate_formula(str(out_item["expr"]), sim_env)
                    if oid:
                        sim_env[oid] = computed
                    formatted = interactive_widgets._format_num(
                        computed,
                        prefix=str(out_item.get("prefix") or ""),
                        unit=str(out_item.get("unit") or ""),
                        decimals=int(out_item.get("decimals", 1)),
                    )
                    sim_metrics.append({
                        "value": formatted,
                        "label": str(out_item["label"]),
                        "scope": "参数交互沙盘模拟公式：" + str(out_item.get("expr") or ""),
                        "source": "Folovo 参数交互沙盘实时计算",
                    })
            if sim_metrics:
                mp["metrics"] = sim_metrics
        if layout_norm == "keynote_motion" and isinstance(slide.get("kpis"), list) and slide["kpis"]:
            k0 = slide["kpis"][0]
            if isinstance(k0, dict) and k0.get("value") and k0.get("label"):
                k_metrics = list(mp.get("metrics") or [])
                k_metrics.append({
                    "value": str(k0["value"]),
                    "label": str(k0["label"]),
                    "scope": str(k0.get("sub") or k0.get("scope") or slide.get("kicker") or "演示页主指标"),
                    "source": str(slide.get("source") or footer_default),
                })
                mp["metrics"] = k_metrics
        meta_pages.append(mp)
    meta_payload: Dict[str, Any] = {
        "pages": meta_pages,
        "rhythm": rhythm,
        "style": style_id,
        "border_mode": border_mode,
        "frameless": frameless_mode,
        "legacy_card_slides": legacy_card_slides,
        "themes_used": themes_used,
        "visual_kinds": visual_kinds,
        "page_routes": route_names,
        "interactive_widgets": interactive_used,
    }
    if media_binding_report is not None:
        meta_payload["media_binding_verification"] = media_binding_report
    if spec.get("spine"):
        meta_payload["spine"] = spec["spine"]
    if spec.get("narrative"):
        meta_payload["narrative"] = spec["narrative"]
    meta_json = json.dumps(meta_payload, ensure_ascii=False).replace("</", "<\\/")
    meta_tag = f'<script type="application/json" id="ovo-deck-metadata">{meta_json}</script>'
    html_doc = html_doc.replace("</body>", meta_tag + "\n</body>", 1) if "</body>" in html_doc else (html_doc + meta_tag)
    preview_path = ""
    if out_path is not None:
        target = Path(out_path).expanduser()
        publish = media_binding_report is None or bool(media_binding_report.get("ok"))
        write_target = target if publish else target.with_name(target.stem + ".preview" + target.suffix)
        _atomic_write_text(write_target, html_doc)
        if not publish:
            preview_path = str(write_target.resolve())
    result: Dict[str, Any] = {
        "schema": SCHEMA,
        "title": title,
        "slides": total,
        "design_direction": {
            "delivery_mode": direction.get("delivery_mode", "executive_read"),
            "delivery_policy": direction.get("delivery_policy") or {},
            "stage_1_style": s1_style,
            "stage_2_palette": {
                "theme": master_theme,
                "name": s2_palette["name"],
                "polarity": s2_palette["polarity"],
                "tonal": tonal,
                "compatible_pool": s2_palette["compatible_pool"],
                "rationale": s2_palette["rationale"],
            },
            "stage_3_page_routes": s3_routes,
            "theme": master_theme,
            "style": s1_style["style"],
            "border_mode": border_mode,
            "frameless": frameless_mode,
            "hero_theme": hero_theme,
            "content_theme": content_theme,
            "rhythm": rhythm,
            "rationale": f"{s1_style['rationale']} → {s2_palette['rationale']}",
        },
        "interactive": {
            "enabled": bool(interactive_used),
            "widget_count": len(interactive_used),
            "widgets": interactive_used,
            "offline_self_contained": not any(
                not src.startswith("data:")
                for src in re.findall(r'<img\b[^>]*\bsrc=["\']([^"\']+)["\']', html_doc)
            ) and bool(media_binding_report is None or media_binding_report.get("ok")),
        },
        "html": html_doc,
        "out_path": str(Path(out_path).resolve()) if out_path else "",
        "safety": safety,
    }
    if preview_path:
        result["preview_path"] = preview_path
    if media_binding_report is not None:
        result["media_binding"] = media_binding_report
    return result


def studio_catalog() -> Dict[str, Any]:
    """Return full machine-readable catalog of styles, palettes, page routes, icons and visuals."""
    return {
        "schema": SCHEMA,
        "styles": [
            {"id": k, "name": v["name"], "surface_philosophy": v["surface_philosophy"],
             "default_palette": v["default_palette"], "preferred_palettes": list(v["preferred_palettes"])}
            for k, v in art_director.STYLE_ARCHETYPES.items()
        ],
        "routes": list(art_director.PAGE_ROUTES),
        "themes": design_systems.list_themes(),
        "layouts": list(LAYOUTS),
        "visuals": [
            "horizontal_bars", "vertical_bars", "donut", "sparkline", "quadrant",
            "pipeline", "hub_spoke", "roadmap", "isometric_stack", "mockup",
            "terminal", "dashboard", "funnel", "radar", "before_after",
            "band_timeline", "spotlight_bars", "cinematic_trend",
            "receipt_audit", "trust_boundary", "spatial_projection", "feedback_loop",
            "protocol_sequence", "gantt_schedule", "fanout_architecture", "metric_matrix",
            "svg",
        ],
        "interactive_widgets": list(interactive_widgets.INTERACTIVE_KINDS),
        "delivery_modes": art_director.DELIVERY_MODES,
        "presentation_policy": {
            "core_thesis": "单一已验证知识源按受众生成多种可验证表达；舞台演示追求炫酷自动化动效与单键推进，不做满屏滑块的仿真实验。",
            "escalation_ladder": [
                "1. 二维清晰编辑版式优先（无须动效就能讲清时绝不强行加交互）",
                "2. 舞台 Keynote 默认用 layout='keynote_motion' + 自动演进动效（frame_scrubber 自动推轨 / mode='panorama' 60fps 真球面巡航 / before_after_slider 自动激光扫幕 / scenario_morph 自动滚动计数）",
                "3. 多滑块 param_simulator 仅在显式答疑试算（delivery_mode='qa_sandbox'）时启用",
            ],
            "anti_patterns": [
                "舞台页堆砌 >=3 个滑块（仿真实验反模式）",
                "动效画布同页塞入多张 BP 卡片挤压视觉舞台",
                "依赖外部 CDN 或由宿主自由拼接 <script>",
            ],
        },
        "icons": svg_visuals.list_icons(),
        "rhythms": ["unified", "darkroom-keynote", "gallery-light", "editorial-contrast"],
    }
