#include "maxxen/config.hpp"
#include "maxxen/engine_supervisor.hpp"
#include "maxxen/time_manager.hpp"

#ifdef _WIN32
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <windows.h>
#include <process.h>
#else
#include <unistd.h>
#endif

#include <algorithm>
#include <atomic>
#include <chrono>
#include <csignal>
#include <cstdlib>
#include <filesystem>
#include <iostream>
#include <memory>
#include <mutex>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

using namespace maxxen;

namespace {

std::mutex g_outMutex;

void printLine(const std::string& line) {
    std::lock_guard<std::mutex> lk(g_outMutex);
    std::cout << line << '\n' << std::flush;
}

void logErr(const std::string& msg) {
    std::cerr << "[maxxen] " << msg << std::endl;
}

std::string trim(const std::string& s) {
    size_t a = 0;
    while (a < s.size() && (s[a] == ' ' || s[a] == '\t' || s[a] == '\r' || s[a] == '\n')) ++a;
    size_t b = s.size();
    while (b > a && (s[b - 1] == ' ' || s[b - 1] == '\t' || s[b - 1] == '\r' || s[b - 1] == '\n')) --b;
    return s.substr(a, b - a);
}

std::vector<std::string> splitSpaces(const std::string& s) {
    std::istringstream iss(s);
    std::vector<std::string> out;
    std::string tok;
    while (iss >> tok) out.push_back(tok);
    return out;
}

#ifdef _WIN32
std::string wideToUtf8(const std::wstring& w) {
    if (w.empty()) return {};
    int n = WideCharToMultiByte(CP_UTF8, 0, w.data(), static_cast<int>(w.size()), nullptr, 0, nullptr, nullptr);
    if (n <= 0) return {};
    std::string out(static_cast<size_t>(n), '\0');
    WideCharToMultiByte(CP_UTF8, 0, w.data(), static_cast<int>(w.size()), out.data(), n, nullptr, nullptr);
    return out;
}
#endif

std::string detectHome() {
    if (const char* env = std::getenv("MAXXEN_HOME")) {
        if (*env) {
            return std::filesystem::path(env).lexically_normal().string();
        }
    }
#ifdef _WIN32
    wchar_t buf[MAX_PATH];
    DWORD n = GetModuleFileNameW(nullptr, buf, MAX_PATH);
    if (n > 0 && n < MAX_PATH) {
        std::filesystem::path exePath(wideToUtf8(std::wstring(buf, n)));
        auto parent = exePath.parent_path();
        if (parent.filename() == "build") {
            return parent.parent_path().string();
        }
        if (!parent.empty()) return parent.string();
    }
#else
    char buf[4096];
    ssize_t n = readlink("/proc/self/exe", buf, sizeof(buf) - 1);
    if (n > 0) {
        buf[n] = '\0';
        std::filesystem::path exePath(buf);
        auto parent = exePath.parent_path();
        if (parent.filename() == "build") {
            return parent.parent_path().string();
        }
        if (!parent.empty()) return parent.string();
    }
#endif
    return std::filesystem::current_path().string();
}

class UciSession {
public:
    UciSession(int argc, char** argv) {
        home_ = detectHome();
        if (const char* envCfg = std::getenv("MAXXEN_CONFIG")) {
            if (*envCfg) configPath_ = envCfg;
        }
        for (int i = 1; i < argc; ++i) {
            std::string arg = argv[i];
            if (arg == "--config" && i + 1 < argc) {
                configPath_ = argv[++i];
            } else if (arg == "--thread-budget" && i + 1 < argc) {
                threadBudget_ = parsePositiveBudget(argv[++i]);
            } else if (arg.rfind("--thread-budget=", 0) == 0) {
                threadBudget_ = parsePositiveBudget(arg.substr(std::string("--thread-budget=").size()));
            }
        }
        if (configPath_.empty()) {
            configPath_ = (std::filesystem::path(home_) / "config" / "maxxen.toml").string();
        }
        configPath_ = resolvePath(home_, configPath_);

        bool found = false;
        std::string err;
        cfg_ = loadConfig(configPath_, home_, found, err);
        if (!found) logErr(err);
        applyAutoThreadProfileIfEnabled();
#ifdef _WIN32
        pid_ = static_cast<int>(_getpid());
#else
        pid_ = static_cast<int>(::getpid());
#endif
        sup_ = std::make_unique<EngineSupervisor>(cfg_, pid_);
    }

    ~UciSession() {
        stopRequested_.store(true);
        if (sup_) sup_->sendStop();
        if (searchThread_.joinable()) searchThread_.join();
        if (sup_) sup_->shutdown();
    }

    void run() {
        std::string line;
        while (std::getline(std::cin, line)) {
            if (!line.empty() && line.back() == '\r') line.pop_back();
            std::string trimmed = trim(line);
            if (trimmed.empty()) continue;

            if (trimmed == "uci") {
                handleUci();
            } else if (trimmed == "isready") {
                handleIsready();
            } else if (trimmed == "ucinewgame") {
                handleUcinewgame();
            } else if (trimmed.rfind("setoption ", 0) == 0) {
                handleSetoption(trimmed);
            } else if (trimmed.rfind("position ", 0) == 0) {
                handlePosition(trimmed);
            } else if (trimmed == "go" || trimmed.rfind("go ", 0) == 0) {
                handleGo(trimmed);
            } else if (trimmed == "stop") {
                handleStop();
            } else if (trimmed == "ponderhit" || trimmed == "debug on" || trimmed == "debug off" || trimmed == "debug") {
                // Accepted no-op for M1.
            } else if (trimmed == "quit") {
                handleQuit();
                break;
            }
        }
    }

private:
    static int parsePositiveBudget(const std::string& raw) {
        try {
            size_t pos = 0;
            long long v = std::stoll(raw, &pos);
            if (pos == raw.size() && v > 0 && v <= 1000000) {
                return static_cast<int>(v);
            }
        } catch (...) {
        }
        return 0;
    }

    void applyAutoThreadProfileIfEnabled() {
        if (!cfg_.autoThreadProfile) return;
        const char* envRaw = std::getenv("MAXXEN_THREAD_BUDGET");
        const std::string envVal = envRaw ? std::string(envRaw) : std::string();
        const int hw = static_cast<int>(std::thread::hardware_concurrency());
        const int budget = resolveThreadBudget(threadBudget_, envVal, hw);
        std::string summary;
        if (applyAutoThreadProfile(cfg_, budget, summary)) {
            logErr(summary);
        }
    }

    void handleUci() {
        printLine("id name MAXXEN 1.0.0");
        printLine("id author MAXXEN");
        printLine("option name PrimaryEngine type combo default " + cfg_.primary +
                  " var stockfish var lc0");
        printLine("option name FusionMode type combo default " + cfg_.fusion.mode +
                  " var hybrid var single var stockfish_only var lc0_only var triumvirate");
        printLine("option name Move Overhead type spin default " + std::to_string(cfg_.move_overhead_ms) +
                  " min 0 max 5000");
        printLine("option name ConfigFile type string default " + configPath_);
        printLine("option name StockfishPath type string default " + cfg_.stockfish.path);
        printLine("option name Lc0Path type string default " + cfg_.lc0.path);
        printLine("option name TriumviratusPath type string default " + cfg_.triumviratus.path);
        printLine("option name Verbose type check default " + std::string(cfg_.log_level == "debug" ? "true" : "false"));
        printLine("uciok");
    }

    void ensureEngines() {
        if (needRestart_.exchange(false)) {
            if (sup_) sup_->shutdown();
            if (pendingConfigReload_.exchange(false)) {
                bool found = false;
                std::string err;
                Config loaded = loadConfig(configPath_, home_, found, err);
                if (!found) logErr(err);
                cfg_ = std::move(loaded);
                applyAutoThreadProfileIfEnabled();
            }
            sup_ = std::make_unique<EngineSupervisor>(cfg_, pid_);
        }
        if (sup_ && !sup_->isInitialized()) {
            std::string err;
            if (!sup_->initialize(err)) {
                logErr("engine initialization warning: " + err);
            }
        }
    }

    void handleIsready() {
        if (!searching_.load()) {
            ensureEngines();
            if (sup_) {
                std::string err;
                if (!sup_->isready(err)) {
                    logErr("isready warning: " + err);
                }
            }
        }
        printLine("readyok");
    }

    void handleUcinewgame() {
        if (searching_.load()) {
            stopRequested_.store(true);
            if (sup_) sup_->sendStop();
            if (searchThread_.joinable()) searchThread_.join();
            searching_.store(false);
        }
        ++gameCounter_;
        moveCounter_ = 0;
        ensureEngines();
        if (sup_) {
            std::string err;
            sup_->ucinewgame(err);
        }
    }

    void handleSetoption(const std::string& line) {
        // setoption name <name> [value <value>]
        const std::string prefix = "setoption name ";
        if (line.rfind(prefix, 0) != 0) return;
        std::string rest = line.substr(prefix.size());
        std::string name, value;
        size_t valPos = rest.find(" value ");
        if (valPos == std::string::npos) {
            name = trim(rest);
        } else {
            name = trim(rest.substr(0, valPos));
            value = trim(rest.substr(valPos + 7));
        }

        if (name == "PrimaryEngine") {
            std::string target = (value == "lc0") ? "lc0" : "stockfish";
            if (searching_.load()) return;
            cfg_.primary = target;
            if (sup_ && sup_->isInitialized()) {
                std::string err;
                if (!sup_->setPrimary(target, err)) {
                    logErr("setoption PrimaryEngine warning: " + err);
                }
            } else {
                needRestart_.store(true);
            }
        } else if (name == "FusionMode") {
            if (searching_.load()) return;
            if (value == "hybrid" || value == "single" || value == "stockfish_only" ||
                value == "lc0_only" || value == "triumvirate") {
                cfg_.fusion.mode = value;
                if (sup_ && sup_->isInitialized()) {
                    std::string err;
                    if (!sup_->setFusionMode(value, err)) {
                        logErr("setoption FusionMode warning: " + err);
                    }
                } else {
                    needRestart_.store(true);
                }
            } else {
                logErr("invalid FusionMode: " + value);
            }
        } else if (name == "Move Overhead") {
            try {
                int v = std::stoi(value);
                cfg_.move_overhead_ms = std::clamp(v, 0, 5000);
                if (!searching_.load()) needRestart_.store(true);
            } catch (...) {
            }
        } else if (name == "ConfigFile") {
            if (!searching_.load() && !value.empty()) {
                configPath_ = resolvePath(home_, value);
                pendingConfigReload_.store(true);
                needRestart_.store(true);
            }
        } else if (name == "StockfishPath") {
            if (!searching_.load() && !value.empty()) {
                cfg_.stockfish.path = resolvePath(home_, value);
                needRestart_.store(true);
            }
        } else if (name == "Lc0Path") {
            if (!searching_.load() && !value.empty()) {
                cfg_.lc0.path = resolvePath(home_, value);
                needRestart_.store(true);
            }
        } else if (name == "TriumviratusPath") {
            if (!searching_.load() && !value.empty()) {
                cfg_.triumviratus.path = resolvePath(home_, value);
                needRestart_.store(true);
            }
        } else if (name == "Verbose") {
            cfg_.log_level = (value == "true" || value == "1") ? "debug" : "error";
        }
    }

    void handlePosition(const std::string& line) {
        auto tokens = splitSpaces(line);
        if (tokens.size() < 2) return;

        bool sideWhite = sideWhite_;
        if (tokens[1] == "startpos") {
            sideWhite = true;
            int movesCount = 0;
            for (size_t i = 2; i < tokens.size(); ++i) {
                if (tokens[i] == "moves") {
                    movesCount = static_cast<int>(tokens.size() - (i + 1));
                    break;
                }
            }
            if (movesCount % 2 == 1) sideWhite = false;
        } else if (tokens[1] == "fen" && tokens.size() >= 8) {
            sideWhite = (tokens[3] == "w");
            int movesCount = 0;
            for (size_t i = 8; i < tokens.size(); ++i) {
                if (tokens[i] == "moves") {
                    movesCount = static_cast<int>(tokens.size() - (i + 1));
                    break;
                }
            }
            if (movesCount % 2 == 1) sideWhite = !sideWhite;
        }
        std::lock_guard<std::mutex> lk(positionMutex_);
        positionCmd_ = line;
        sideWhite_ = sideWhite;
    }

    static bool parseI64(const std::string& s, int64_t& out) {
        try {
            size_t pos = 0;
            long long v = std::stoll(s, &pos);
            if (pos != s.size()) return false;
            out = static_cast<int64_t>(v);
            return true;
        } catch (...) {
            return false;
        }
    }

    void handleGo(const std::string& line) {
        // Ensure no previous search thread is still alive.
        if (searchThread_.joinable()) {
            stopRequested_.store(true);
            if (sup_) sup_->sendStop();
            searchThread_.join();
            searching_.store(false);
        }

        ensureEngines();

        std::string posCmd;
        bool whiteToMove = true;
        {
            std::lock_guard<std::mutex> lk(positionMutex_);
            posCmd = positionCmd_;
            whiteToMove = sideWhite_;
        }

        GoParams params;
        params.white_to_move = whiteToMove;
        params.move_overhead_ms = cfg_.move_overhead_ms;

        auto tokens = splitSpaces(line);
        for (size_t i = 1; i < tokens.size(); ++i) {
            const std::string& t = tokens[i];
            int64_t val = 0;
            if (t == "infinite") {
                params.infinite = true;
            } else if (t == "ponder") {
                params.ponder = true;
            } else if ((t == "wtime" || t == "btime" || t == "winc" || t == "binc" ||
                        t == "movestogo" || t == "movetime" || t == "depth" || t == "nodes") &&
                       i + 1 < tokens.size() && parseI64(tokens[i + 1], val)) {
                ++i;
                if (t == "wtime") params.wtime = val;
                else if (t == "btime") params.btime = val;
                else if (t == "winc") params.winc = val;
                else if (t == "binc") params.binc = val;
                else if (t == "movestogo") params.movestogo = val;
                else if (t == "movetime") params.movetime = val;
                else if (t == "depth") params.depth = val;
                else if (t == "nodes") params.nodes = val;
            }
        }

        stopRequested_.store(false);
        searching_.store(true);
        ++moveCounter_;
        const int moveIndex = moveCounter_;
        const std::string gameId = cfg_.fusion.gameIdPrefix + "_p" + std::to_string(pid_) + "_g" +
                                   std::to_string(gameCounter_);

        std::string primaryName = sup_ ? sup_->primaryName() : "none";
        std::string modeName = sup_ ? sup_->fusionMode() : cfg_.fusion.mode;
        searchThread_ = std::thread([this, params, posCmd, primaryName, modeName, gameId, moveIndex]() {
            auto t0 = std::chrono::steady_clock::now();
            SearchResult res;
            if (sup_) {
                res = sup_->search(params, posCmd, gameId, moveIndex, stopRequested_);
            } else {
                res.ok = false;
                res.bestmove = "0000";
                res.engineName = "none";
                res.error = "supervisor missing";
            }
            auto elapsed = std::chrono::duration_cast<std::chrono::milliseconds>(
                               std::chrono::steady_clock::now() - t0)
                               .count();

            std::string engineName = res.engineName.empty() ? "none" : res.engineName;
            std::string info = "info string maxxen engine=" + engineName +
                               " primary=" + primaryName +
                               " mode=" + modeName +
                               " fallback=" + (res.usedFallback ? "1" : "0") +
                               " time_ms=" + std::to_string(elapsed);
            if (!res.telemetry.empty()) info += " " + res.telemetry;
            printLine(info);

            if (res.ok && !res.bestmove.empty() && res.bestmove != "0000") {
                std::string out = "bestmove " + res.bestmove;
                if (!res.ponder.empty()) out += " ponder " + res.ponder;
                printLine(out);
            } else {
                printLine("bestmove 0000");
            }
            searching_.store(false);
        });
    }

    void handleStop() {
        stopRequested_.store(true);
        if (sup_) sup_->sendStop();
    }

    void handleQuit() {
        stopRequested_.store(true);
        if (sup_) sup_->sendStop();
        if (searchThread_.joinable()) searchThread_.join();
        if (sup_) sup_->shutdown();
    }

    std::string home_;
    std::string configPath_;
    Config cfg_;
    std::unique_ptr<EngineSupervisor> sup_;

    std::atomic<bool> needRestart_{false};
    std::atomic<bool> pendingConfigReload_{false};
    std::atomic<bool> searching_{false};
    std::atomic<bool> stopRequested_{false};
    std::thread searchThread_;

    std::mutex positionMutex_;
    std::string positionCmd_ = "position startpos";
    bool sideWhite_ = true;
    int pid_ = 0;
    int threadBudget_ = 0;  // CLI --thread-budget > 0 overrides env/hardware_concurrency
    int gameCounter_ = 1;
    int moveCounter_ = 0;
};

}  // namespace

int main(int argc, char** argv) {
#ifndef _WIN32
    // Ignore SIGPIPE so a dead child engine pipe yields write errors instead of process termination.
    std::signal(SIGPIPE, SIG_IGN);
#endif
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);

    UciSession session(argc, argv);
    session.run();
    return 0;
}
