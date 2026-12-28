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

using TomlValue = std::variant<std::string, long long, bool, std::vector<std::string>>;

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

    // Built-in defaults aligned with locked baselines on D:\MAXXENCHESS
    cfg.primary = "stockfish";
    cfg.move_overhead_ms = 30;
    cfg.log_level = "error";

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

    std::ifstream in(configPath);
    if (!in.is_open()) {
        found = false;
        err = "Config file not found, using built-in defaults: " + configPath;
        return cfg;
    }
    found = true;

    std::map<std::string, TomlValue> kv;
    // Seed with defaults so partial config files keep sensible defaults.
    kv["engine.primary"] = cfg.primary;
    kv["engine.move_overhead_ms"] = static_cast<long long>(cfg.move_overhead_ms);
    kv["engine.log_level"] = cfg.log_level;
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
    kv["engines.lc0.enabled"] = cfg.lc0.enabled;
    kv["engines.lc0.path"] = std::filesystem::path(cfg.lc0.path).generic_string();
    kv["engines.lc0.args"] = cfg.lc0.args;
    kv["engines.lc0.weights"] = std::filesystem::path(cfg.lc0.weights).generic_string();
    kv["engines.lc0.threads"] = static_cast<long long>(cfg.lc0.threads);
    kv["engines.lc0.multipv"] = static_cast<long long>(cfg.lc0.multipv);
    kv["engines.lc0.minibatch_size"] = static_cast<long long>(cfg.lc0.minibatch_size);
    kv["engines.lc0.ready_timeout_ms"] = static_cast<long long>(cfg.lc0.ready_timeout_ms);
    kv["engines.lc0.search_grace_ms"] = static_cast<long long>(cfg.lc0.search_grace_ms);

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
            if (parseQuoted(rawVal, pos, val)) {
                kv[fullKey] = val;
            }
        } else if (rawVal.front() == '[') {
            std::vector<std::string> arr;
            if (parseStringArray(rawVal, arr)) {
                kv[fullKey] = arr;
            }
        } else if (rawVal == "true" || rawVal == "false") {
            kv[fullKey] = (rawVal == "true");
        } else {
            try {
                kv[fullKey] = std::stoll(rawVal);
            } catch (...) {
                // Unknown value: ignore
            }
        }
    }

    auto getString = [&](const std::string& k, std::string& dst) {
        auto it = kv.find(k);
        if (it != kv.end() && std::holds_alternative<std::string>(it->second)) dst = std::get<std::string>(it->second);
    };
    auto getInt = [&](const std::string& k, int& dst) {
        auto it = kv.find(k);
        if (it != kv.end()) {
            if (std::holds_alternative<long long>(it->second)) dst = static_cast<int>(std::get<long long>(it->second));
            else if (std::holds_alternative<std::string>(it->second)) {
                try { dst = std::stoi(std::get<std::string>(it->second)); } catch (...) {}
            }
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

    getString("engine.primary", cfg.primary);
    getInt("engine.move_overhead_ms", cfg.move_overhead_ms);
    getString("engine.log_level", cfg.log_level);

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
    getInt("engines.lc0.ready_timeout_ms", cfg.lc0.ready_timeout_ms);
    getInt("engines.lc0.search_grace_ms", cfg.lc0.search_grace_ms);

    cfg.stockfish.name = "stockfish";
    cfg.lc0.name = "lc0";
    return cfg;
}

}  // namespace maxxen
