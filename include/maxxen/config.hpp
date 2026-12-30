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

}  // namespace maxxen
