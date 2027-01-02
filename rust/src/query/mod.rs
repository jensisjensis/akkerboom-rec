// Modified by David Fernández, 2026. See git history for details.

mod heuristic;
mod nw;
mod transpose;

use crate::decode;
use crate::ff_config;
use crate::index::schema::*;
use crate::index::TuneIndex;
use fnv::FnvHashSet as HashSet;
use serde::Serialize;
use std::collections::HashMap;
use std::fmt;
use transpose::PreparedContour;

pub struct QueryEngine {
    pub tune_index: Option<TuneIndex>,
    setting_ids_by_tune_id: HashMap<TuneID, Vec<SettingID>>,
    prepared_settings: HashMap<SettingID, PreparedContour>,
    num_repass: usize,
    num_output: usize,
    // How many keys besides the original to try per setting. 0 disables
    // transposition, i.e. only matches in the key the setting is written in.
    pub transposition_candidates: usize,
}

#[derive(Debug, Serialize)]
pub struct TranscriptionQueryRecord {
    pub setting_id: SettingID,
    pub setting: Setting,
    pub display_name: String,
    pub aliases: Vec<String>,
    pub score: f32,
    // Semitones the recording was played above the setting (negative = below)
    pub transposition: i32,
}

#[derive(Debug, Serialize)]
pub struct NameQueryRecord {
    pub setting_id: SettingID,
    pub setting: Setting,
    pub display_name: String,
    pub aliases: Vec<String>,
}

pub type TranscriptionQueryResults = Vec<TranscriptionQueryRecord>;
pub type NameQueryResults = Vec<NameQueryRecord>;

impl QueryEngine {
    pub fn new() -> QueryEngine {
        QueryEngine {
            tune_index: None,
            setting_ids_by_tune_id: HashMap::new(),
            prepared_settings: HashMap::new(),
            num_repass: ff_config::QUERY_REPASS_SIZE,
            num_output: 100,
            transposition_candidates: ff_config::TRANSPOSITION_CANDIDATES,
        }
    }

    pub fn use_tune_index(&mut self, tune_index: TuneIndex) {
        // Build tune-IDs to setting-IDs map
        let mut setting_ids_by_tune_id: HashMap<TuneID, Vec<SettingID>> = HashMap::new();
        for (setting_id, setting) in &tune_index.settings {
            setting_ids_by_tune_id
                .entry(setting.tune_id.clone())
                .or_insert(Vec::new())
                .push(setting_id.clone());
        }

        for (_, setting_ids) in setting_ids_by_tune_id.iter_mut() {
            setting_ids.sort();
        }

        self.setting_ids_by_tune_id = setting_ids_by_tune_id;
        self.prepared_settings = tune_index
            .settings
            .iter()
            .map(|(setting_id, setting)| {
                (setting_id.clone(), PreparedContour::new(&setting.contour))
            })
            .collect();
        self.tune_index = Some(tune_index);
    }

    pub fn run_contour_query(
        self: &Self,
        contour: &decode::types::ContourString,
    ) -> Result<TranscriptionQueryResults, QueryError> {
        match &self.tune_index {
            None => Err(QueryError),
            Some(tune_index) => {
                let query = PreparedContour::new(contour);
                //
                // === Heuristic search ===
                // First pass: fast, but inaccurate. Good for eliminating many poor candidates.
                //
                // let nowh = Instant::now();
                let mut first_search =
                    heuristic::run_transcription_query(&query, &self.prepared_settings);
                first_search.truncate(self.num_repass);
                // eprintln!("Heuristic search took {:.2?}", nowh.elapsed());
                //
                // === Full search ===
                // Second pass: slow, but accurate. Good for refining a shortlist of candidates.
                //
                // let nowf = Instant::now();
                let mut second_search: Vec<(SettingID, f32, i32)> = Vec::new();
                for (setting_id, _) in &first_search {
                    let setting = &self.prepared_settings[setting_id];
                    let (score, shift) = transpose::candidate_shifts(
                        &query.histogram,
                        &setting.histogram,
                        self.transposition_candidates,
                    )
                    .into_iter()
                    .map(|shift| {
                        let mut score =
                            nw::needleman_wunsch(&query.pitches, &setting.pitches, shift);
                        if shift != 0 {
                            score *= ff_config::TRANSPOSED_SCORE_FACTOR;
                        }
                        (score, shift)
                    })
                    .fold((-f32::INFINITY, 0), |best, x| if x.0 > best.0 { x } else { best });
                    second_search.push((setting_id.clone(), score, shift));
                }
                let mut sorted_rankings: Vec<_> = second_search.into_iter().collect();
                sorted_rankings.sort_by(|x, y| y.1.partial_cmp(&x.1).unwrap());
                let mut results: TranscriptionQueryResults = Vec::new();

                let mut tune_ids_in_results: HashSet<TuneID> = HashSet::default();

                for (setting_id, score, shift) in sorted_rankings.iter() {
                    let setting = &tune_index.settings[setting_id];
                    if tune_ids_in_results.contains(&setting.tune_id) {
                        continue;
                    }

                    tune_ids_in_results.insert(setting.tune_id.clone());
                    let tune_aliases = tune_index.aliases.get(&setting.tune_id).unwrap();
                    results.push(TranscriptionQueryRecord {
                        setting_id: setting_id.clone(),
                        setting: setting.clone(),
                        score: *score,
                        // Query pitch p matched setting pitch p + shift
                        transposition: -*shift,
                        display_name: tune_aliases[0].clone(),
                        aliases: tune_aliases[1..].to_vec(),
                    });

                    if results.len() >= self.num_output {
                        break;
                    }
                }

                // eprintln!("Full search took {:.2?}", nowf.elapsed());
                Ok(results)
            }
        }
    }

    pub fn run_name_query(self: &Self, query: &String) -> Result<NameQueryResults, QueryError> {
        match &self.tune_index {
            None => Err(QueryError),
            Some(tune_index) => {
                let mut scored_names: Vec<heuristic::ScoredName> =
                    heuristic::run_name_query(query, &tune_index);

                // scored_names.sort_unstable_by(|a, b| b.ngram_score.partial_cmp(&a.ngram_score).unwrap());

                scored_names.sort_unstable_by(
                    |a, b| match b.ngram_score.partial_cmp(&a.ngram_score).unwrap() {
                        std::cmp::Ordering::Less => std::cmp::Ordering::Less,
                        std::cmp::Ordering::Greater => std::cmp::Ordering::Greater,
                        std::cmp::Ordering::Equal => {
                            let a_alias_len =
                                &tune_index.aliases.get(&a.tune_id).unwrap()[a.alias_index].len();
                            let b_alias_len =
                                &tune_index.aliases.get(&b.tune_id).unwrap()[b.alias_index].len();
                            a_alias_len.cmp(b_alias_len)
                        }
                    },
                );

                let mut tune_ids_in_results: HashSet<TuneID> = HashSet::default();

                let top_scores: NameQueryResults = scored_names
                    .iter()
                    .filter(|t| tune_ids_in_results.insert(t.tune_id.clone()))
                    .map(|t| {
                        let tune_aliases = tune_index.aliases.get(&t.tune_id).unwrap();

                        let setting_id = self
                            .setting_ids_from_tune_id(t.tune_id.clone())
                            .unwrap()[0]
                            .clone();

                        let setting = tune_index
                            .settings
                            .get(&setting_id)
                            .unwrap()
                            .clone();

                        NameQueryRecord {
                            setting_id,
                            setting,
                            display_name: tune_aliases[0].clone(),
                            aliases: tune_aliases[1..].to_vec(),
                        }
                    })
                    .collect();

                Ok(top_scores)
            }
        }
    }

    pub fn setting_ids_from_tune_id(&self, tune_id: TuneID) -> Result<&Vec<SettingID>, QueryError> {
        Ok(self
            .setting_ids_by_tune_id
            .get(&tune_id)
            .ok_or(format!("missing tune ID {}", tune_id))
            .unwrap())
    }
}

pub struct QueryError;

impl fmt::Debug for QueryError {
    fn fmt(&self, f: &mut fmt::Formatter) -> fmt::Result {
        write!(f, "query engine has not loaded index")
    }
}
