#include "maxxen/config.hpp"

#include <algorithm>
#include <cctype>
#include <filesystem>
#include <fstream>
#include <map>
#include <sstream>
#include <variant>

namespace maxxen {

namespace {

using TomlValue = std::variant<std::string, long long, double, bool, std::vector<std::string>>;

std::string trim(const std::string& s) {
    size_t a = 0;
    while (a < s.size() && std::isspace(static_cast<unsigned char>(s[a]))) ++a;
    size_t b = s.size();
    while (b > a && std::isspace(static_cast<unsigned char>(s[b - 1]))) --b;
    return s.substr(a, b - a);
}

std::string stripComment(const std::string& line) {
    bool inQuote = false;
    bool escaped = false;
    for (size_t i = 0; i < line.size(); ++i) {
        char c = line[i];
        if (escaped) {
            escaped = false;
            continue;
        }
        if (c == '\\' && inQuote) {
            escaped = true;
            continue;
        }
        if (c == '"') {
            inQuote = !inQuote;
        } else if (c == '#' && !inQuote) {
            return line.substr(0, i);
        }
    }
    return line;
}

bool parseQuoted(const std::string& s, size_t& pos, std::string& out) {
    if (pos >= s.size() || s[pos] != '"') return false;
    ++pos;
    out.clear();
    while (pos < s.size()) {
        char c = s[pos++];
        if (c == '"') return true;
        if (c == '\\' && pos < s.size()) {
            char e = s[pos++];
            switch (e) {
                case 'n': out.push_back('\n'); break;
                case 't': out.push_back('\t'); break;
                case '\\': out.push_back('\\'); break;
                case '"': out.push_back('"'); break;
                default: out.push_back(e); break;
            }
        } else {
            out.push_back(c);
        }
    }
    return false;
}

bool parseStringArray(const std::string& raw, std::vector<std::string>& out) {
    std::string s = trim(raw);
    if (s.size() < 2 || s.front() != '[' || s.back() != ']') return false;
    out.clear();
    size_t pos = 1;
    while (pos < s.size()) {
        while (pos < s.size() && (std::isspace(static_cast<unsigned char>(s[pos])) || s[pos] == ',')) ++pos;
        if (pos >= s.size() || s[pos] == ']') break;
        std::string item;
        if (!parseQuoted(s, pos, item)) return false;
        out.push_back(item);
    }
    return true;
}

std::string resolveOptionalPath(const std::string& home, const std::string& raw) {
    if (raw.empty()) return "";
    return resolvePath(home, raw);
}

}  // namespace

std::string expandVars(const std::string& input, const std::string& home) {
    std::string out = input;
    const std::string key = "${MAXXEN_HOME}";
    size_t pos = 0;
    while ((pos = out.find(key, pos)) != std::string::npos) {
        out.replace(pos, key.size(), home);
        pos += home.size();
    }
    return out;
}

std::string resolvePath(const std::string& home, const std::string& raw) {
    if (raw.empty()) return "";
    std::string expanded = expandVars(raw, home);
    std::filesystem::path p(expanded);
    if (p.is_relative()) {
        p = std::filesystem::path(home) / p;
    }
    std::error_code ec;
    auto abs = std::filesystem::weakly_canonical(p, ec);
    if (!ec) return abs.string();
    return p.lexically_normal().string();
}

Config loadConfig(const std::string& configPath, const std::string& home, bool& found, std::string& err) {
    Config cfg;
    cfg.home = home;
    cfg.config_path = configPath;
    cfg.baseline_lock_path = (std::filesystem::path(home) / "config" / "baselines.lock").string();

    // Built-in defaults aligned with locked baselines
    cfg.primary = "stockfish";
    cfg.move_overhead_ms = 30;
    cfg.log_level = "error";
    cfg.autoThreadProfile = false;
    cfg.auto8tMinThreads = 8;
    cfg.autoSf4tThreads = 4;
    cfg.autoSf8tThreads = 8;
    cfg.autoSfMultipv = 1;

    cfg.stockfish.name = "stockfish";
    cfg.stockfish.enabled = true;
    cfg.stockfish.path = resolvePath(home, "engines/stockfish-19/stockfish.exe");
    cfg.stockfish.threads = 4;
    cfg.stockfish.hash_mb = 512;
    cfg.stockfish.multipv = 5;
    cfg.stockfish.move_overhead_ms = 30;
    cfg.stockfish.ready_timeout_ms = 30000;
    cfg.stockfish.search_grace_ms = 1000;

    cfg.lc0.name = "lc0";
    cfg.lc0.enabled = true;
    cfg.lc0.path = resolvePath(home, "engines/lc0/onnx-dml/lc0.exe");
    cfg.lc0.args = {"--backend=onnx-cpu"};
    cfg.lc0.weights = resolvePath(home, "engines/lc0/t1-256x10-distilled-swa-2432500.pb.gz");
    cfg.lc0.threads = 2;
    cfg.lc0.multipv = 3;
    cfg.lc0.minibatch_size = 1;
    cfg.lc0.ready_timeout_ms = 120000;
    cfg.lc0.search_grace_ms = 8000;
    // Lc0 MoveOverheadMs defaults to -1 (unset/compat) so existing configs do
    // not change UCI option behavior; profiles may opt in (e.g. 30 ms).
    cfg.lc0.move_overhead_ms = -1;
    cfg.lc0.syzygy_probe_depth = -1;
    cfg.lc0.syzygy_50move_rule = -1;

    cfg.triumviratus.name = "triumviratus";
    cfg.triumviratus.enabled = false;
    cfg.triumviratus.path = resolvePath(home, "engines/triumviratus/Triumviratus_9.0_windows_universal.exe");
    cfg.triumviratus.threads = 1;
    cfg.triumviratus.hash_mb = 512;
    cfg.triumviratus.multipv = 1;
    cfg.triumviratus.move_overhead_ms = 30;
    cfg.triumviratus.ready_timeout_ms = 30000;
    cfg.triumviratus.search_grace_ms = 1000;
    cfg.triumviratus.syzygy_probe_depth = -1;
    cfg.triumviratus.syzygy_50move_rule = -1;

    cfg.syzygy_dir = resolvePath(home, "bench/syzygy");
    cfg.syzygy_pieces = 5;
    cfg.stockfish.syzygy_dir = cfg.syzygy_dir;
    cfg.stockfish.syzygy_pieces = cfg.syzygy_pieces;
    cfg.triumviratus.syzygy_dir = cfg.syzygy_dir;
    cfg.triumviratus.syzygy_pieces = cfg.syzygy_pieces;

    // Fusion + data defaults
    cfg.fusion.mode = "hybrid";
    cfg.fusion.disagreementEvalGapCp = 80;
    cfg.fusion.consensusEarlyStop = false;
    cfg.fusion.useSfWdl = false;
    cfg.fusion.useLc0Cp = false;
    cfg.fusion.missingPenalty = 0.08;
    cfg.fusion.missingPenaltyClamp = false;
    cfg.fusion.sfMpv1Compat = false;
    cfg.fusion.sfMpv1TrustPenalty = 0.0;
    cfg.fusion.sfMpv1TrustCp = 100;
    cfg.fusion.useTriWdl = false;
    cfg.fusion.tacticalMarginCp = 90;
    cfg.fusion.tacticalFloorCp = 300;
    cfg.fusion.wSfOpening = 0.50;
    cfg.fusion.wLc0Opening = 0.50;
    cfg.fusion.wSfMiddlegame = 0.40;
    cfg.fusion.wLc0Middlegame = 0.60;
    cfg.fusion.wSfTactical = 0.80;
    cfg.fusion.wLc0Tactical = 0.20;
    cfg.fusion.wSfEndgame = 0.70;
    cfg.fusion.wLc0Endgame = 0.30;
    cfg.fusion.wTriOpening = 0.50;
    cfg.fusion.wTriMiddlegame = 0.50;
    cfg.fusion.wTriTactical = 0.35;
    cfg.fusion.wTriEndgame = 0.45;
    cfg.fusion.triMissingPenalty = -1.0;
    cfg.fusion.triAgreementBonus = 0.01;
    cfg.fusion.triRankerCompat = false;
    cfg.fusion.rankerEnabled = true;
    cfg.fusion.rankerModelPath = resolvePath(home, "models/maxxen1.0.0.ranker");
    cfg.fusion.rankerWeight = 0.25;
    cfg.fusion.rankerConfidenceThreshold = 0.25;
    cfg.fusion.stageDir = resolvePath(home, "stage");
    cfg.fusion.logDisagreements = true;
    cfg.fusion.logAll = false;
    cfg.fusion.gameIdPrefix = "maxxen";

    std::ifstream in(configPath);
    if (!in.is_open()) {
        found = false;
        err = "Config file not found, using built-in defaults: " + configPath;
        return cfg;
    }
    found = true;

    std::map<std::string, TomlValue> kv;
    kv["identity.baseline_lock"] = std::string("config/baselines.lock");
    kv["engine.primary"] = cfg.primary;
    kv["engine.move_overhead_ms"] = static_cast<long long>(cfg.move_overhead_ms);
    kv["engine.log_level"] = cfg.log_level;
    kv["engine.auto_thread_profile"] = cfg.autoThreadProfile;
    kv["engine.auto_8t_min_threads"] = static_cast<long long>(cfg.auto8tMinThreads);
    kv["engine.auto_sf_4t_threads"] = static_cast<long long>(cfg.autoSf4tThreads);
    kv["engine.auto_sf_8t_threads"] = static_cast<long long>(cfg.autoSf8tThreads);
    kv["engine.auto_sf_multipv"] = static_cast<long long>(cfg.autoSfMultipv);

    kv["engines.stockfish.enabled"] = cfg.stockfish.enabled;
    kv["engines.stockfish.path"] = std::filesystem::path(cfg.stockfish.path).generic_string();
    kv["engines.stockfish.args"] = std::vector<std::string>{};
    kv["engines.stockfish.threads"] = static_cast<long long>(cfg.stockfish.threads);
    kv["engines.stockfish.hash_mb"] = static_cast<long long>(cfg.stockfish.hash_mb);
    kv["engines.stockfish.multipv"] = static_cast<long long>(cfg.stockfish.multipv);
    kv["engines.stockfish.move_overhead_ms"] = static_cast<long long>(cfg.stockfish.move_overhead_ms);
    kv["engines.stockfish.ready_timeout_ms"] = static_cast<long long>(cfg.stockfish.ready_timeout_ms);
    kv["engines.stockfish.search_grace_ms"] = static_cast<long long>(cfg.stockfish.search_grace_ms);
    kv["engines.stockfish.eval_file"] = std::string("");
    kv["engines.stockfish.syzygy_dir"] = std::string("");
    kv["engines.stockfish.syzygy_pieces"] = static_cast<long long>(-1);
    kv["engines.stockfish.syzygy_probe_depth"] = static_cast<long long>(-1);
    kv["engines.stockfish.syzygy_50move_rule"] = static_cast<long long>(-1);

    kv["engines.lc0.enabled"] = cfg.lc0.enabled;
    kv["engines.lc0.path"] = std::filesystem::path(cfg.lc0.path).generic_string();
    kv["engines.lc0.args"] = cfg.lc0.args;
    kv["engines.lc0.weights"] = std::filesystem::path(cfg.lc0.weights).generic_string();
    kv["engines.lc0.threads"] = static_cast<long long>(cfg.lc0.threads);
    kv["engines.lc0.multipv"] = static_cast<long long>(cfg.lc0.multipv);
    kv["engines.lc0.minibatch_size"] = static_cast<long long>(cfg.lc0.minibatch_size);
    kv["engines.lc0.move_overhead_ms"] = static_cast<long long>(cfg.lc0.move_overhead_ms);
    kv["engines.lc0.ready_timeout_ms"] = static_cast<long long>(cfg.lc0.ready_timeout_ms);
    kv["engines.lc0.search_grace_ms"] = static_cast<long long>(cfg.lc0.search_grace_ms);
    kv["engines.lc0.syzygy_dir"] = std::string("");
    kv["engines.lc0.syzygy_probe_depth"] = static_cast<long long>(-1);
    kv["engines.lc0.syzygy_50move_rule"] = static_cast<long long>(-1);

    kv["engines.triumviratus.enabled"] = cfg.triumviratus.enabled;
    kv["engines.triumviratus.path"] = std::filesystem::path(cfg.triumviratus.path).generic_string();
    kv["engines.triumviratus.args"] = std::vector<std::string>{};
    kv["engines.triumviratus.threads"] = static_cast<long long>(cfg.triumviratus.threads);
    kv["engines.triumviratus.hash_mb"] = static_cast<long long>(cfg.triumviratus.hash_mb);
    kv["engines.triumviratus.multipv"] = static_cast<long long>(cfg.triumviratus.multipv);
    kv["engines.triumviratus.move_overhead_ms"] = static_cast<long long>(cfg.triumviratus.move_overhead_ms);
    kv["engines.triumviratus.ready_timeout_ms"] = static_cast<long long>(cfg.triumviratus.ready_timeout_ms);
    kv["engines.triumviratus.search_grace_ms"] = static_cast<long long>(cfg.triumviratus.search_grace_ms);
    kv["engines.triumviratus.eval_file"] = std::string("");
    kv["engines.triumviratus.syzygy_dir"] = std::string("");
    kv["engines.triumviratus.syzygy_pieces"] = static_cast<long long>(-1);
    kv["engines.triumviratus.syzygy_probe_depth"] = static_cast<long long>(-1);
    kv["engines.triumviratus.syzygy_50move_rule"] = static_cast<long long>(-1);

    kv["fusion.mode"] = cfg.fusion.mode;
    kv["fusion.disagreement_eval_gap_cp"] = static_cast<long long>(cfg.fusion.disagreementEvalGapCp);
    kv["fusion.consensus_early_stop"] = cfg.fusion.consensusEarlyStop;
    kv["fusion.use_sf_wdl"] = cfg.fusion.useSfWdl;
    kv["fusion.use_lc0_cp"] = cfg.fusion.useLc0Cp;
    kv["fusion.use_tri_wdl"] = cfg.fusion.useTriWdl;
    kv["fusion.missing_penalty"] = cfg.fusion.missingPenalty;
    kv["fusion.missing_penalty_clamp"] = cfg.fusion.missingPenaltyClamp;
    kv["fusion.sf_mpv1_compat"] = cfg.fusion.sfMpv1Compat;
    kv["fusion.sf_mpv1_trust_penalty"] = cfg.fusion.sfMpv1TrustPenalty;
    kv["fusion.sf_mpv1_trust_cp"] = static_cast<long long>(cfg.fusion.sfMpv1TrustCp);
    kv["fusion.tactical_margin_cp"] = static_cast<long long>(cfg.fusion.tacticalMarginCp);
    kv["fusion.tactical_floor_cp"] = static_cast<long long>(cfg.fusion.tacticalFloorCp);
    kv["fusion.w_sf_opening"] = cfg.fusion.wSfOpening;
    kv["fusion.w_lc0_opening"] = cfg.fusion.wLc0Opening;
    kv["fusion.w_sf_middlegame"] = cfg.fusion.wSfMiddlegame;
    kv["fusion.w_lc0_middlegame"] = cfg.fusion.wLc0Middlegame;
    kv["fusion.w_sf_tactical"] = cfg.fusion.wSfTactical;
    kv["fusion.w_lc0_tactical"] = cfg.fusion.wLc0Tactical;
    kv["fusion.w_sf_endgame"] = cfg.fusion.wSfEndgame;
    kv["fusion.w_lc0_endgame"] = cfg.fusion.wLc0Endgame;
    kv["fusion.w_tri_opening"] = cfg.fusion.wTriOpening;
    kv["fusion.w_tri_middlegame"] = cfg.fusion.wTriMiddlegame;
    kv["fusion.w_tri_tactical"] = cfg.fusion.wTriTactical;
    kv["fusion.w_tri_endgame"] = cfg.fusion.wTriEndgame;
    kv["fusion.tri_missing_penalty"] = cfg.fusion.triMissingPenalty;
    kv["fusion.tri_agreement_bonus"] = cfg.fusion.triAgreementBonus;
    kv["fusion.tri_ranker_compat"] = cfg.fusion.triRankerCompat;
    kv["fusion.syzygy_dir"] = std::string("bench/syzygy");
    kv["fusion.syzygy_pieces"] = static_cast<long long>(5);

    kv["ranker.enabled"] = cfg.fusion.rankerEnabled;
    kv["ranker.model"] = std::string("models/maxxen1.0.0.ranker");
    kv["ranker.weight_ranker"] = cfg.fusion.rankerWeight;
    kv["ranker.confidence_fallback_threshold"] = cfg.fusion.rankerConfidenceThreshold;

    kv["data.stage_dir"] = std::string("stage");
    kv["data.log_disagreements"] = cfg.fusion.logDisagreements;
    kv["data.log_all"] = cfg.fusion.logAll;
    kv["data.game_id_prefix"] = cfg.fusion.gameIdPrefix;

    std::string section;
    std::string line;
    int lineNo = 0;
    while (std::getline(in, line)) {
        ++lineNo;
        if (!line.empty() && line.back() == '\r') line.pop_back();
        line = trim(stripComment(line));
        if (line.empty()) continue;
        if (line.front() == '[' && line.back() == ']') {
            section = trim(line.substr(1, line.size() - 2));
            continue;
        }
        size_t eq = line.find('=');
        if (eq == std::string::npos) {
            err = "TOML parse error at line " + std::to_string(lineNo);
            continue;
        }
        std::string key = trim(line.substr(0, eq));
        std::string rawVal = trim(line.substr(eq + 1));
        std::string fullKey = section.empty() ? key : (section + "." + key);
        if (rawVal.empty()) continue;

        if (rawVal.front() == '"') {
            size_t pos = 0;
            std::string val;
            if (parseQuoted(rawVal, pos, val)) kv[fullKey] = val;
        } else if (rawVal.front() == '[') {
            std::vector<std::string> arr;
            if (parseStringArray(rawVal, arr)) kv[fullKey] = arr;
        } else if (rawVal == "true" || rawVal == "false") {
            kv[fullKey] = (rawVal == "true");
        } else {
            bool hasDot = rawVal.find('.') != std::string::npos || rawVal.find('e') != std::string::npos ||
                          rawVal.find('E') != std::string::npos;
            try {
                if (hasDot) kv[fullKey] = std::stod(rawVal);
                else kv[fullKey] = static_cast<long long>(std::stoll(rawVal));
            } catch (...) {
            }
        }
    }

    auto getString = [&](const std::string& k, std::string& dst) {
        auto it = kv.find(k);
        if (it != kv.end() && std::holds_alternative<std::string>(it->second)) dst = std::get<std::string>(it->second);
    };
    auto getInt = [&](const std::string& k, int& dst) {
        auto it = kv.find(k);
        if (it == kv.end()) return;
        if (std::holds_alternative<long long>(it->second)) dst = static_cast<int>(std::get<long long>(it->second));
        else if (std::holds_alternative<double>(it->second)) dst = static_cast<int>(std::get<double>(it->second));
        else if (std::holds_alternative<std::string>(it->second)) {
            try { dst = std::stoi(std::get<std::string>(it->second)); } catch (...) {}
        }
    };
    auto getDouble = [&](const std::string& k, double& dst) {
        auto it = kv.find(k);
        if (it == kv.end()) return;
        if (std::holds_alternative<double>(it->second)) dst = std::get<double>(it->second);
        else if (std::holds_alternative<long long>(it->second)) dst = static_cast<double>(std::get<long long>(it->second));
        else if (std::holds_alternative<std::string>(it->second)) {
            try { dst = std::stod(std::get<std::string>(it->second)); } catch (...) {}
        }
    };
    auto getBool = [&](const std::string& k, bool& dst) {
        auto it = kv.find(k);
        if (it != kv.end() && std::holds_alternative<bool>(it->second)) dst = std::get<bool>(it->second);
    };
    auto getArgs = [&](const std::string& k, std::vector<std::string>& dst) {
        auto it = kv.find(k);
        if (it != kv.end() && std::holds_alternative<std::vector<std::string>>(it->second)) {
            dst = std::get<std::vector<std::string>>(it->second);
        }
    };

    std::string baselineLockRel;
    getString("identity.baseline_lock", baselineLockRel);
    cfg.baseline_lock_path = resolveOptionalPath(home, baselineLockRel);

    getString("engine.primary", cfg.primary);
    getInt("engine.move_overhead_ms", cfg.move_overhead_ms);
    getString("engine.log_level", cfg.log_level);
    getBool("engine.auto_thread_profile", cfg.autoThreadProfile);
    getInt("engine.auto_8t_min_threads", cfg.auto8tMinThreads);
    getInt("engine.auto_sf_4t_threads", cfg.autoSf4tThreads);
    getInt("engine.auto_sf_8t_threads", cfg.autoSf8tThreads);
    getInt("engine.auto_sf_multipv", cfg.autoSfMultipv);

    // Stockfish
    getBool("engines.stockfish.enabled", cfg.stockfish.enabled);
    std::string sfPath, sfEval;
    getString("engines.stockfish.path", sfPath);
    std::vector<std::string> sfArgs;
    getArgs("engines.stockfish.args", sfArgs);
    cfg.stockfish.path = resolveOptionalPath(home, sfPath);
    cfg.stockfish.args.clear();
    for (const auto& a : sfArgs) cfg.stockfish.args.push_back(expandVars(a, home));
    getInt("engines.stockfish.threads", cfg.stockfish.threads);
    getInt("engines.stockfish.hash_mb", cfg.stockfish.hash_mb);
    getInt("engines.stockfish.multipv", cfg.stockfish.multipv);
    getInt("engines.stockfish.move_overhead_ms", cfg.stockfish.move_overhead_ms);
    getInt("engines.stockfish.ready_timeout_ms", cfg.stockfish.ready_timeout_ms);
    getInt("engines.stockfish.search_grace_ms", cfg.stockfish.search_grace_ms);
    getString("engines.stockfish.eval_file", sfEval);
    cfg.stockfish.eval_file = resolveOptionalPath(home, sfEval);
    std::string sfSyzDir;
    getString("engines.stockfish.syzygy_dir", sfSyzDir);
    int sfSyzPieces = -1;
    getInt("engines.stockfish.syzygy_pieces", sfSyzPieces);
    getInt("engines.stockfish.syzygy_probe_depth", cfg.stockfish.syzygy_probe_depth);
    getInt("engines.stockfish.syzygy_50move_rule", cfg.stockfish.syzygy_50move_rule);

    // Lc0
    getBool("engines.lc0.enabled", cfg.lc0.enabled);
    std::string lcPath, lcWeights;
    getString("engines.lc0.path", lcPath);
    std::vector<std::string> lcArgs;
    getArgs("engines.lc0.args", lcArgs);
    cfg.lc0.path = resolveOptionalPath(home, lcPath);
    cfg.lc0.args.clear();
    for (const auto& a : lcArgs) cfg.lc0.args.push_back(expandVars(a, home));
    getString("engines.lc0.weights", lcWeights);
    cfg.lc0.weights = resolveOptionalPath(home, lcWeights);
    getInt("engines.lc0.threads", cfg.lc0.threads);
    getInt("engines.lc0.multipv", cfg.lc0.multipv);
    getInt("engines.lc0.minibatch_size", cfg.lc0.minibatch_size);
    getInt("engines.lc0.move_overhead_ms", cfg.lc0.move_overhead_ms);
    getInt("engines.lc0.ready_timeout_ms", cfg.lc0.ready_timeout_ms);
    getInt("engines.lc0.search_grace_ms", cfg.lc0.search_grace_ms);
    std::string lcSyzDir;
    getString("engines.lc0.syzygy_dir", lcSyzDir);
    cfg.lc0.syzygy_dir = resolveOptionalPath(home, lcSyzDir);
    getInt("engines.lc0.syzygy_probe_depth", cfg.lc0.syzygy_probe_depth);
    getInt("engines.lc0.syzygy_50move_rule", cfg.lc0.syzygy_50move_rule);

    // Triumviratus (third engine; disabled by default)
    getBool("engines.triumviratus.enabled", cfg.triumviratus.enabled);
    std::string triPath, triEval;
    getString("engines.triumviratus.path", triPath);
    std::vector<std::string> triArgs;
    getArgs("engines.triumviratus.args", triArgs);
    cfg.triumviratus.path = resolveOptionalPath(home, triPath);
    cfg.triumviratus.args.clear();
    for (const auto& a : triArgs) cfg.triumviratus.args.push_back(expandVars(a, home));
    getInt("engines.triumviratus.threads", cfg.triumviratus.threads);
    getInt("engines.triumviratus.hash_mb", cfg.triumviratus.hash_mb);
    getInt("engines.triumviratus.multipv", cfg.triumviratus.multipv);
    getInt("engines.triumviratus.move_overhead_ms", cfg.triumviratus.move_overhead_ms);
    getInt("engines.triumviratus.ready_timeout_ms", cfg.triumviratus.ready_timeout_ms);
    getInt("engines.triumviratus.search_grace_ms", cfg.triumviratus.search_grace_ms);
    getString("engines.triumviratus.eval_file", triEval);
    cfg.triumviratus.eval_file = resolveOptionalPath(home, triEval);
    std::string triSyzDir;
    getString("engines.triumviratus.syzygy_dir", triSyzDir);
    int triSyzPieces = -1;
    getInt("engines.triumviratus.syzygy_pieces", triSyzPieces);
    getInt("engines.triumviratus.syzygy_probe_depth", cfg.triumviratus.syzygy_probe_depth);
    getInt("engines.triumviratus.syzygy_50move_rule", cfg.triumviratus.syzygy_50move_rule);

    // Fusion
    getString("fusion.mode", cfg.fusion.mode);
    getInt("fusion.disagreement_eval_gap_cp", cfg.fusion.disagreementEvalGapCp);
    getBool("fusion.consensus_early_stop", cfg.fusion.consensusEarlyStop);
    getBool("fusion.use_sf_wdl", cfg.fusion.useSfWdl);
    getBool("fusion.use_lc0_cp", cfg.fusion.useLc0Cp);
    getBool("fusion.use_tri_wdl", cfg.fusion.useTriWdl);
    getDouble("fusion.missing_penalty", cfg.fusion.missingPenalty);
    getBool("fusion.missing_penalty_clamp", cfg.fusion.missingPenaltyClamp);
    getBool("fusion.sf_mpv1_compat", cfg.fusion.sfMpv1Compat);
    getDouble("fusion.sf_mpv1_trust_penalty", cfg.fusion.sfMpv1TrustPenalty);
    getInt("fusion.sf_mpv1_trust_cp", cfg.fusion.sfMpv1TrustCp);
    getInt("fusion.tactical_margin_cp", cfg.fusion.tacticalMarginCp);
    getInt("fusion.tactical_floor_cp", cfg.fusion.tacticalFloorCp);
    getDouble("fusion.w_sf_opening", cfg.fusion.wSfOpening);
    getDouble("fusion.w_lc0_opening", cfg.fusion.wLc0Opening);
    getDouble("fusion.w_sf_middlegame", cfg.fusion.wSfMiddlegame);
    getDouble("fusion.w_lc0_middlegame", cfg.fusion.wLc0Middlegame);
    getDouble("fusion.w_sf_tactical", cfg.fusion.wSfTactical);
    getDouble("fusion.w_lc0_tactical", cfg.fusion.wLc0Tactical);
    getDouble("fusion.w_sf_endgame", cfg.fusion.wSfEndgame);
    getDouble("fusion.w_lc0_endgame", cfg.fusion.wLc0Endgame);
    getDouble("fusion.w_tri_opening", cfg.fusion.wTriOpening);
    getDouble("fusion.w_tri_middlegame", cfg.fusion.wTriMiddlegame);
    getDouble("fusion.w_tri_tactical", cfg.fusion.wTriTactical);
    getDouble("fusion.w_tri_endgame", cfg.fusion.wTriEndgame);
    getDouble("fusion.tri_missing_penalty", cfg.fusion.triMissingPenalty);
    getDouble("fusion.tri_agreement_bonus", cfg.fusion.triAgreementBonus);
    getBool("fusion.tri_ranker_compat", cfg.fusion.triRankerCompat);

    std::string syzDir;
    getString("fusion.syzygy_dir", syzDir);
    getInt("fusion.syzygy_pieces", cfg.syzygy_pieces);
    cfg.syzygy_dir = resolveOptionalPath(home, syzDir);
    cfg.stockfish.syzygy_dir = cfg.syzygy_dir;
    cfg.stockfish.syzygy_pieces = cfg.syzygy_pieces;
    cfg.triumviratus.syzygy_dir = cfg.syzygy_dir;
    cfg.triumviratus.syzygy_pieces = cfg.syzygy_pieces;
    // Optional explicit Stockfish Syzygy overrides under [engines.stockfish]
    // (fall back to [fusion] values when unset/empty for backwards compat).
    if (!sfSyzDir.empty()) {
        cfg.stockfish.syzygy_dir = resolveOptionalPath(home, sfSyzDir);
    }
    if (sfSyzPieces >= 0) {
        cfg.stockfish.syzygy_pieces = sfSyzPieces;
    }
    // Optional explicit Triumviratus Syzygy overrides under [engines.triumviratus].
    if (!triSyzDir.empty()) {
        cfg.triumviratus.syzygy_dir = resolveOptionalPath(home, triSyzDir);
    }
    if (triSyzPieces >= 0) {
        cfg.triumviratus.syzygy_pieces = triSyzPieces;
    }

    // Ranker
    getBool("ranker.enabled", cfg.fusion.rankerEnabled);
    std::string rankerModel;
    getString("ranker.model", rankerModel);
    cfg.fusion.rankerModelPath = resolveOptionalPath(home, rankerModel);
    getDouble("ranker.weight_ranker", cfg.fusion.rankerWeight);
    getDouble("ranker.confidence_fallback_threshold", cfg.fusion.rankerConfidenceThreshold);
    getDouble("ranker.confidence_threshold", cfg.fusion.rankerConfidenceThreshold);

    // Data
    std::string stageDir;
    getString("data.stage_dir", stageDir);
    getBool("data.log_disagreements", cfg.fusion.logDisagreements);
    getBool("data.log_all", cfg.fusion.logAll);
    getString("data.game_id_prefix", cfg.fusion.gameIdPrefix);
    cfg.fusion.stageDir = resolveOptionalPath(home, stageDir);

    cfg.stockfish.name = "stockfish";
    cfg.lc0.name = "lc0";
    cfg.triumviratus.name = "triumviratus";
    return cfg;
}

namespace {

int parsePositiveIntStrict(const std::string& s) {
    size_t a = 0;
    while (a < s.size() && std::isspace(static_cast<unsigned char>(s[a]))) ++a;
    size_t b = s.size();
    while (b > a && std::isspace(static_cast<unsigned char>(s[b - 1]))) --b;
    if (b <= a) return 0;
    std::string tok = s.substr(a, b - a);
    try {
        size_t pos = 0;
        long long v = std::stoll(tok, &pos);
        if (pos != tok.size() || v <= 0) return 0;
        if (v > 1000000) return 1000000;
        return static_cast<int>(v);
    } catch (...) {
        return 0;
    }
}

}  // namespace

int resolveThreadBudget(int cliBudget, const std::string& envValue, int hardwareThreads) {
    if (cliBudget > 0) return cliBudget;
    const int envBudget = parsePositiveIntStrict(envValue);
    if (envBudget > 0) return envBudget;
    if (hardwareThreads > 0) return hardwareThreads;
    return 1;
}

bool applyAutoThreadProfile(Config& cfg, int budget, std::string& summary) {
    summary.clear();
    if (!cfg.autoThreadProfile) return false;
    const int b = std::max(1, budget);
    const int min8 = std::max(1, cfg.auto8tMinThreads);
    const int sf4t = std::max(1, cfg.autoSf4tThreads);
    const int sf8t = std::max(1, cfg.autoSf8tThreads);
    const int mpv = std::max(1, cfg.autoSfMultipv);
    cfg.triumviratus.enabled = false;
    cfg.lc0.enabled = false;
    cfg.fusion.rankerEnabled = false;
    cfg.fusion.mode = "hybrid";
    if (b >= min8) {
        cfg.stockfish.threads = sf8t;
    } else {
        cfg.stockfish.threads = std::min(sf4t, b);
    }
    cfg.stockfish.multipv = mpv;
    std::ostringstream oss;
    oss << "auto_thread_profile budget=" << b
        << " branch=sf_only sf_threads=" << cfg.stockfish.threads
        << " mpv=" << cfg.stockfish.multipv
        << " tri=off mode=hybrid";
    summary = oss.str();
    return true;
}

}  // namespace maxxen
