//! Deterministic pure-Rust hybrid retrieval index:
//! BM25 lexical scoring + feature-hashed dense L2-normalized vectors (CJK 2/3-grams + words)
//! fused with Reciprocal Rank Fusion (RRF, k=60). Zero external model weights required.
use crate::strategy::{ExperienceCard, ExperienceLibrary};
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet, HashMap};

pub const EMBEDDING_DIM: usize = 256;
pub const RRF_K: f32 = 60.0;

#[derive(Debug, Clone)]
struct IndexedDoc {
    id: String,
    product: String,
    title: String,
    retracted: bool,
    embedding: Vec<f32>,
    term_freqs: HashMap<String, u32>,
    doc_len: u32,
}

#[derive(Debug, Clone)]
pub struct HybridHit {
    pub id: String,
    pub product: String,
    pub title: String,
    pub rrf_score: f32,
    pub bm25_score: f32,
    pub cosine_score: f32,
    pub bm25_rank: Option<usize>,
    pub vector_rank: Option<usize>,
}

impl HybridHit {
    pub fn to_json(&self) -> Value {
        json!({
            "id": self.id,
            "product": self.product,
            "title": self.title,
            "rrf_score": ((self.rrf_score * 10_000.0).round() / 10_000.0),
            "bm25_score": ((self.bm25_score * 1000.0).round() / 1000.0),
            "cosine_score": ((self.cosine_score * 1000.0).round() / 1000.0),
            "bm25_rank": self.bm25_rank,
            "vector_rank": self.vector_rank,
        })
    }
}

pub struct HybridIndex {
    docs: Vec<IndexedDoc>,
    doc_freq: HashMap<String, u32>,
    inverted: HashMap<String, Vec<(usize, u32)>>,
    avg_doc_len: f32,
    dim: usize,
}

impl HybridIndex {
    pub fn build_from_library(lib: &ExperienceLibrary) -> Self {
        let mut docs = Vec::new();
        for card in lib.active_cards() {
            docs.push(doc_from_card(card));
        }
        Self::from_raw_docs(docs, EMBEDDING_DIM)
    }

    /// Build a hybrid index from arbitrary `(id, product, title, text)` tuples
    /// (used for 50,000-doc local scale benchmarking and non-card corpus search).
    pub fn build_from_texts(items: Vec<(String, String, String, String)>) -> Self {
        let docs = items
            .into_iter()
            .map(|(id, product, title, text)| {
                let mut tf = HashMap::new();
                let toks = extract_hybrid_tokens(&format!("{title} {text}"));
                let doc_len = toks.len() as u32;
                for t in &toks {
                    *tf.entry(t.clone()).or_insert(0) += 1;
                }
                let embedding = hash_embed(&toks, EMBEDDING_DIM);
                IndexedDoc {
                    id,
                    product,
                    title,
                    retracted: false,
                    embedding,
                    term_freqs: tf,
                    doc_len,
                }
            })
            .collect();
        Self::from_raw_docs(docs, EMBEDDING_DIM)
    }

    fn from_raw_docs(docs: Vec<IndexedDoc>, dim: usize) -> Self {
        let mut doc_freq: HashMap<String, u32> = HashMap::new();
        let mut inverted: HashMap<String, Vec<(usize, u32)>> = HashMap::new();
        let mut total_len: u64 = 0;
        for (doc_idx, d) in docs.iter().enumerate() {
            total_len += d.doc_len as u64;
            for (tok, &freq) in &d.term_freqs {
                *doc_freq.entry(tok.clone()).or_insert(0) += 1;
                inverted.entry(tok.clone()).or_default().push((doc_idx, freq));
            }
        }
        let avg_doc_len = if docs.is_empty() {
            1.0
        } else {
            (total_len as f32 / docs.len() as f32).max(1.0)
        };
        Self {
            docs,
            doc_freq,
            inverted,
            avg_doc_len,
            dim,
        }
    }

    pub fn doc_count(&self) -> usize {
        self.docs.len()
    }

    pub fn search(&self, query: &str, limit: usize) -> Vec<HybridHit> {
        self.search_filtered(query, limit, &BTreeSet::new(), None)
    }

    pub fn search_filtered(
        &self,
        query: &str,
        limit: usize,
        excluded_ids: &BTreeSet<String>,
        product_filter: Option<&str>,
    ) -> Vec<HybridHit> {
        if self.docs.is_empty() || limit == 0 {
            return Vec::new();
        }
        let q_toks = extract_hybrid_tokens(query);
        if q_toks.is_empty() {
            return Vec::new();
        }
        let q_vec = hash_embed(&q_toks, self.dim);
        let q_unique: BTreeSet<&String> = q_toks.iter().collect();

        // 1. BM25 scoring via inverted index
        let n = self.docs.len() as f32;
        let k1 = 1.2_f32;
        let b = 0.75_f32;
        let mut bm25_map: HashMap<usize, f32> = HashMap::new();
        for tok in &q_unique {
            let Some(postings) = self.inverted.get(*tok) else {
                continue;
            };
            let df = *self.doc_freq.get(*tok).unwrap_or(&0) as f32;
            let idf = ((n - df + 0.5) / (df + 0.5) + 1.0).ln();
            for &(doc_idx, tf) in postings {
                let d = &self.docs[doc_idx];
                if d.retracted || excluded_ids.contains(&d.id) {
                    continue;
                }
                if let Some(pf) = product_filter {
                    if !d.product.eq_ignore_ascii_case(pf) {
                        continue;
                    }
                }
                let tf_f = tf as f32;
                let denom = tf_f + k1 * (1.0 - b + b * (d.doc_len as f32 / self.avg_doc_len));
                *bm25_map.entry(doc_idx).or_insert(0.0) += idf * (tf_f * (k1 + 1.0)) / denom;
            }
        }
        let mut bm25_ranked: Vec<(usize, f32)> = bm25_map.into_iter().collect();
        bm25_ranked.sort_by(|a, b| b.1.total_cmp(&a.1));
        bm25_ranked.truncate((limit * 4).max(40));

        // 2. Dense cosine similarity over normalized feature-hashed vectors
        let mut vec_ranked: Vec<(usize, f32)> = Vec::new();
        for (doc_idx, d) in self.docs.iter().enumerate() {
            if d.retracted || excluded_ids.contains(&d.id) {
                continue;
            }
            if let Some(pf) = product_filter {
                if !d.product.eq_ignore_ascii_case(pf) {
                    continue;
                }
            }
            let sim = dot(&q_vec, &d.embedding);
            if sim > 0.0 {
                vec_ranked.push((doc_idx, sim));
            }
        }
        vec_ranked.sort_by(|a, b| b.1.total_cmp(&a.1));
        vec_ranked.truncate((limit * 4).max(40));

        // 3. Reciprocal Rank Fusion (RRF)
        let mut fused: BTreeMap<usize, (f32, f32, f32, Option<usize>, Option<usize>)> = BTreeMap::new();
        for (rank, &(idx, score)) in bm25_ranked.iter().enumerate() {
            let entry = fused.entry(idx).or_insert((0.0, 0.0, 0.0, None, None));
            entry.0 += 1.0 / (RRF_K + rank as f32 + 1.0);
            entry.1 = score;
            entry.3 = Some(rank + 1);
        }
        for (rank, &(idx, score)) in vec_ranked.iter().enumerate() {
            let entry = fused.entry(idx).or_insert((0.0, 0.0, 0.0, None, None));
            entry.0 += 1.0 / (RRF_K + rank as f32 + 1.0);
            entry.2 = score;
            entry.4 = Some(rank + 1);
        }

        let mut hits: Vec<HybridHit> = fused
            .into_iter()
            .map(|(idx, (rrf_score, bm25_score, cosine_score, bm25_rank, vector_rank))| {
                let d = &self.docs[idx];
                HybridHit {
                    id: d.id.clone(),
                    product: d.product.clone(),
                    title: d.title.clone(),
                    rrf_score,
                    bm25_score,
                    cosine_score,
                    bm25_rank,
                    vector_rank,
                }
            })
            .collect();
        hits.sort_by(|a, b| {
            b.rrf_score
                .total_cmp(&a.rrf_score)
                .then_with(|| a.id.cmp(&b.id))
        });
        hits.truncate(limit);
        hits
    }
}

fn doc_from_card(card: &ExperienceCard) -> IndexedDoc {
    let text = format!(
        "{} {} {} {} {} {} {}",
        card.id.replace('-', " "),
        card.title,
        card.mechanism,
        card.principle,
        card.symptoms.join(" "),
        card.tags.join(" "),
        card.audience
    );
    let toks = extract_hybrid_tokens(&text);
    let doc_len = toks.len() as u32;
    let mut tf = HashMap::new();
    for t in &toks {
        *tf.entry(t.clone()).or_insert(0) += 1;
    }
    let embedding = hash_embed(&toks, EMBEDDING_DIM);
    IndexedDoc {
        id: card.id.clone(),
        product: card.product.clone(),
        title: card.title.clone(),
        retracted: card.retracted,
        embedding,
        term_freqs: tf,
        doc_len,
    }
}

fn is_cjk(c: char) -> bool {
    matches!(c as u32, 0x4E00..=0x9FFF | 0x3400..=0x4DBF)
}

/// Tokenize mixed Chinese/English text into word tokens, CJK 2-grams/3-grams,
/// and ASCII prefix trigrams for robust zero-dependency semantic matching.
pub fn extract_hybrid_tokens(text: &str) -> Vec<String> {
    let lower = text.to_lowercase();
    let mut out = Vec::new();
    let mut word = String::new();
    let mut cjk: Vec<char> = Vec::new();

    let flush_word = |w: &mut String, out: &mut Vec<String>| {
        if !w.is_empty() {
            out.push(std::mem::take(w));
        }
    };
    let flush_cjk = |cs: &mut Vec<char>, out: &mut Vec<String>| {
        if cs.len() == 1 {
            out.push(cs[0].to_string());
        } else {
            for win in cs.windows(2) {
                let mut s = String::with_capacity(8);
                s.push(win[0]);
                s.push(win[1]);
                out.push(s);
            }
            for win in cs.windows(3) {
                let mut s = String::with_capacity(12);
                s.push(win[0]);
                s.push(win[1]);
                s.push(win[2]);
                out.push(s);
            }
        }
        cs.clear();
    };

    for ch in lower.chars() {
        if is_cjk(ch) {
            flush_word(&mut word, &mut out);
            cjk.push(ch);
        } else if ch.is_ascii_alphanumeric() || ch == '_' {
            flush_cjk(&mut cjk, &mut out);
            word.push(ch);
        } else {
            flush_word(&mut word, &mut out);
            flush_cjk(&mut cjk, &mut out);
        }
    }
    flush_word(&mut word, &mut out);
    flush_cjk(&mut cjk, &mut out);
    out
}

fn fnv1a_64(bytes: &[u8]) -> u64 {
    let mut h: u64 = 0xcbf2_9ce4_8422_2325;
    for &b in bytes {
        h ^= b as u64;
        h = h.wrapping_mul(0x0100_0000_01b3);
    }
    h
}

pub fn hash_embed(tokens: &[String], dim: usize) -> Vec<f32> {
    let mut vec = vec![0.0_f32; dim];
    for tok in tokens {
        let h = fnv1a_64(tok.as_bytes());
        let bucket = (h as usize) % dim;
        let sign = if (h >> 63) == 0 { 1.0_f32 } else { -1.0_f32 };
        vec[bucket] += sign;
        // Second hash bucket lowers collision variance.
        let h2 = fnv1a_64(&h.to_le_bytes());
        let bucket2 = (h2 as usize) % dim;
        let sign2 = if (h2 >> 63) == 0 { 0.5_f32 } else { -0.5_f32 };
        vec[bucket2] += sign2;
    }
    let norm = vec.iter().map(|v| v * v).sum::<f32>().sqrt();
    if norm > 0.0 {
        for v in &mut vec {
            *v /= norm;
        }
    }
    vec
}

#[inline]
fn dot(a: &[f32], b: &[f32]) -> f32 {
    a.iter().zip(b.iter()).map(|(x, y)| x * y).sum()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn hybrid_rrf_retrieves_chinese_and_english_queries() {
        let docs = vec![
            (
                "c1".into(),
                "growovo".into(),
                "分批预约引导".into(),
                "人工每天只能服务十人时，注册保持开放，辅导分批预约".into(),
            ),
            (
                "c2".into(),
                "adovo".into(),
                "退款异常排查".into(),
                "高退款率与平台虚高归因同时出现时并行核对订单".into(),
            ),
            (
                "c3".into(),
                "verovo".into(),
                "多币种结算".into(),
                "USD and EUR invoice reconciliation in exact minor units".into(),
            ),
        ];
        let idx = HybridIndex::build_from_texts(docs);
        let hits = idx.search("每天只能接待十个用户", 2);
        assert!(!hits.is_empty());
        assert_eq!(hits[0].id, "c1");
        let hits_en = idx.search("invoice reconciliation minor units", 2);
        assert_eq!(hits_en[0].id, "c3");
    }
}
