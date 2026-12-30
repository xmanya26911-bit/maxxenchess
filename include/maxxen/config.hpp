#pragma once

#include "maxxen/fusion.hpp"

#include <string>
#include <vector>

namespace maxxen {

struct EngineConfig {
    std::string name;
    bool enabled = true;
    std::string path;               // resolved absolute path to executable
    std::vector<std::string> args;  // CLI args (variables expanded)
    std::string weights;            // Lc0 weights path (resolved)
    std::string eval_file;          // Stockfish NNUE path (resolved, optional)
    int threads = 1;
    int hash_mb = 512;
    int multipv = 1;
    int minibatch_size = 1;
    int move_overhead_ms = 30;      // Stockfish "Move Overhead"; Lc0 uses -1 (unset/compat) by default
    int ready_timeout_ms = 30000;
    int search_grace_ms = 500;
    std::string syzygy_dir;         // SyzygyPath (Stockfish/Lc0, optional; empty = unset)
    int syzygy_pieces = 5;
    int syzygy_probe_depth = -1;    // optional SyzygyProbeDepth (<0 = unset/compat)
    int syzygy_50move_rule = -1;    // optional Syzygy50MoveRule (-1 unset, 0 false, 1 true)
};

struct Config {
    std::string home;               // MAXXEN_HOME absolute path
    std::string config_path;        // TOML file loaded
    std::string baseline_lock_path; // resolved baselines.lock path
    std::string primary = "stockfish";
    int move_overhead_ms = 30;
    std::string log_level = "error";
    // Automatic SF-only thread-budget profile (disabled by default; existing configs unused):
    // budget < auto_8t_min_threads -> SF-only with min(auto_sf_4t_threads, budget) threads;
    // budget >= auto_8t_min_threads -> SF-only with auto_sf_8t_threads threads;
    // both branches keep MPV=auto_sf_multipv, hybrid mode, tri/lc0/ranker off.
    bool autoThreadProfile = false;
    int auto8tMinThreads = 8;
    int autoSf4tThreads = 4;
    int autoSf8tThreads = 8;
    int autoSfMultipv = 1;
    EngineConfig stockfish;
    EngineConfig lc0;
    EngineConfig triumviratus;
    FusionConfig fusion;
    std::string syzygy_dir;
    int syzygy_pieces = 5;
};

std::string expandVars(const std::string& input, const std::string& home);
std::string resolvePath(const std::string& home, const std::string& raw);

// Loads TOML-lite config; if missing, fills built-in defaults and sets found=false.
Config loadConfig(const std::string& configPath, const std::string& home, bool& found, std::string& err);

// Resolves runtime thread budget: CLI > 0, else env MAXXEN_THREAD_BUDGET > 0,
// else hardware threads (>0, else 1). Always returns >= 1.
int resolveThreadBudget(int cliBudget, const std::string& envValue, int hardwareThreads);

// Applies automatic thread-budget profile when cfg.autoThreadProfile is true.
// Returns true and fills summary (log line body without "[maxxen] " prefix) if applied.
bool applyAutoThreadProfile(Config& cfg, int budget, std::string& summary);

}  // namespace maxxen
