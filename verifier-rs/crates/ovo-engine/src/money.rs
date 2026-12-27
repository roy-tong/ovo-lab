//! Exact minor-unit multi-currency money arithmetic.
//!
//! Never uses floating point for financial sums and never silently adds values
//! across different currencies without an explicit FX table.
use serde_json::{json, Value};
use std::collections::BTreeMap;

/// Canonical ISO-4217 minor-unit scale shared by Verovo, Adovo, and all family crates.
pub fn currency_scale(ccy: &str) -> u8 {
    let c = ccy.trim();
    if c.eq_ignore_ascii_case("JPY")
        || c.eq_ignore_ascii_case("KRW")
        || c.eq_ignore_ascii_case("VND")
        || c.eq_ignore_ascii_case("CLP")
        || c.eq_ignore_ascii_case("ISK")
        || c.eq_ignore_ascii_case("UGX")
        || c.eq_ignore_ascii_case("RWF")
    {
        return 0;
    }
    if c.eq_ignore_ascii_case("BHD")
        || c.eq_ignore_ascii_case("JOD")
        || c.eq_ignore_ascii_case("KWD")
        || c.eq_ignore_ascii_case("OMR")
        || c.eq_ignore_ascii_case("TND")
        || c.eq_ignore_ascii_case("LYD")
    {
        return 3;
    }
    2
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Money {
    pub minor: i128,
    pub currency: String,
    pub scale: u8,
}

impl Money {
    pub fn new(minor: i128, currency: impl Into<String>, scale: u8) -> Self {
        Self {
            minor,
            currency: currency.into().trim().to_ascii_uppercase(),
            scale,
        }
    }

    pub fn zero(currency: impl Into<String>, scale: u8) -> Self {
        Self::new(0, currency, scale)
    }

    pub fn checked_add(&self, other: &Money) -> Result<Money, String> {
        if self.currency != other.currency {
            return Err(format!(
                "MIXED_CURRENCIES: cannot add {} and {} without explicit FX table",
                self.currency, other.currency
            ));
        }
        if self.scale != other.scale {
            return Err(format!(
                "SCALE_MISMATCH: {} scale {} vs {}",
                self.currency, self.scale, other.scale
            ));
        }
        let sum = self
            .minor
            .checked_add(other.minor)
            .ok_or_else(|| "MONEY_OVERFLOW".to_string())?;
        Ok(Money::new(sum, &self.currency, self.scale))
    }

    pub fn checked_sub(&self, other: &Money) -> Result<Money, String> {
        self.checked_add(&Money::new(-other.minor, &other.currency, other.scale))
    }

    pub fn format_decimal(&self) -> String {
        let neg = self.minor < 0;
        let abs = self.minor.unsigned_abs();
        if self.scale == 0 {
            return if neg { format!("-{abs}") } else { abs.to_string() };
        }
        let factor = 10_u128.pow(self.scale as u32);
        let whole = abs / factor;
        let frac = abs % factor;
        let sign = if neg { "-" } else { "" };
        format!("{sign}{whole}.{frac:0width$}", width = self.scale as usize)
    }

    pub fn to_json(&self) -> Value {
        json!({
            "minor": self.minor.to_string(),
            "decimal": self.format_decimal(),
            "currency": self.currency,
            "scale": self.scale,
        })
    }
}

/// Group amounts strictly by currency (never summing across currencies).
#[derive(Debug, Default, Clone)]
pub struct MultiCurrencyTotals {
    buckets: BTreeMap<String, Money>,
}

impl MultiCurrencyTotals {
    pub fn add(&mut self, amount: &Money) -> Result<(), String> {
        if let Some(existing) = self.buckets.get(&amount.currency) {
            let next = existing.checked_add(amount)?;
            self.buckets.insert(amount.currency.clone(), next);
        } else {
            self.buckets.insert(amount.currency.clone(), amount.clone());
        }
        Ok(())
    }

    pub fn currencies(&self) -> Vec<String> {
        self.buckets.keys().cloned().collect()
    }

    pub fn is_mixed(&self) -> bool {
        self.buckets.len() > 1
    }

    pub fn get(&self, currency: &str) -> Option<&Money> {
        self.buckets.get(&currency.trim().to_ascii_uppercase())
    }

    pub fn to_json(&self) -> Value {
        let mut map = serde_json::Map::new();
        for (k, v) in &self.buckets {
            map.insert(k.clone(), v.to_json());
        }
        Value::Object(map)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rejects_mixed_currency_addition() {
        let usd = Money::new(10000, "usd", 2);
        let eur = Money::new(10000, "EUR", 2);
        let err = usd.checked_add(&eur).unwrap_err();
        assert!(err.contains("MIXED_CURRENCIES"));
    }

    #[test]
    fn formats_exact_minor_units_without_float() {
        assert_eq!(Money::new(12345, "USD", 2).format_decimal(), "123.45");
        assert_eq!(Money::new(-5, "USD", 2).format_decimal(), "-0.05");
        assert_eq!(Money::new(1000, "JPY", 0).format_decimal(), "1000");
        assert_eq!(Money::new(1400, "JPY", currency_scale("JPY")).format_decimal(), "1400");
        assert_eq!(Money::new(1400, "KWD", currency_scale("KWD")).format_decimal(), "1.400");
        assert_eq!(Money::new(1400, "USD", currency_scale("USD")).format_decimal(), "14.00");
    }
}
