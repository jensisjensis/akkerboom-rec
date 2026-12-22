// Modified by David Fernández, 2026. See git history for details.

use crate::ff_config;
use crate::index::schema::*;
use crate::index::TuneIndex;
use crate::query::transpose::PreparedContour;
use aho_corasick::{AhoCorasick, Match};
use std::collections::HashMap;

pub struct ScoredName {
    pub tune_id: TuneID,
    pub alias_index: usize,
    pub ngram_score: f32,
}

/// Vereinheitlicht häufige deutsche und skandinavische Schreibweisen.
/// Beispielsweise werden å/ä zu a, ø zu o und æ zu ae.
fn normalize_name_search(value: &str) -> String {
    let mut normalized = String::new();

    for character in value.chars().flat_map(|character| character.to_lowercase()) {
        match character {
            'à' | 'á' | 'â' | 'ã' | 'ä' | 'å' | 'ā' | 'ă' | 'ą' | 'ǎ' | 'ȧ' | 'ạ' => {
                normalized.push('a');
            }
            'æ' => normalized.push_str("ae"),
            'ç' | 'ć' | 'ĉ' | 'ċ' | 'č' => normalized.push('c'),
            'ď' | 'đ' => normalized.push('d'),
            'è' | 'é' | 'ê' | 'ë' | 'ē' | 'ĕ' | 'ė' | 'ę' | 'ě' => {
                normalized.push('e');
            }
            'ĝ' | 'ğ' | 'ġ' | 'ģ' => normalized.push('g'),
            'ĥ' | 'ħ' => normalized.push('h'),
            'ì' | 'í' | 'î' | 'ï' | 'ĩ' | 'ī' | 'ĭ' | 'į' | 'ı' | 'ǐ' => {
                normalized.push('i');
            }
            'ĵ' => normalized.push('j'),
            'ķ' => normalized.push('k'),
            'ĺ' | 'ļ' | 'ľ' | 'ł' => normalized.push('l'),
            'ñ' | 'ń' | 'ņ' | 'ň' | 'ŋ' => normalized.push('n'),
            'ò' | 'ó' | 'ô' | 'õ' | 'ö' | 'ø' | 'ō' | 'ŏ' | 'ő' | 'ǒ' => {
                normalized.push('o');
            }
            'œ' => normalized.push_str("oe"),
            'ŕ' | 'ŗ' | 'ř' => normalized.push('r'),
            'ß' => normalized.push_str("ss"),
            'ś' | 'ŝ' | 'ş' | 'š' => normalized.push('s'),
            'ţ' | 'ť' => normalized.push('t'),
            'þ' => normalized.push_str("th"),
            'ð' => normalized.push('d'),
            'ù' | 'ú' | 'û' | 'ü' | 'ũ' | 'ū' | 'ŭ' | 'ů' | 'ű' | 'ų' | 'ǔ' => {
                normalized.push('u');
            }
            'ŵ' => normalized.push('w'),
            'ý' | 'ÿ' | 'ŷ' => normalized.push('y'),
            'ź' | 'ż' | 'ž' => normalized.push('z'),
            other => normalized.push(other),
        }
    }

    normalized
}

/// Erkennt Kennungen der Form A1 oder A-1 und gibt sie ohne Bindestrich zurück.
/// Andere Suchbegriffe, etwa „A-1 Malung“, liefern None.
fn compact_code(value: &str) -> Option<String> {
    let value = value.trim();

    if let Some((letters, digits)) = value.split_once('-') {
        if letters.is_empty()
            || digits.is_empty()
            || digits.contains('-')
            || !letters.chars().all(|character| character.is_ascii_alphabetic())
            || !digits.chars().all(|character| character.is_ascii_digit())
        {
            return None;
        }

        return Some(format!("{letters}{digits}").to_ascii_lowercase());
    }

    let first_digit = value.find(|character: char| character.is_ascii_digit())?;
    let (letters, digits) = value.split_at(first_digit);

    if letters.is_empty()
        || digits.is_empty()
        || !letters.chars().all(|character| character.is_ascii_alphabetic())
        || !digits.chars().all(|character| character.is_ascii_digit())
    {
        return None;
    }

    Some(value.to_ascii_lowercase())
}

/// Prüft, ob ein Alias die vollständige Kennung als abgegrenzte Bestandteile
/// enthält. So passt A-1 zu A1 oder A-1, aber nicht zu A-10 oder A-11.
fn alias_contains_code(alias: &str, code: &str) -> bool {
    let tokens: Vec<&str> = alias
        .split(|character: char| !character.is_ascii_alphanumeric())
        .filter(|token| !token.is_empty())
        .collect();

    for start in 0..tokens.len() {
        let mut candidate = String::new();

        for token in tokens.iter().skip(start) {
            candidate.push_str(token);

            if candidate == code {
                return true;
            }

            if candidate.len() >= code.len() {
                break;
            }
        }
    }

    false
}

pub fn run_transcription_query(
    query: &PreparedContour,
    prepared_settings: &HashMap<SettingID, PreparedContour>,
) -> Vec<(SettingID, usize)> {
    // Count shared n-grams of note intervals rather than of absolute pitches,
    // so that a tune played in a different key isn't dropped from the shortlist.
    let ngrams = ngrams_str(&query.intervals, ff_config::QUERY_NGRAM_SIZE_INTERVAL);
    let mut ranked_settings: HashMap<SettingID, usize> = HashMap::new();
    let ac = AhoCorasick::new_auto_configured(&ngrams);

    for (setting_id, setting) in prepared_settings {
        let score = ac
            .find_overlapping_iter(&setting.intervals)
            .collect::<Vec<Match>>()
            .len();

        ranked_settings.insert(setting_id.to_string(), score);
    }

    let mut sorted_rankings: Vec<_> = ranked_settings.into_iter().collect();
    sorted_rankings.sort_by(|x, y| y.1.cmp(&x.1));
    sorted_rankings
}

pub fn run_name_query(query: &String, tune_index: &TuneIndex) -> Vec<ScoredName> {
    let normalized_query = normalize_name_search(query);
    let query_len = normalized_query.chars().count() as f32;
    let query_code = compact_code(&normalized_query);
    let ngrams = ngrams_str(&normalized_query, ff_config::QUERY_NGRAM_SIZE_NAME);

    let mut scored_names: Vec<ScoredName> = Vec::new();
    let ac = AhoCorasick::new_auto_configured(&ngrams);

    for (tune_id, aliases) in &tune_index.aliases {
        for (alias_id, alias) in aliases.iter().enumerate() {
            let normalized_alias = normalize_name_search(alias);

            let matches = ac
                .find_overlapping_iter(&normalized_alias)
                .collect::<Vec<Match>>()
                .len();

            let alias_len = normalized_alias.chars().count() as f32;
            let mut score =
                matches as f32 / f32::max(alias_len.sqrt(), query_len);

            // Vollständige Kennungen vor unscharfen N-Gramm-Treffern priorisieren.
            if query_code
                .as_ref()
                .map_or(false, |code| alias_contains_code(&normalized_alias, code))
            {
                score += 1_000_000.0;
            }

            scored_names.push(ScoredName {
                tune_id: tune_id.clone(),
                alias_index: alias_id,
                ngram_score: score,
            });
        }
    }

    scored_names
}

pub fn ngrams_str(query: &String, n: usize) -> Vec<String> {
    // n=2 -> 'bigram'
    // n=3 -> 'trigram'
    // etc.
    let mut grams: Vec<String> = Vec::new();
    let chars: Vec<char> = query.chars().collect();

    if chars.len() < n {
        grams.push(chars.iter().collect());
        return grams;
    }

    for i in 0..chars.len() - (n - 1) {
        let ngram: String = chars[i..i + n].iter().collect();
        grams.push(ngram);
    }

    grams
}
