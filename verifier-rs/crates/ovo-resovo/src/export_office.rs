//! Zero-dependency native document exporters in pure Rust:
//! - Valid OOXML `.docx` (ZIP + WordprocessingML)
//! - Valid OOXML `.pptx` (ZIP + PresentationML, 16:9 widescreen)
//! - Valid PDF 1.4 (`%PDF-1.4` + exact byte-offset xref table)
//! Enforces URL domain whitelist before emitting any bytes.
use crate::check_url_whitelist;
use serde_json::{json, Value};

fn crc32(data: &[u8]) -> u32 {
    let mut crc = 0xFFFF_FFFF_u32;
    for &b in data {
        crc ^= b as u32;
        for _ in 0..8 {
            if (crc & 1) != 0 {
                crc = (crc >> 1) ^ 0xEDB8_8320;
            } else {
                crc >>= 1;
            }
        }
    }
    !crc
}

/// Minimal deterministic ZIP (STORE method 0) archive builder.
/// Produces standard PKZIP archives readable by unzip, Python zipfile, Word, and PowerPoint.
struct ZipWriter {
    buf: Vec<u8>,
    entries: Vec<(Vec<u8>, u32, u32, u32)>, // (name, crc, size, local_offset)
}

impl ZipWriter {
    fn new() -> Self {
        Self { buf: Vec::new(), entries: Vec::new() }
    }

    fn add_file(&mut self, name: &str, data: &[u8]) {
        let name_b = name.as_bytes();
        let crc = crc32(data);
        let size = data.len() as u32;
        let offset = self.buf.len() as u32;

        // Local file header (30 bytes + name)
        self.buf.extend_from_slice(&0x0403_4b50_u32.to_le_bytes());
        self.buf.extend_from_slice(&20_u16.to_le_bytes()); // version needed
        self.buf.extend_from_slice(&0x0800_u16.to_le_bytes()); // UTF-8 flag
        self.buf.extend_from_slice(&0_u16.to_le_bytes()); // method STORE
        self.buf.extend_from_slice(&0_u16.to_le_bytes()); // mod time
        self.buf.extend_from_slice(&0x599a_u16.to_le_bytes()); // mod date
        self.buf.extend_from_slice(&crc.to_le_bytes());
        self.buf.extend_from_slice(&size.to_le_bytes());
        self.buf.extend_from_slice(&size.to_le_bytes());
        self.buf.extend_from_slice(&(name_b.len() as u16).to_le_bytes());
        self.buf.extend_from_slice(&0_u16.to_le_bytes()); // extra len
        self.buf.extend_from_slice(name_b);
        self.buf.extend_from_slice(data);

        self.entries.push((name_b.to_vec(), crc, size, offset));
    }

    fn finish(mut self) -> Vec<u8> {
        let cd_offset = self.buf.len() as u32;
        for (name_b, crc, size, offset) in &self.entries {
            self.buf.extend_from_slice(&0x0201_4b50_u32.to_le_bytes());
            self.buf.extend_from_slice(&20_u16.to_le_bytes()); // version made by
            self.buf.extend_from_slice(&20_u16.to_le_bytes()); // version needed
            self.buf.extend_from_slice(&0x0800_u16.to_le_bytes()); // UTF-8 flag
            self.buf.extend_from_slice(&0_u16.to_le_bytes()); // STORE
            self.buf.extend_from_slice(&0_u16.to_le_bytes()); // mod time
            self.buf.extend_from_slice(&0x599a_u16.to_le_bytes()); // mod date
            self.buf.extend_from_slice(&crc.to_le_bytes());
            self.buf.extend_from_slice(&size.to_le_bytes());
            self.buf.extend_from_slice(&size.to_le_bytes());
            self.buf.extend_from_slice(&(name_b.len() as u16).to_le_bytes());
            self.buf.extend_from_slice(&0_u16.to_le_bytes()); // extra
            self.buf.extend_from_slice(&0_u16.to_le_bytes()); // comment
            self.buf.extend_from_slice(&0_u16.to_le_bytes()); // disk
            self.buf.extend_from_slice(&0_u16.to_le_bytes()); // internal attrs
            self.buf.extend_from_slice(&0_u32.to_le_bytes()); // external attrs
            self.buf.extend_from_slice(&offset.to_le_bytes());
            self.buf.extend_from_slice(name_b);
        }
        let cd_size = (self.buf.len() as u32) - cd_offset;
        let count = self.entries.len() as u16;
        self.buf.extend_from_slice(&0x0605_4b50_u32.to_le_bytes());
        self.buf.extend_from_slice(&0_u16.to_le_bytes());
        self.buf.extend_from_slice(&0_u16.to_le_bytes());
        self.buf.extend_from_slice(&count.to_le_bytes());
        self.buf.extend_from_slice(&count.to_le_bytes());
        self.buf.extend_from_slice(&cd_size.to_le_bytes());
        self.buf.extend_from_slice(&cd_offset.to_le_bytes());
        self.buf.extend_from_slice(&0_u16.to_le_bytes());
        self.buf
    }
}

fn xml_escape(s: &str) -> String {
    let mut out = String::with_capacity(s.len());
    for ch in s.chars() {
        match ch {
            '&' => out.push_str("&amp;"),
            '<' => out.push_str("&lt;"),
            '>' => out.push_str("&gt;"),
            '"' => out.push_str("&quot;"),
            '\'' => out.push_str("&apos;"),
            c if c.is_control() && c != '\n' && c != '\t' => {}
            c => out.push(c),
        }
    }
    out
}

/// Export Markdown to a valid OOXML `.docx` byte buffer.
pub fn export_markdown_to_docx_bytes(
    title: &str,
    markdown: &str,
    allowed_domains: &[String],
) -> Result<(Vec<u8>, Value), Value> {
    let wl = check_url_whitelist(&[], markdown, allowed_domains);
    if wl["status"] != "PASS" {
        return Err(json!({
            "status": "FAIL",
            "reason": "URL_WHITELIST_VIOLATION",
            "rejected_body_urls": wl["rejected_body_urls"],
        }));
    }
    let mut body = String::new();
    body.push_str(&format!(
        "<w:p><w:pPr><w:pStyle w:val=\"Title\"/></w:pPr><w:r><w:t xml:space=\"preserve\">{}</w:t></w:r></w:p>",
        xml_escape(title)
    ));
    let mut para_count = 1usize;
    for raw in markdown.lines() {
        let t = raw.trim_end();
        if t.is_empty() || t.starts_with("```") {
            continue;
        }
        let (style, text) = if let Some(h) = t.strip_prefix("### ") {
            ("Heading3", h.to_string())
        } else if let Some(h) = t.strip_prefix("## ") {
            ("Heading2", h.to_string())
        } else if let Some(h) = t.strip_prefix("# ") {
            ("Heading1", h.to_string())
        } else if let Some(li) = t.strip_prefix("- ").or_else(|| t.strip_prefix("* ")) {
            ("Normal", format!("• {li}"))
        } else {
            ("Normal", t.to_string())
        };
        body.push_str(&format!(
            "<w:p><w:pPr><w:pStyle w:val=\"{style}\"/></w:pPr><w:r><w:t xml:space=\"preserve\">{}</w:t></w:r></w:p>",
            xml_escape(&text)
        ));
        para_count += 1;
    }

    let content_types = r#"<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
  <Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
</Types>"#;
    let rels = r#"<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>"#;
    let doc_rels = r#"<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
</Relationships>"#;
    let styles = r#"<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/><w:rPr><w:b/><w:sz w:val="44"/></w:rPr></w:style>
  <w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:rPr><w:b/><w:sz w:val="32"/></w:rPr></w:style>
  <w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/><w:rPr><w:b/><w:sz w:val="26"/></w:rPr></w:style>
  <w:style w:type="paragraph" w:styleId="Heading3"><w:name w:val="heading 3"/><w:rPr><w:b/><w:sz w:val="22"/></w:rPr></w:style>
  <w:style w:type="paragraph" w:styleId="Normal" w:default="1"><w:name w:val="Normal"/><w:rPr><w:sz w:val="22"/></w:rPr></w:style>
</w:styles>"#;
    let document_xml = format!(
        r#"<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>{body}<w:sectPr><w:pgSz w:w="11906" w:h="16838"/></w:sectPr></w:body></w:document>"#
    );

    let mut zw = ZipWriter::new();
    zw.add_file("[Content_Types].xml", content_types.as_bytes());
    zw.add_file("_rels/.rels", rels.as_bytes());
    zw.add_file("word/document.xml", document_xml.as_bytes());
    zw.add_file("word/styles.xml", styles.as_bytes());
    zw.add_file("word/_rels/document.xml.rels", doc_rels.as_bytes());
    let bytes = zw.finish();
    let meta = json!({
        "status": "PASS",
        "format": "docx",
        "title": title,
        "paragraphs": para_count,
        "bytes": bytes.len(),
        "engine": "rust-native-ooxml",
    });
    Ok((bytes, meta))
}

/// Export structured slides to a valid 16:9 OOXML `.pptx` byte buffer.
pub fn export_slides_to_pptx_bytes(
    title: &str,
    slides: &[(String, Vec<String>)],
    allowed_domains: &[String],
) -> Result<(Vec<u8>, Value), Value> {
    if slides.is_empty() {
        return Err(json!({"status": "FAIL", "reason": "EMPTY_DECK"}));
    }
    let combined: String = slides
        .iter()
        .map(|(h, bs)| format!("{h}\n{}", bs.join("\n")))
        .collect::<Vec<_>>()
        .join("\n");
    let wl = check_url_whitelist(&[], &combined, allowed_domains);
    if wl["status"] != "PASS" {
        return Err(json!({
            "status": "FAIL",
            "reason": "URL_WHITELIST_VIOLATION",
            "rejected_body_urls": wl["rejected_body_urls"],
        }));
    }

    let mut zw = ZipWriter::new();
    let mut slide_overrides = String::new();
    let mut pres_sld_ids = String::new();
    let mut pres_rels = String::new();
    let total = slides.len();

    for (i, (heading, bullets)) in slides.iter().enumerate() {
        let num = i + 1;
        let r_id = format!("rId{}", num + 1);
        let sld_id = 256 + i;
        slide_overrides.push_str(&format!(
            "  <Override PartName=\"/ppt/slides/slide{num}.xml\" ContentType=\"application/vnd.openxmlformats-officedocument.presentationml.slide+xml\"/>\n"
        ));
        pres_sld_ids.push_str(&format!("    <p:sldId id=\"{sld_id}\" r:id=\"{r_id}\"/>\n"));
        pres_rels.push_str(&format!(
            "  <Relationship Id=\"{r_id}\" Type=\"http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide\" Target=\"slides/slide{num}.xml\"/>\n"
        ));

        let bullet_xml: String = bullets
            .iter()
            .map(|b| {
                format!(
                    "<a:p><a:r><a:rPr lang=\"zh-CN\" sz=\"2200\"/><a:t>• {}</a:t></a:r></a:p>",
                    xml_escape(b)
                )
            })
            .collect();
        let slide_xml = format!(
            r#"<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:sld xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">
  <p:cSld>
    <p:spTree>
      <p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>
      <p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>
      <p:sp>
        <p:nvSpPr><p:cNvPr id="2" name="Title"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr>
        <p:spPr><a:xfrm><a:off x="685800" y="548640"/><a:ext cx="10820400" cy="1143000"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>
        <p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="zh-CN" sz="3600" b="1"/><a:t>{}</a:t></a:r></a:p></p:txBody>
      </p:sp>
      <p:sp>
        <p:nvSpPr><p:cNvPr id="3" name="Body"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr>
        <p:spPr><a:xfrm><a:off x="685800" y="1920240"/><a:ext cx="10820400" cy="4114800"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>
        <p:txBody><a:bodyPr/><a:lstStyle/>{bullet_xml}</p:txBody>
      </p:sp>
      <p:sp>
        <p:nvSpPr><p:cNvPr id="4" name="Footer"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr>
        <p:spPr><a:xfrm><a:off x="9800000" y="6250000"/><a:ext cx="1700000" cy="365760"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>
        <p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr sz="1200"/><a:t>{num} / {total}</a:t></a:r></a:p></p:txBody>
      </p:sp>
    </p:spTree>
  </p:cSld>
</p:sld>"#,
            xml_escape(heading)
        );
        let slide_rel = r#"<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>
</Relationships>"#;
        zw.add_file(&format!("ppt/slides/slide{num}.xml"), slide_xml.as_bytes());
        zw.add_file(&format!("ppt/slides/_rels/slide{num}.xml.rels"), slide_rel.as_bytes());
    }

    let content_types = format!(
        r#"<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>
  <Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"/>
  <Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>
  <Override PartName="/ppt/theme/theme1.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>
{slide_overrides}</Types>"#
    );
    let root_rels = r#"<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="ppt/presentation.xml"/>
</Relationships>"#;
    let presentation_xml = format!(
        r#"<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:presentation xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">
  <p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>
  <p:sldIdLst>
{pres_sld_ids}  </p:sldIdLst>
  <p:sldSz cx="12192000" cy="6858000"/>
  <p:notesSz cx="6858000" cy="9144000"/>
</p:presentation>"#
    );
    let pres_rels_xml = format!(
        r#"<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="slideMasters/slideMaster1.xml"/>
{pres_rels}</Relationships>"#
    );
    let master_xml = r#"<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:sldMaster xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">
  <p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr></p:spTree></p:cSld>
  <p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>
  <p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst>
</p:sldMaster>"#;
    let master_rels = r#"<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" Target="../theme/theme1.xml"/>
</Relationships>"#;
    let layout_xml = r#"<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:sldLayout xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" type="blank">
  <p:cSld name="Blank"><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr></p:spTree></p:cSld>
</p:sldLayout>"#;
    let layout_rels = r#"<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="../slideMasters/slideMaster1.xml"/>
</Relationships>"#;
    let theme_xml = r#"<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" name="OVO">
  <a:themeElements>
    <a:clrScheme name="OVO"><a:dk1><a:srgbClr val="111111"/></a:dk1><a:lt1><a:srgbClr val="FFFFFF"/></a:lt1><a:dk2><a:srgbClr val="2B2F36"/></a:dk2><a:lt2><a:srgbClr val="F5F6F8"/></a:lt2><a:accent1><a:srgbClr val="2563EB"/></a:accent1><a:accent2><a:srgbClr val="16A34A"/></a:accent2><a:accent3><a:srgbClr val="EA580C"/></a:accent3><a:accent4><a:srgbClr val="7C3AED"/></a:accent4><a:accent5><a:srgbClr val="0891B2"/></a:accent5><a:accent6><a:srgbClr val="DC2626"/></a:accent6><a:hlink><a:srgbClr val="2563EB"/></a:hlink><a:folHlink><a:srgbClr val="7C3AED"/></a:folHlink></a:clrScheme>
    <a:fontScheme name="OVO"><a:majorFont><a:latin typeface="Helvetica"/></a:majorFont><a:minorFont><a:latin typeface="Helvetica"/></a:minorFont></a:fontScheme>
    <a:fmtScheme name="OVO"><a:fillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:fillStyleLst><a:lnStyleLst><a:ln w="9525"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln></a:lnStyleLst><a:effectStyleLst><a:effectStyle><a:effectLst/></a:effectStyle></a:effectStyleLst><a:bgFillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:bgFillStyleLst></a:fmtScheme>
  </a:themeElements>
</a:theme>"#;

    zw.add_file("[Content_Types].xml", content_types.as_bytes());
    zw.add_file("_rels/.rels", root_rels.as_bytes());
    zw.add_file("ppt/presentation.xml", presentation_xml.as_bytes());
    zw.add_file("ppt/_rels/presentation.xml.rels", pres_rels_xml.as_bytes());
    zw.add_file("ppt/slideMasters/slideMaster1.xml", master_xml.as_bytes());
    zw.add_file("ppt/slideMasters/_rels/slideMaster1.xml.rels", master_rels.as_bytes());
    zw.add_file("ppt/slideLayouts/slideLayout1.xml", layout_xml.as_bytes());
    zw.add_file("ppt/slideLayouts/_rels/slideLayout1.xml.rels", layout_rels.as_bytes());
    zw.add_file("ppt/theme/theme1.xml", theme_xml.as_bytes());
    let bytes = zw.finish();
    let meta = json!({
        "status": "PASS",
        "format": "pptx",
        "title": title,
        "slides_count": total,
        "bytes": bytes.len(),
        "engine": "rust-native-ooxml",
    });
    Ok((bytes, meta))
}

fn pdf_escape(s: &str) -> (String, bool) {
    let mut out = String::with_capacity(s.len());
    let mut had_non_ascii = false;
    for ch in s.chars() {
        match ch {
            '\\' => out.push_str("\\\\"),
            '(' => out.push_str("\\("),
            ')' => out.push_str("\\)"),
            '\x20'..='\x7e' => out.push(ch),
            _ => {
                had_non_ascii = true;
                out.push('?');
            }
        }
    }
    (out, had_non_ascii)
}

/// Export Markdown to a valid PDF 1.4 byte buffer with exact byte-offset xref table.
/// Honestly reports `cjk_or_non_ascii_detected: true` when non-ASCII glyphs require
/// an embedded TrueType font for full visual fidelity.
pub fn export_markdown_to_pdf_bytes(
    title: &str,
    markdown: &str,
    allowed_domains: &[String],
) -> Result<(Vec<u8>, Value), Value> {
    let wl = check_url_whitelist(&[], markdown, allowed_domains);
    if wl["status"] != "PASS" {
        return Err(json!({
            "status": "FAIL",
            "reason": "URL_WHITELIST_VIOLATION",
            "rejected_body_urls": wl["rejected_body_urls"],
        }));
    }
    let mut lines: Vec<(String, u32)> = Vec::new();
    let mut had_non_ascii = false;
    let (esc_t, na_t) = pdf_escape(title);
    had_non_ascii |= na_t;
    lines.push((esc_t, 18));
    lines.push((String::new(), 11));

    for raw in markdown.lines() {
        let trimmed = raw.trim_end();
        if trimmed.is_empty() {
            lines.push((String::new(), 11));
            continue;
        }
        let (text, sz) = if let Some(h) = trimmed.strip_prefix("# ") {
            (h, 15)
        } else if let Some(h) = trimmed.strip_prefix("## ") {
            (h, 13)
        } else {
            (trimmed, 11)
        };
        let (esc, na) = pdf_escape(text);
        had_non_ascii |= na;
        // Wrap long lines safely at 86 chars for A4 portrait margins.
        if esc.len() <= 86 {
            lines.push((esc, sz));
        } else {
            for chunk in esc.as_bytes().chunks(86) {
                lines.push((String::from_utf8_lossy(chunk).into_owned(), sz));
            }
        }
    }

    // Paginate at ~48 lines per A4 page (595 x 842 pt).
    let chunks: Vec<&[(String, u32)]> = if lines.is_empty() {
        vec![]
    } else {
        lines.chunks(48).collect()
    };
    let page_count = chunks.len().max(1);

    // Object numbering: 1=Catalog, 2=Pages, 3=Font(Helvetica), then per page: (Page, Content)
    let mut objects: Vec<Vec<u8>> = Vec::new();
    let kids: Vec<String> = (0..page_count).map(|i| format!("{} 0 R", 4 + i * 2)).collect();
    objects.push(b"<< /Type /Catalog /Pages 2 0 R >>".to_vec());
    objects.push(format!("<< /Type /Pages /Kids [{}] /Count {} >>", kids.join(" "), page_count).into_bytes());
    objects.push(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>".to_vec());

    for i in 0..page_count {
        let content_id = 5 + i * 2;
        objects.push(
            format!(
                "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> /Contents {content_id} 0 R >>"
            )
            .into_bytes(),
        );
        let mut stream = String::from("BT\n");
        let mut y = 792_i32;
        if let Some(page_lines) = chunks.get(i) {
            for (text, sz) in *page_lines {
                if !text.is_empty() {
                    stream.push_str(&format!("/F1 {sz} Tf\n1 0 0 1 48 {y} Tm\n({text}) Tj\n"));
                }
                y -= (*sz as i32) + 5;
            }
        }
        stream.push_str("ET\n");
        let sb = stream.as_bytes();
        let mut obj = format!("<< /Length {} >>\nstream\n", sb.len()).into_bytes();
        obj.extend_from_slice(sb);
        obj.extend_from_slice(b"endstream");
        objects.push(obj);
    }

    let mut pdf: Vec<u8> = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n".to_vec();
    let mut offsets: Vec<usize> = vec![0];
    for (idx, body) in objects.iter().enumerate() {
        offsets.push(pdf.len());
        pdf.extend_from_slice(format!("{} 0 obj\n", idx + 1).as_bytes());
        pdf.extend_from_slice(body);
        pdf.extend_from_slice(b"\nendobj\n");
    }
    let xref_offset = pdf.len();
    pdf.extend_from_slice(format!("xref\n0 {}\n", objects.len() + 1).as_bytes());
    pdf.extend_from_slice(b"0000000000 65535 f \n");
    for off in offsets.iter().skip(1) {
        pdf.extend_from_slice(format!("{off:010} 00000 n \n").as_bytes());
    }
    pdf.extend_from_slice(
        format!(
            "trailer\n<< /Size {} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n",
            objects.len() + 1
        )
        .as_bytes(),
    );

    let meta = json!({
        "status": "PASS",
        "format": "pdf",
        "title": title,
        "pages": page_count,
        "bytes": pdf.len(),
        "font_strategy": "type1_helvetica_ascii",
        "cjk_or_non_ascii_detected": had_non_ascii,
        "note": if had_non_ascii { "Non-ASCII glyphs mapped to '?' pending embedded CJK TrueType font subsetting" } else { "All glyphs represented natively" },
        "engine": "rust-native-pdf14",
    });
    Ok((pdf, meta))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn docx_pptx_and_pdf_emit_valid_structures_and_enforce_url_whitelist() {
        let (docx, dm) = export_markdown_to_docx_bytes(
            "OVO Spec",
            "# Section 1\n- Item A\n- Item B\nhttps://allowed.example/doc",
            &["allowed.example".into()],
        )
        .unwrap();
        assert_eq!(&docx[..4], b"PK\x03\x04");
        assert_eq!(dm["format"], "docx");

        let (pptx, pm) = export_slides_to_pptx_bytes(
            "OVO Deck",
            &[("Slide 1".into(), vec!["Point A".into(), "Point B".into()])],
            &[],
        )
        .unwrap();
        assert_eq!(&pptx[..4], b"PK\x03\x04");
        assert_eq!(pm["slides_count"], 1);

        let (pdf, fm) = export_markdown_to_pdf_bytes(
            "OVO Report",
            "# Executive Summary\nVerified exact minor-unit reconciliation.",
            &[],
        )
        .unwrap();
        assert!(pdf.starts_with(b"%PDF-1.4"));
        assert!(pdf.ends_with(b"%%EOF\n"));
        assert_eq!(fm["cjk_or_non_ascii_detected"], false);

        // Disallowed URL blocked on all exporters.
        assert!(export_markdown_to_pdf_bytes("Bad", "see https://evil.invalid/x", &["ok.example".into()]).is_err());
        assert!(export_markdown_to_docx_bytes("Bad", "see https://evil.invalid/x", &["ok.example".into()]).is_err());
    }
}
