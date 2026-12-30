#include "maxxen/config.hpp"
#include "maxxen/uci_engine.hpp"

#include <algorithm>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <string>
#include <vector>

#ifdef _WIN32
#include <process.h>
#else
#include <unistd.h>
#endif

using namespace maxxen;

namespace {

int gChecks = 0;

void check(bool cond, const std::string& what) {
    ++gChecks;
    if (!cond) {
        std::cerr << "FAIL: " << what << std::endl;
        std::exit(1);
    }
}

bool endsWith(const std::string& s, const std::string& suffix) {
    return s.size() >= suffix.size() && s.compare(s.size() - suffix.size(), suffix.size(), suffix) == 0;
}

std::string genericPath(const std::string& p) {
    return std::filesystem::path(p).generic_string();
}

bool containsLine(const std::vector<std::string>& lines, const std::string& expected) {
    return std::find(lines.begin(), lines.end(), expected) != lines.end();
}

bool hasPrefix(const std::vector<std::string>& lines, const std::string& prefix) {
    for (const auto& l : lines) {
        if (l.rfind(prefix, 0) == 0) return true;
    }
    return false;
}

int runMockUci(int argc, char** argv) {
    std::string engine = "lc0";
    std::string logPath;
    bool syzygyExtras = false;
    for (int i = 2; i < argc; ++i) {
        std::string a = argv[i];
        if (a == "--engine" && i + 1 < argc) engine = argv[++i];
        else if (a == "--log" && i + 1 < argc) logPath = argv[++i];
        else if (a == "--syzygy-extras") syzygyExtras = true;
    }
    std::ofstream log(logPath, std::ios::app);
    if (log) {
        for (int i = 1; i < argc; ++i) {
            log << "ARG: " << argv[i] << "\n";
        }
        log.flush();
    }
    std::string line;
    while (std::getline(std::cin, line)) {
        if (!line.empty() && line.back() == '\r') line.pop_back();
        if (line == "uci") {
            if (engine == "tri") {
                std::cout << "info string Hash: 512 MB\n";
                std::cout << "info string NNUE weights: embedded mock\n";
            }
            std::cout << "id name MockUci\n";
            std::cout << "id author Test\n";
            std::cout << "option name Threads type spin default 1 min 1 max 128\n";
            std::cout << "option name MultiPV type spin default 1 min 1 max 500\n";
            std::cout << "option name MinibatchSize type spin default 0 min 0 max 1024\n";
            std::cout << "option name SyzygyPath type string default \n";
            if (engine == "sf") {
                std::cout << "option name Hash type spin default 16 min 1 max 4096\n";
                std::cout << "option name Move Overhead type spin default 30 min 0 max 5000\n";
                std::cout << "option name UCI_ShowWDL type check default false\n";
                std::cout << "option name EvalFile type string default \n";
                std::cout << "option name SyzygyProbeLimit type spin default 7 min 0 max 7\n";
            } else if (engine == "tri") {
                std::cout << "option name Hash type spin default 64 min 64 max 65536\n";
                std::cout << "option name Move Overhead type spin default 10 min 0 max 5000\n";
                std::cout << "option name UCI_ShowWDL type check default false\n";
                std::cout << "option name EvalFile type string default nn-lex-hortensia.nnue\n";
                std::cout << "option name SyzygyProbeLimit type spin default 7 min 0 max 7\n";
            } else {
                std::cout << "option name MoveOverheadMs type spin default 200 min 0 max 100000000\n";
                std::cout << "option name ScoreType type combo default centipawn var centipawn var Q\n";
            }
            if (syzygyExtras || engine == "tri") {
                std::cout << "option name SyzygyProbeDepth type spin default 1 min 0 max 100\n";
                std::cout << "option name Syzygy50MoveRule type check default true\n";
            }
            std::cout << "uciok\n" << std::flush;
        } else if (line.rfind("setoption ", 0) == 0) {
            if (log) {
                log << line << "\n";
                log.flush();
            }
        } else if (line == "isready") {
            if (engine == "tri") {
                std::cout << "info string NNUE weights: shared (mock)\n";
            }
            std::cout << "readyok\n" << std::flush;
        } else if (line == "quit") {
            break;
        }
    }
    return 0;
}

std::vector<std::string> readLog(const std::filesystem::path& p) {
    std::vector<std::string> out;
    std::ifstream in(p);
    std::string line;
    while (std::getline(in, line)) {
        if (!line.empty() && line.back() == '\r') line.pop_back();
        out.push_back(line);
    }
    return out;
}

EngineConfig makeMockCfg(const std::filesystem::path& exe, const std::string& engine,
                         const std::filesystem::path& logPath, bool syzygyExtras = false) {
    EngineConfig cfg;
    cfg.name = engine;
    cfg.enabled = true;
    cfg.path = exe.string();
    cfg.args = {"--mock-uci", "--engine", engine, "--log", logPath.string()};
    if (syzygyExtras) cfg.args.push_back("--syzygy-extras");
    cfg.weights.clear();
    cfg.threads = 2;
    cfg.hash_mb = 128;
    cfg.multipv = 3;
    cfg.minibatch_size = 16;
    cfg.move_overhead_ms = -1;
    cfg.ready_timeout_ms = 5000;
    cfg.search_grace_ms = 500;
    cfg.syzygy_dir.clear();
    cfg.syzygy_pieces = 5;
    cfg.syzygy_probe_depth = -1;
    cfg.syzygy_50move_rule = -1;
    return cfg;
}

void runStartAndCheck(const EngineConfig& cfg, const std::filesystem::path& logPath,
                      const std::string& engineName, const std::string& home,
                      const std::vector<std::string>& mustHave,
                      const std::vector<std::string>& mustNotHave,
                      const std::vector<std::string>& mustHaveArgPrefix) {
    std::filesystem::remove(logPath);
    UciEngine eng(engineName);
    std::string err;
    bool ok = eng.start(cfg, home, err);
    check(ok, engineName + " mock UCI start failed: " + err);
    auto lines = readLog(logPath);
    for (const auto& m : mustHave) {
        check(containsLine(lines, m), engineName + " missing option line: " + m);
    }
    for (const auto& m : mustNotHave) {
        check(!containsLine(lines, m), engineName + " unexpected option line: " + m);
    }
    for (const auto& p : mustHaveArgPrefix) {
        check(hasPrefix(lines, p), engineName + " missing received arg: " + p);
    }
    eng.shutdown();
}

}  // namespace

int main(int argc, char** argv) {
    if (argc >= 2 && std::string(argv[1]) == "--mock-uci") {
        return runMockUci(argc, argv);
    }

    const std::filesystem::path exe = std::filesystem::weakly_canonical(argv[0]);
    // Locate repo root from build/ binary location or cwd.
    std::filesystem::path root = std::filesystem::current_path();
    if (std::filesystem::exists(root / "build") && std::filesystem::exists(root / "config" / "maxxen.toml")) {
        // already root
    } else if (std::filesystem::exists(exe.parent_path().parent_path() / "config" / "maxxen.toml")) {
        root = exe.parent_path().parent_path();
    }
    const std::string home = root.string();
    check(std::filesystem::exists(root / "config" / "maxxen.toml"), "repo root/config/maxxen.toml not found");

    // 1) Existing CPU/M4 config remains backwards-compatible: Lc0 MoveOverheadMs
    //    and SyzygyPath are NOT opted in by default.
    {
        bool found = false;
        std::string err;
        Config cfg = loadConfig((root / "config" / "maxxen.toml").string(), home, found, err);
        check(found && err.empty(), "load config/maxxen.toml");
        check(cfg.lc0.move_overhead_ms == -1, "maxxen.toml lc0.move_overhead_ms default must be -1 (compat)");
        check(cfg.lc0.syzygy_dir.empty(), "maxxen.toml lc0.syzygy_dir default must be empty (compat)");
        check(cfg.lc0.syzygy_probe_depth == -1, "maxxen.toml lc0.syzygy_probe_depth default -1");
        check(cfg.lc0.syzygy_50move_rule == -1, "maxxen.toml lc0.syzygy_50move_rule default -1");
        check(cfg.lc0.args.size() == 1 && cfg.lc0.args[0] == "--backend=onnx-cpu", "maxxen.toml lc0 args");
        check(cfg.lc0.threads == 2 && cfg.lc0.multipv == 3 && cfg.lc0.minibatch_size == 1, "maxxen.toml lc0 tuning");
        check(cfg.stockfish.threads == 4 && cfg.stockfish.hash_mb == 512 && cfg.stockfish.multipv == 5,
              "maxxen.toml stockfish tuning");
        check(!cfg.stockfish.syzygy_dir.empty() && endsWith(genericPath(cfg.stockfish.syzygy_dir), "bench/syzygy"),
              "maxxen.toml stockfish syzygy unchanged");
        check(cfg.fusion.wSfOpening == 0.50 && cfg.fusion.wLc0Middlegame == 0.60 &&
                  cfg.fusion.wSfTactical == 0.80 && cfg.fusion.wLc0Endgame == 0.30,
              "maxxen.toml fusion weights unchanged");
        check(cfg.fusion.rankerWeight == 0.25 &&
                  endsWith(genericPath(cfg.fusion.rankerModelPath), "models/maxxen1.0.0.ranker"),
              "maxxen.toml ranker model/weight unchanged");
        check(!cfg.fusion.sfMpv1Compat && cfg.fusion.sfMpv1TrustPenalty == 0.0 && cfg.fusion.sfMpv1TrustCp == 100,
              "maxxen.toml MPV1 compat defaults unchanged");
        check(!cfg.triumviratus.enabled, "maxxen.toml triumviratus disabled by default");
        check(cfg.fusion.wTriOpening == 0.50 && cfg.fusion.wTriMiddlegame == 0.50 &&
                  cfg.fusion.wTriTactical == 0.35 && cfg.fusion.wTriEndgame == 0.45,
              "maxxen.toml triumvirate weight defaults");
        check(cfg.fusion.triMissingPenalty == -1.0 && cfg.fusion.triAgreementBonus == 0.01 &&
                  !cfg.fusion.triRankerCompat && !cfg.fusion.useTriWdl,
              "maxxen.toml triumvirate option defaults");
        check(!cfg.autoThreadProfile && cfg.auto8tMinThreads == 8 &&
                  cfg.autoSf4tThreads == 4 && cfg.autoSf8tThreads == 8 &&
                  cfg.autoSfMultipv == 1,
              "maxxen.toml auto thread profile defaults");
    }

    // 2) GPU M6 profile also keeps Lc0 MoveOverheadMs/SyzygyPath unset unless opted in.
    {
        bool found = false;
        std::string err;
        Config cfg = loadConfig((root / "config" / "maxxen_gpu.toml").string(), home, found, err);
        check(found && err.empty(), "load config/maxxen_gpu.toml");
        check(cfg.lc0.move_overhead_ms == -1, "maxxen_gpu.toml lc0.move_overhead_ms default must be -1 (compat)");
        check(cfg.lc0.syzygy_dir.empty(), "maxxen_gpu.toml lc0.syzygy_dir default must be empty (compat)");
        check(cfg.lc0.args.size() == 1 && cfg.lc0.args[0] == "--backend=cuda-fp16", "maxxen_gpu.toml lc0 args");
        check(cfg.lc0.threads == 2 && cfg.lc0.multipv == 3 && cfg.lc0.minibatch_size == 16,
              "maxxen_gpu.toml lc0 tuning");
        check(cfg.lc0.search_grace_ms == 25000, "maxxen_gpu.toml lc0 search grace");
        check(cfg.fusion.wSfMiddlegame == 0.40 && cfg.fusion.wLc0Middlegame == 0.60,
              "maxxen_gpu.toml fusion weights unchanged");
        check(endsWith(genericPath(cfg.fusion.rankerModelPath), "models/maxxen1.0.0.deep_bt4.ranker"),
              "maxxen_gpu.toml deep ranker unchanged");
        check(!cfg.triumviratus.enabled, "maxxen_gpu.toml triumviratus disabled by default");
    }

    // 2b) SF-only config/maxxen_sf.toml: Lc0 disabled, hybrid fusion kept,
    //     Syzygy 5-piece on with SF probe depth/50-move rule tuned.
    {
        bool found = false;
        std::string err;
        Config cfg = loadConfig((root / "config" / "maxxen_sf.toml").string(), home, found, err);
        check(found && err.empty(), "load config/maxxen_sf.toml");
        check(!cfg.lc0.enabled, "maxxen_sf.toml lc0 disabled");
        check(cfg.fusion.mode == "hybrid", "maxxen_sf.toml hybrid fusion");
        check(cfg.stockfish.enabled, "maxxen_sf.toml stockfish enabled");
        check(cfg.stockfish.threads == 4 && cfg.stockfish.hash_mb == 512 && cfg.stockfish.multipv == 3,
              "maxxen_sf.toml stockfish 4T/512MB MPV3");
        check(cfg.stockfish.syzygy_probe_depth == 1 && cfg.stockfish.syzygy_50move_rule == 1,
              "maxxen_sf.toml SF syzygy probe depth/50move rule");
        check(endsWith(genericPath(cfg.stockfish.syzygy_dir), "bench/syzygy") && cfg.stockfish.syzygy_pieces == 5,
              "maxxen_sf.toml SF syzygy 5-piece bench/syzygy");
        check(endsWith(genericPath(cfg.stockfish.syzygy_dir), "bench/syzygy") && cfg.syzygy_pieces == 5,
              "maxxen_sf.toml fusion syzygy 5-piece");
        check(cfg.fusion.rankerEnabled && cfg.fusion.rankerWeight == 0.25 &&
                  endsWith(genericPath(cfg.fusion.rankerModelPath), "models/maxxen1.0.0.deep_bt4.ranker"),
              "maxxen_sf.toml ranker config");
    }

    // 2c) SF-dev release config/maxxen_sf_dev.toml (M7 final SF-only profile):
    //     dev Stockfish 4T/512MB MPV1 MO30, 5-piece Syzygy, ranker OFF, lc0 OFF.
    {
        bool found = false;
        std::string err;
        Config cfg = loadConfig((root / "config" / "maxxen_sf_dev.toml").string(), home, found, err);
        check(found && err.empty(), "load config/maxxen_sf_dev.toml");
        check(!cfg.lc0.enabled, "maxxen_sf_dev.toml lc0 disabled");
        check(cfg.fusion.mode == "hybrid", "maxxen_sf_dev.toml hybrid fusion");
        check(cfg.stockfish.enabled, "maxxen_sf_dev.toml stockfish enabled");
        check(endsWith(genericPath(cfg.stockfish.path), "engines/stockfish-dev/stockfish.exe"),
              "maxxen_sf_dev.toml stockfish-dev path");
        check(cfg.stockfish.threads == 4 && cfg.stockfish.hash_mb == 512 &&
                  cfg.stockfish.multipv == 1 && cfg.stockfish.move_overhead_ms == 30,
              "maxxen_sf_dev.toml stockfish 4T/512MB MPV1 MO30");
        check(cfg.stockfish.syzygy_probe_depth == 1 && cfg.stockfish.syzygy_50move_rule == 1,
              "maxxen_sf_dev.toml SF syzygy probe depth/50move rule");
        check(endsWith(genericPath(cfg.stockfish.syzygy_dir), "bench/syzygy") &&
                  cfg.stockfish.syzygy_pieces == 5,
              "maxxen_sf_dev.toml SF syzygy 5-piece bench/syzygy");
        check(endsWith(genericPath(cfg.syzygy_dir), "bench/syzygy") && cfg.syzygy_pieces == 5,
              "maxxen_sf_dev.toml fusion syzygy 5-piece bench/syzygy");
        check(!cfg.fusion.rankerEnabled && cfg.fusion.rankerWeight == 0.0,
              "maxxen_sf_dev.toml ranker disabled weight 0");
        check(!cfg.fusion.logAll && cfg.fusion.logDisagreements,
              "maxxen_sf_dev.toml data logging flags");
        check(!cfg.triumviratus.enabled, "maxxen_sf_dev.toml triumviratus disabled by default");
    }

    // 2d) M8 Triumvirate CPU profile config/maxxen_triumvirate.toml:
    //     SF dev 2T/512 + Triumviratus 9.0 2T/512, lc0 off, ranker off,
    //     Syzygy 5-piece, fusion.mode="triumvirate".
    {
        bool found = false;
        std::string err;
        Config cfg = loadConfig((root / "config" / "maxxen_triumvirate.toml").string(), home, found, err);
        check(found && err.empty(), "load config/maxxen_triumvirate.toml");
        check(cfg.fusion.mode == "triumvirate", "maxxen_triumvirate.toml fusion.mode");
        check(cfg.stockfish.enabled && cfg.triumviratus.enabled && !cfg.lc0.enabled,
              "maxxen_triumvirate.toml engine enables");
        check(endsWith(genericPath(cfg.stockfish.path), "engines/stockfish-dev/stockfish.exe"),
              "maxxen_triumvirate.toml stockfish-dev path");
        check(cfg.stockfish.threads == 2 && cfg.stockfish.hash_mb == 512 && cfg.stockfish.multipv == 2 &&
                  cfg.stockfish.move_overhead_ms == 30,
              "maxxen_triumvirate.toml stockfish 2T/512 MPV2 MO30");
        check(endsWith(genericPath(cfg.triumviratus.path), "engines/triumviratus/Triumviratus_9.0_windows_universal.exe"),
              "maxxen_triumvirate.toml triumviratus path");
        check(cfg.triumviratus.threads == 2 && cfg.triumviratus.hash_mb == 512 && cfg.triumviratus.multipv == 2 &&
                  cfg.triumviratus.move_overhead_ms == 30,
              "maxxen_triumvirate.toml triumviratus 2T/512 MPV2 MO30");
        check(cfg.triumviratus.ready_timeout_ms == 60000 && cfg.triumviratus.search_grace_ms == 2000,
              "maxxen_triumvirate.toml triumviratus timeouts");
        check(endsWith(genericPath(cfg.triumviratus.syzygy_dir), "bench/syzygy") &&
                  cfg.triumviratus.syzygy_pieces == 5 &&
                  cfg.triumviratus.syzygy_probe_depth == 1 && cfg.triumviratus.syzygy_50move_rule == 1,
              "maxxen_triumvirate.toml triumviratus syzygy");
        check(endsWith(genericPath(cfg.stockfish.syzygy_dir), "bench/syzygy") &&
                  cfg.stockfish.syzygy_pieces == 5 &&
                  cfg.stockfish.syzygy_probe_depth == 1 && cfg.stockfish.syzygy_50move_rule == 1,
              "maxxen_triumvirate.toml stockfish syzygy");
        check(endsWith(genericPath(cfg.syzygy_dir), "bench/syzygy") && cfg.syzygy_pieces == 5,
              "maxxen_triumvirate.toml fusion syzygy 5-piece");
        check(cfg.fusion.wSfOpening == 0.50 && cfg.fusion.wTriOpening == 0.50 &&
                  cfg.fusion.wSfMiddlegame == 0.55 && cfg.fusion.wTriMiddlegame == 0.45 &&
                  cfg.fusion.wSfTactical == 0.70 && cfg.fusion.wTriTactical == 0.30 &&
                  cfg.fusion.wSfEndgame == 0.60 && cfg.fusion.wTriEndgame == 0.40,
              "maxxen_triumvirate.toml phase weights");
        check(cfg.fusion.missingPenalty == 0.08 && cfg.fusion.triMissingPenalty == -1.0 &&
                  cfg.fusion.triAgreementBonus == 0.01 && !cfg.fusion.triRankerCompat &&
                  !cfg.fusion.useTriWdl,
              "maxxen_triumvirate.toml triumvirate fusion options");
        check(!cfg.fusion.rankerEnabled && cfg.fusion.rankerWeight == 0.0,
              "maxxen_triumvirate.toml ranker off");
        check(!cfg.fusion.logAll && cfg.fusion.logDisagreements,
              "maxxen_triumvirate.toml data logging flags");
    }

    // 2e) M8 Option B automatic SF-only thread-budget profile config/maxxen_auto.toml:
    //     SF dev path, auto_thread_profile=true + SF-only auto keys,
    //     SF 4T/512 MPV1 MO30, tri disabled, hybrid mode, lc0/ranker off,
    //     5-piece Syzygy, M7 SF-only weights.
    {
        bool found = false;
        std::string err;
        Config cfg = loadConfig((root / "config" / "maxxen_auto.toml").string(), home, found, err);
        check(found && err.empty(), "load config/maxxen_auto.toml");
        check(cfg.autoThreadProfile, "maxxen_auto.toml auto_thread_profile true");
        check(cfg.auto8tMinThreads == 8 && cfg.autoSf4tThreads == 4 &&
                  cfg.autoSf8tThreads == 8 && cfg.autoSfMultipv == 1,
              "maxxen_auto.toml auto SF-only key values");
        check(cfg.fusion.mode == "hybrid", "maxxen_auto.toml base fusion mode hybrid");
        check(cfg.stockfish.enabled && !cfg.triumviratus.enabled && !cfg.lc0.enabled,
              "maxxen_auto.toml engine enables (SF on, tri/lc0 off)");
        check(endsWith(genericPath(cfg.stockfish.path), "engines/stockfish-dev/stockfish.exe"),
              "maxxen_auto.toml stockfish path");
        check(endsWith(genericPath(cfg.triumviratus.path), "engines/triumviratus/Triumviratus_9.0_windows_universal.exe"),
              "maxxen_auto.toml optional triumviratus path");
        check(cfg.stockfish.threads == 4 && cfg.stockfish.hash_mb == 512 &&
                  cfg.stockfish.multipv == 1 && cfg.stockfish.move_overhead_ms == 30,
              "maxxen_auto.toml stockfish 4T/512 MPV1 MO30");
        check(cfg.stockfish.syzygy_probe_depth == 1 && cfg.stockfish.syzygy_50move_rule == 1,
              "maxxen_auto.toml SF syzygy probe depth/50move rule");
        check(endsWith(genericPath(cfg.syzygy_dir), "bench/syzygy") && cfg.syzygy_pieces == 5 &&
                  endsWith(genericPath(cfg.stockfish.syzygy_dir), "bench/syzygy") &&
                  cfg.stockfish.syzygy_pieces == 5,
              "maxxen_auto.toml syzygy 5-piece");
        check(!cfg.fusion.rankerEnabled && cfg.fusion.rankerWeight == 0.0,
              "maxxen_auto.toml ranker off");
        check(cfg.fusion.wSfOpening == 0.55 && cfg.fusion.wLc0Opening == 0.45 &&
                  cfg.fusion.wSfMiddlegame == 0.70 && cfg.fusion.wLc0Middlegame == 0.30 &&
                  cfg.fusion.wSfTactical == 0.85 && cfg.fusion.wLc0Tactical == 0.15 &&
                  cfg.fusion.wSfEndgame == 0.80 && cfg.fusion.wLc0Endgame == 0.20,
              "maxxen_auto.toml M7 SF-only fusion weights");
        check(cfg.fusion.wTriOpening == 0.50 && cfg.fusion.wTriMiddlegame == 0.50 &&
                  cfg.fusion.wTriTactical == 0.35 && cfg.fusion.wTriEndgame == 0.45 &&
                  cfg.fusion.triMissingPenalty == -1.0 && cfg.fusion.triAgreementBonus == 0.01 &&
                  !cfg.fusion.triRankerCompat && !cfg.fusion.useTriWdl,
              "maxxen_auto.toml optional triumvirate defaults");
    }

    // 2f) Automatic thread-budget helper: resolveThreadBudget + applyAutoThreadProfile
    //     (Option B SF-latest-only policy for all budgets).
    {
        check(resolveThreadBudget(8, "4", 12) == 8, "budget: CLI wins over env/hw");
        check(resolveThreadBudget(0, "4", 12) == 4, "budget: env wins over hw");
        check(resolveThreadBudget(0, "", 12) == 12, "budget: hw fallback");
        check(resolveThreadBudget(0, "abc", 12) == 12, "budget: invalid env falls back hw");
        check(resolveThreadBudget(0, "0", 12) == 12, "budget: zero env falls back hw");
        check(resolveThreadBudget(0, "-3", 12) == 12, "budget: negative env falls back hw");
        check(resolveThreadBudget(0, " 6 ", 12) == 6, "budget: trimmed env parsed");
        check(resolveThreadBudget(0, "", 0) == 1, "budget: hw 0 clamps to 1");
        check(resolveThreadBudget(-5, "bad", -1) == 1, "budget: all invalid clamps to 1");

        const std::string autoPath = (root / "config" / "maxxen_auto.toml").string();
        auto loadAuto = [&]() {
            bool found = false;
            std::string err;
            Config c = loadConfig(autoPath, home, found, err);
            check(found && err.empty(), "reload maxxen_auto.toml");
            return c;
        };

        // 4T branch -> SF-only 4T MPV1, tri/lc0/ranker off, hybrid mode.
        {
            Config c = loadAuto();
            c.lc0.enabled = true;           // ensure auto forces SF-only
            c.fusion.rankerEnabled = true;
            c.triumviratus.enabled = true;
            c.fusion.mode = "triumvirate";
            std::string sum;
            check(applyAutoThreadProfile(c, 4, sum), "apply auto 4T returns true");
            check(sum == "auto_thread_profile budget=4 branch=sf_only sf_threads=4 mpv=1 tri=off mode=hybrid",
                  "auto 4T summary wrong: " + sum);
            check(!c.triumviratus.enabled, "auto 4T disables tri");
            check(c.fusion.mode == "hybrid", "auto 4T sets hybrid mode");
            check(!c.lc0.enabled && !c.fusion.rankerEnabled, "auto 4T disables lc0/ranker");
            check(c.stockfish.threads == 4 && c.stockfish.multipv == 1, "auto 4T SF 4T MPV1");
        }
        // 8T branch -> SF-only 8T MPV1, tri/lc0/ranker off, hybrid mode.
        {
            Config c = loadAuto();
            c.lc0.enabled = true;
            c.fusion.rankerEnabled = true;
            c.triumviratus.enabled = true;
            c.fusion.mode = "triumvirate";
            std::string sum;
            check(applyAutoThreadProfile(c, 8, sum), "apply auto 8T returns true");
            check(sum == "auto_thread_profile budget=8 branch=sf_only sf_threads=8 mpv=1 tri=off mode=hybrid",
                  "auto 8T summary wrong: " + sum);
            check(!c.triumviratus.enabled && c.fusion.mode == "hybrid", "auto 8T keeps SF-only hybrid");
            check(!c.lc0.enabled && !c.fusion.rankerEnabled, "auto 8T disables lc0/ranker");
            check(c.stockfish.threads == 8 && c.stockfish.multipv == 1, "auto 8T SF 8T MPV1");
        }
        // Threshold edges / min(auto_sf_4t_threads, budget).
        {
            Config c12 = loadAuto();
            std::string s;
            check(applyAutoThreadProfile(c12, 12, s) && c12.fusion.mode == "hybrid" &&
                      !c12.triumviratus.enabled && c12.stockfish.threads == 8 &&
                      c12.stockfish.multipv == 1 &&
                      s == "auto_thread_profile budget=12 branch=sf_only sf_threads=8 mpv=1 tri=off mode=hybrid",
                  "auto 12T >= 8 uses SF 8T MPV1 sf_only");
            Config c7 = loadAuto();
            check(applyAutoThreadProfile(c7, 7, s) && c7.fusion.mode == "hybrid" && !c7.triumviratus.enabled &&
                      c7.stockfish.threads == 4 && c7.stockfish.multipv == 1,
                  "auto 7T < 8 uses sf_only with min(4,7)=4");
            Config c2 = loadAuto();
            check(applyAutoThreadProfile(c2, 2, s) && c2.stockfish.threads == 2 && c2.stockfish.multipv == 1 &&
                      s == "auto_thread_profile budget=2 branch=sf_only sf_threads=2 mpv=1 tri=off mode=hybrid",
                  "auto 2T sf_only uses min(4,2)=2");
            Config c0 = loadAuto();
            check(applyAutoThreadProfile(c0, 0, s) && c0.stockfish.threads == 1 && c0.stockfish.multipv == 1 &&
                      std::string(s).find("budget=1 ") != std::string::npos,
                  "auto budget 0 clamps to 1");
        }
        // Custom auto keys honored.
        {
            Config c = loadAuto();
            c.auto8tMinThreads = 10;
            c.autoSf4tThreads = 3;
            c.autoSf8tThreads = 6;
            c.autoSfMultipv = 2;
            std::string s;
            check(applyAutoThreadProfile(c, 6, s), "custom auto 6T applied");
            check(s == "auto_thread_profile budget=6 branch=sf_only sf_threads=3 mpv=2 tri=off mode=hybrid",
                  "custom auto 6T summary wrong: " + s);
            check(c.stockfish.threads == 3 && c.stockfish.multipv == 2 &&
                      !c.triumviratus.enabled && c.fusion.mode == "hybrid",
                  "custom auto threads/mpv applied");
            Config c10 = loadAuto();
            c10.auto8tMinThreads = 10;
            c10.autoSf4tThreads = 3;
            c10.autoSf8tThreads = 6;
            c10.autoSfMultipv = 2;
            check(applyAutoThreadProfile(c10, 10, s) &&
                      s == "auto_thread_profile budget=10 branch=sf_only sf_threads=6 mpv=2 tri=off mode=hybrid" &&
                      c10.stockfish.threads == 6 && c10.stockfish.multipv == 2,
                  "custom auto 10T uses auto_sf_8t_threads=6");
            Config c4 = loadAuto();
            c4.auto8tMinThreads = 10;
            c4.autoSf4tThreads = 3;
            c4.autoSf8tThreads = 6;
            c4.autoSfMultipv = 2;
            check(applyAutoThreadProfile(c4, 4, s) && c4.stockfish.threads == 3 && c4.stockfish.multipv == 2 &&
                      s == "auto_thread_profile budget=4 branch=sf_only sf_threads=3 mpv=2 tri=off mode=hybrid",
                  "custom auto 4T sf_only uses min(3,4)=3");
        }
        // Non-auto config untouched.
        {
            bool found = false;
            std::string err;
            Config c = loadConfig((root / "config" / "maxxen.toml").string(), home, found, err);
            check(found && err.empty(), "load maxxen.toml for non-auto test");
            const std::string before = c.fusion.mode;
            std::string s = "sentinel";
            check(!applyAutoThreadProfile(c, 8, s), "non-auto apply returns false");
            check(s.empty(), "non-auto summary cleared");
            check(c.fusion.mode == before && !c.triumviratus.enabled && c.stockfish.threads == 4,
                  "non-auto config unchanged");
        }
    }

    const std::filesystem::path tmpDir =
        std::filesystem::temp_directory_path() /
        ("maxxen_cfg_uci_test_" +
         std::to_string(
#ifdef _WIN32
             _getpid()
#else
             ::getpid()
#endif
             ));
    std::error_code ec;
    std::filesystem::remove_all(tmpDir, ec);
    std::filesystem::create_directories(tmpDir / "syzygy_dummy");
    const std::string dummySyzygy = (tmpDir / "syzygy_dummy").string();
    const std::string dummySyzygyToml = (tmpDir / "syzygy_dummy").generic_string();

    // 3) Multiplexing args (with spaces/commas/parentheses), move_overhead_ms and
    //    Lc0 SyzygyPath parse independently of fusion.syzygy_dir/stockfish.
    {
        const std::filesystem::path cfgPath = tmpDir / "mux.toml";
        {
            std::ofstream out(cfgPath);
            out << "[identity]\nname = \"MAXXEN test\"\n\n";
            out << "[engine]\nprimary = \"stockfish\"\nmove_overhead_ms = 30\n\n";
            out << "[engines.stockfish]\nenabled = true\npath = \"sf\"\nargs = []\nthreads = 2\n"
                   "hash_mb = 128\nmultipv = 2\nmove_overhead_ms = 30\n\n";
            out << "[engines.lc0]\nenabled = true\npath = \"lc0\"\n"
                   "args = [\"--backend=multiplexing\", "
                   "\"--backend-opts=a(backend=cuda-fp16, gpu=0), b(backend=cuda-fp16, gpu=1)\", "
                   "\"--weights=foo.pb.gz\"]\n"
                   "weights = \"engines/lc0/foo.pb.gz\"\nthreads = 2\nmultipv = 2\n"
                   "minibatch_size = 16\nmove_overhead_ms = 30\n"
                   "syzygy_dir = \"" << dummySyzygyToml << "\"\n"
                   "syzygy_probe_depth = 2\nsyzygy_50move_rule = 0\n\n";
            out << "[fusion]\nmode = \"hybrid\"\nsyzygy_dir = \"bench/syzygy\"\nsyzygy_pieces = 4\n"
                   "w_sf_opening = 0.50\nw_lc0_opening = 0.50\n"
                   "w_sf_middlegame = 0.40\nw_lc0_middlegame = 0.60\n"
                   "w_sf_tactical = 0.80\nw_lc0_tactical = 0.20\n"
                   "w_sf_endgame = 0.70\nw_lc0_endgame = 0.30\n\n";
            out << "[ranker]\nenabled = true\nweight_ranker = 0.25\n";
        }
        bool found = false;
        std::string err;
        Config cfg = loadConfig(cfgPath.string(), home, found, err);
        check(found && err.empty(), "load mux overlay config");
        check(cfg.lc0.move_overhead_ms == 30, "mux lc0.move_overhead_ms parsed");
        check(cfg.lc0.args.size() == 3, "mux lc0 args size");
        check(cfg.lc0.args[0] == "--backend=multiplexing", "mux backend arg");
        check(cfg.lc0.args[1] == "--backend-opts=a(backend=cuda-fp16, gpu=0), b(backend=cuda-fp16, gpu=1)",
              "mux backend-opts arg with spaces preserved");
        check(cfg.lc0.args[2] == "--weights=foo.pb.gz", "mux weights arg preserved");
        check(cfg.lc0.syzygy_dir == std::filesystem::weakly_canonical(tmpDir / "syzygy_dummy").string(),
              "lc0 syzygy_dir resolved");
        check(cfg.lc0.syzygy_probe_depth == 2 && cfg.lc0.syzygy_50move_rule == 0,
              "lc0 optional syzygy keys parsed");
        check(cfg.stockfish.syzygy_dir == cfg.syzygy_dir && cfg.syzygy_pieces == 4,
              "stockfish/fusion syzygy still coupled");
        check(cfg.lc0.syzygy_dir != cfg.syzygy_dir, "lc0 syzygy independent from fusion");
    }

    // 4) Mock UCI: Lc0 compat defaults (move_overhead=-1, no syzygy) -> no
    //    MoveOverheadMs / SyzygyPath sent; argv with spaces arrives as one token.
    {
        auto logPath = tmpDir / "mock_lc0_compat.log";
        EngineConfig cfg = makeMockCfg(exe, "lc0", logPath);
        cfg.args.push_back("--backend-opts=a(backend=cuda-fp16, gpu=0), b(backend=cuda-fp16, gpu=1)");
        runStartAndCheck(
            cfg, logPath, "lc0", home,
            {"ARG: --mock-uci",
             "ARG: --backend-opts=a(backend=cuda-fp16, gpu=0), b(backend=cuda-fp16, gpu=1)",
             "setoption name Threads value 2",
             "setoption name MultiPV value 3",
             "setoption name MinibatchSize value 16",
             "setoption name ScoreType value centipawn"},
            {"setoption name MoveOverheadMs value 30",
             "setoption name SyzygyPath value " + dummySyzygy,
             "setoption name SyzygyProbeLimit value 5",
             "setoption name Hash value 128",
             "setoption name Move Overhead value -1"},
            {"ARG: --backend-opts=a(backend=cuda-fp16, gpu=0), b(backend=cuda-fp16, gpu=1)"});
    }

    // 5) Mock UCI: Lc0 opt-in MoveOverheadMs=30 + SyzygyPath when dir exists;
    //    unsupported SyzygyProbeLimit/ProbeDepth/50MoveRule must be filtered out.
    {
        auto logPath = tmpDir / "mock_lc0_optin.log";
        EngineConfig cfg = makeMockCfg(exe, "lc0", logPath);
        cfg.move_overhead_ms = 30;
        cfg.syzygy_dir = dummySyzygy;
        cfg.syzygy_pieces = 5;
        cfg.syzygy_probe_depth = -1;
        cfg.syzygy_50move_rule = -1;
        runStartAndCheck(
            cfg, logPath, "lc0", home,
            {"setoption name MoveOverheadMs value 30",
             "setoption name SyzygyPath value " + dummySyzygy},
            {"setoption name SyzygyProbeLimit value 5",
             "setoption name SyzygyProbeDepth value 2",
             "setoption name Syzygy50MoveRule value false"},
            {});
    }

    // 6) Mock UCI: when Lc0 advertises optional Syzygy extras, they are sent.
    {
        auto logPath = tmpDir / "mock_lc0_syzygy_extras.log";
        EngineConfig cfg = makeMockCfg(exe, "lc0", logPath, /*syzygyExtras=*/true);
        cfg.move_overhead_ms = 30;
        cfg.syzygy_dir = dummySyzygy;
        cfg.syzygy_pieces = 4;
        cfg.syzygy_probe_depth = 2;
        cfg.syzygy_50move_rule = 0;
        runStartAndCheck(
            cfg, logPath, "lc0", home,
            {"setoption name MoveOverheadMs value 30",
             "setoption name SyzygyPath value " + dummySyzygy,
             "setoption name SyzygyProbeDepth value 2",
             "setoption name Syzygy50MoveRule value false"},
            {"setoption name SyzygyProbeLimit value 4"},
            {});
    }

    // 7) Mock UCI: nonexistent Lc0 syzygy dir -> no SyzygyPath sent.
    {
        auto logPath = tmpDir / "mock_lc0_missing_syzygy.log";
        EngineConfig cfg = makeMockCfg(exe, "lc0", logPath);
        cfg.move_overhead_ms = 30;
        cfg.syzygy_dir = (tmpDir / "does_not_exist").string();
        runStartAndCheck(
            cfg, logPath, "lc0", home,
            {"setoption name MoveOverheadMs value 30"},
            {"setoption name SyzygyPath value " + cfg.syzygy_dir},
            {});
    }

    // 8) Mock UCI: Stockfish path behavior preserved (Move Overhead 30,
    //    SyzygyPath + SyzygyProbeLimit 5, optional extras only when set).
    {
        auto logPath = tmpDir / "mock_sf.log";
        EngineConfig cfg = makeMockCfg(exe, "sf", logPath);
        cfg.move_overhead_ms = 30;
        cfg.hash_mb = 128;
        cfg.multipv = 5;
        cfg.syzygy_dir = dummySyzygy;
        cfg.syzygy_pieces = 5;
        runStartAndCheck(
            cfg, logPath, "stockfish", home,
            {"setoption name Threads value 2",
             "setoption name Hash value 128",
             "setoption name MultiPV value 5",
             "setoption name Move Overhead value 30",
             "setoption name UCI_ShowWDL value true",
             "setoption name SyzygyPath value " + dummySyzygy,
             "setoption name SyzygyProbeLimit value 5"},
            {"setoption name SyzygyProbeDepth value 2",
             "setoption name Syzygy50MoveRule value false",
             "setoption name MoveOverheadMs value 30"},
            {});

        auto logPath2 = tmpDir / "mock_sf_extras.log";
        EngineConfig cfg2 = makeMockCfg(exe, "sf", logPath2, /*syzygyExtras=*/true);
        cfg2.move_overhead_ms = -1;
        cfg2.syzygy_dir = dummySyzygy;
        cfg2.syzygy_pieces = 5;
        cfg2.syzygy_probe_depth = 2;
        cfg2.syzygy_50move_rule = 0;
        runStartAndCheck(
            cfg2, logPath2, "stockfish", home,
            {"setoption name SyzygyPath value " + dummySyzygy,
             "setoption name SyzygyProbeDepth value 2",
             "setoption name Syzygy50MoveRule value false"},
            {"setoption name Move Overhead value -1"},
            {});
    }

    // 9) Explicit [engines.stockfish] Syzygy overrides (dir/pieces/probe_depth/
    //    50move_rule) parse and beat [fusion] defaults for Stockfish only, while
    //    fusion.syzygy_dir/pieces remain for Maxxen's own root prober.
    {
        const std::filesystem::path cfgPath = tmpDir / "sf_syzygy_override.toml";
        {
            std::ofstream out(cfgPath);
            out << "[engines.stockfish]\nenabled = true\npath = \"sf\"\nargs = []\n"
                   "threads = 4\nhash_mb = 512\nmultipv = 3\nmove_overhead_ms = 30\n"
                   "syzygy_dir = \"" << dummySyzygyToml << "\"\n"
                   "syzygy_pieces = 4\nsyzygy_probe_depth = 2\nsyzygy_50move_rule = 0\n\n";
            out << "[fusion]\nmode = \"hybrid\"\nsyzygy_dir = \"bench/syzygy\"\nsyzygy_pieces = 5\n";
        }
        bool found = false;
        std::string err;
        Config cfg = loadConfig(cfgPath.string(), home, found, err);
        check(found && err.empty(), "load sf syzygy override config");
        check(cfg.syzygy_pieces == 5, "fusion syzygy_pieces remains 5");
        check(endsWith(genericPath(cfg.syzygy_dir), "bench/syzygy"), "fusion syzygy_dir remains bench/syzygy");
        check(cfg.stockfish.syzygy_pieces == 4, "engines.stockfish.syzygy_pieces override 4");
        check(cfg.stockfish.syzygy_probe_depth == 2 && cfg.stockfish.syzygy_50move_rule == 0,
              "engines.stockfish syzygy probe depth/50move parsed");
        check(
            std::filesystem::path(cfg.stockfish.syzygy_dir).lexically_normal() ==
                std::filesystem::path(dummySyzygy).lexically_normal(),
            "engines.stockfish.syzygy_dir override resolved");

        auto logPath = tmpDir / "mock_sf_syzygy_override.log";
        EngineConfig sfCfg = makeMockCfg(exe, "sf", logPath, /*syzygyExtras=*/true);
        sfCfg.move_overhead_ms = 30;
        sfCfg.syzygy_dir = cfg.stockfish.syzygy_dir;
        sfCfg.syzygy_pieces = cfg.stockfish.syzygy_pieces;
        sfCfg.syzygy_probe_depth = cfg.stockfish.syzygy_probe_depth;
        sfCfg.syzygy_50move_rule = cfg.stockfish.syzygy_50move_rule;
        runStartAndCheck(
            sfCfg, logPath, "stockfish", home,
            {"setoption name SyzygyPath value " + dummySyzygy,
             "setoption name SyzygyProbeLimit value 4",
             "setoption name SyzygyProbeDepth value 2",
             "setoption name Syzygy50MoveRule value false"},
            {},
            {});
    }

    // 10) Mock UCI: Triumviratus engine config (Threads/Hash/MultiPV/Move
    //     Overhead/UCI_ShowWDL/EvalFile/Syzygy options) and handshake
    //     tolerance for Triumviratus `info string ...` lines emitted before
    //     uciok/readyok.
    {
        auto logPath = tmpDir / "mock_tri.log";
        EngineConfig cfg = makeMockCfg(exe, "tri", logPath, /*syzygyExtras=*/true);
        cfg.threads = 2;
        cfg.hash_mb = 512;
        cfg.multipv = 2;
        cfg.move_overhead_ms = 30;
        cfg.eval_file = "nn-lex-hortensia.nnue";
        cfg.syzygy_dir = dummySyzygy;
        cfg.syzygy_pieces = 5;
        cfg.syzygy_probe_depth = 1;
        cfg.syzygy_50move_rule = 1;
        runStartAndCheck(
            cfg, logPath, "triumviratus", home,
            {"setoption name Threads value 2",
             "setoption name Hash value 512",
             "setoption name MultiPV value 2",
             "setoption name Move Overhead value 30",
             "setoption name UCI_ShowWDL value true",
             "setoption name EvalFile value nn-lex-hortensia.nnue",
             "setoption name SyzygyPath value " + dummySyzygy,
             "setoption name SyzygyProbeLimit value 5",
             "setoption name SyzygyProbeDepth value 1",
             "setoption name Syzygy50MoveRule value true"},
            {"setoption name MoveOverheadMs value 30",
             "setoption name ScoreType value centipawn"},
            {});
    }

    // 11) Explicit [engines.triumviratus] Syzygy overrides parse independently
    //     from [fusion] while Stockfish still falls back to [fusion].
    {
        const std::filesystem::path cfgPath = tmpDir / "tri_syzygy_override.toml";
        {
            std::ofstream out(cfgPath);
            out << "[engines.triumviratus]\nenabled = true\npath = \"tri\"\nargs = []\n"
                   "threads = 2\nhash_mb = 512\nmultipv = 2\nmove_overhead_ms = 30\n"
                   "syzygy_dir = \"" << dummySyzygyToml << "\"\n"
                   "syzygy_pieces = 4\nsyzygy_probe_depth = 2\nsyzygy_50move_rule = 0\n\n";
            out << "[fusion]\nmode = \"triumvirate\"\nsyzygy_dir = \"bench/syzygy\"\nsyzygy_pieces = 5\n";
        }
        bool found = false;
        std::string err;
        Config cfg = loadConfig(cfgPath.string(), home, found, err);
        check(found && err.empty(), "load tri syzygy override config");
        check(cfg.syzygy_pieces == 5 && endsWith(genericPath(cfg.syzygy_dir), "bench/syzygy"),
              "fusion syzygy remains bench/syzygy 5");
        check(cfg.stockfish.syzygy_pieces == 5 && endsWith(genericPath(cfg.stockfish.syzygy_dir), "bench/syzygy"),
              "stockfish syzygy falls back to fusion");
        check(cfg.triumviratus.syzygy_pieces == 4 &&
                  cfg.triumviratus.syzygy_probe_depth == 2 && cfg.triumviratus.syzygy_50move_rule == 0,
              "triumviratus syzygy_pieces/probe_depth/50move overrides");
        check(std::filesystem::path(cfg.triumviratus.syzygy_dir).lexically_normal() ==
                  std::filesystem::path(dummySyzygy).lexically_normal(),
              "triumviratus syzygy_dir override resolved");
    }

    std::filesystem::remove_all(tmpDir, ec);
    std::cout << "CONFIG_UCI_UNIT_TESTS_PASS checks=" << gChecks << std::endl;
    return 0;
}
