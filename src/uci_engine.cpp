#include "maxxen/uci_engine.hpp"

#include <algorithm>
#include <chrono>
#include <filesystem>
#include <sstream>

namespace maxxen {

namespace {

std::vector<std::string> splitSpaces(const std::string& s) {
    std::istringstream iss(s);
    std::vector<std::string> out;
    std::string tok;
    while (iss >> tok) out.push_back(tok);
    return out;
}

std::string trimCopy(const std::string& s) {
    size_t a = 0;
    while (a < s.size() && (s[a] == ' ' || s[a] == '\t')) ++a;
    size_t b = s.size();
    while (b > a && (s[b - 1] == ' ' || s[b - 1] == '\t')) --b;
    return s.substr(a, b - a);
}

bool validMoveToken(const std::string& m) {
    return !m.empty() && m != "0000" && m != "(none)";
}

}  // namespace

UciEngine::UciEngine(std::string name) : name_(std::move(name)) {}

UciEngine::~UciEngine() {
    shutdown();
}

bool UciEngine::start(const EngineConfig& cfg, const std::string& /*home*/, std::string& err) {
    shutdown();
    cfg_ = cfg;
    cfg_.name = name_;
    idName_.clear();
    options_.clear();
    lastInfo_.clear();

    if (!cfg_.enabled) {
        err = name_ + " is disabled in config";
        return false;
    }
    if (cfg_.path.empty()) {
        err = name_ + " path is empty";
        return false;
    }

    std::vector<std::string> args = cfg_.args;
    if (name_ == "lc0" && !cfg_.weights.empty()) {
        bool hasWeights = false;
        for (const auto& a : args) {
            if (a.rfind("--weights", 0) == 0) {
                hasWeights = true;
                break;
            }
        }
        if (!hasWeights) {
            args.push_back("--weights=" + cfg_.weights);
        }
    }

    std::filesystem::path exe(cfg_.path);
    std::string workDir = exe.parent_path().string();

    auto proc = std::make_unique<Process>();
    if (!proc->start(cfg_.path, args, workDir, err)) {
        err = name_ + ": " + err;
        return false;
    }
    {
        std::lock_guard<std::mutex> lk(lifecycleMutex_);
        proc_ = std::move(proc);
    }

    if (!handshakeAndConfigure(err)) {
        err = name_ + ": " + err;
        shutdown();
        return false;
    }
    return true;
}

bool UciEngine::restart(const EngineConfig& cfg, const std::string& home, std::string& err) {
    shutdown();
    return start(cfg, home, err);
}

void UciEngine::shutdown() {
    std::lock_guard<std::mutex> lk(lifecycleMutex_);
    if (proc_) {
        proc_->sendLine("quit");
        proc_->shutdown(800);
        proc_.reset();
    }
}

bool UciEngine::isHealthy() const {
    std::lock_guard<std::mutex> lk(lifecycleMutex_);
    return proc_ && proc_->isRunning() && !proc_->eof();
}

bool UciEngine::sendLine(const std::string& line) {
    std::lock_guard<std::mutex> lk(lifecycleMutex_);
    if (!proc_) return false;
    return proc_->sendLine(line);
}

bool UciEngine::setOptionIfSupported(const std::string& name, const std::string& value) {
    if (options_.find(name) == options_.end()) return false;
    return sendLine("setoption name " + name + " value " + value);
}

bool UciEngine::isready(int timeoutMs, std::string& err) {
    if (!sendLine("isready")) {
        err = "failed to send isready";
        return false;
    }
    return waitForToken("readyok", timeoutMs, err);
}

bool UciEngine::ucinewgame(std::string& /*err*/) {
    return sendLine("ucinewgame");
}

bool UciEngine::sendPosition(const std::string& positionCmd) {
    return sendLine(positionCmd);
}

bool UciEngine::startGo(const std::vector<std::string>& goArgs) {
    std::string line = "go";
    for (const auto& a : goArgs) {
        line.push_back(' ');
        line += a;
    }
    lastInfo_.clear();
    return sendLine(line);
}

void UciEngine::sendStop() {
    std::lock_guard<std::mutex> lk(lifecycleMutex_);
    if (proc_) proc_->sendLine("stop");
}

bool UciEngine::waitForToken(const std::string& token, int timeoutMs, std::string& err) {
    Process* proc = nullptr;
    {
        std::lock_guard<std::mutex> lk(lifecycleMutex_);
        proc = proc_.get();
    }
    if (!proc) {
        err = "engine not running";
        return false;
    }
    auto start = std::chrono::steady_clock::now();
    while (true) {
        int slice = 25;
        if (timeoutMs > 0) {
            auto elapsed = std::chrono::duration_cast<std::chrono::milliseconds>(
                               std::chrono::steady_clock::now() - start)
                               .count();
            if (elapsed >= timeoutMs) {
                err = "timeout waiting for " + token;
                return false;
            }
            slice = static_cast<int>(std::min<int64_t>(25, timeoutMs - elapsed));
            if (slice <= 0) slice = 1;
        }
        std::string line;
        LineResult lr = proc->waitLine(line, slice);
        if (lr == LineResult::Eof) {
            err = "engine EOF while waiting for " + token;
            return false;
        }
        if (lr == LineResult::Timeout) continue;
        if (line == token) return true;
    }
}

bool UciEngine::handshakeAndConfigure(std::string& err) {
    Process* proc = nullptr;
    {
        std::lock_guard<std::mutex> lk(lifecycleMutex_);
        proc = proc_.get();
    }
    if (!proc) {
        err = "engine not running";
        return false;
    }

    if (!proc->sendLine("uci")) {
        err = "failed to send uci";
        return false;
    }

    auto start = std::chrono::steady_clock::now();
    bool gotUciOk = false;
    while (!gotUciOk) {
        auto elapsed = std::chrono::duration_cast<std::chrono::milliseconds>(
                           std::chrono::steady_clock::now() - start)
                           .count();
        if (elapsed >= 20000) {
            err = "timeout waiting for uciok";
            return false;
        }
        std::string line;
        LineResult lr = proc->waitLine(line, 100);
        if (lr == LineResult::Eof) {
            err = "engine EOF during uci handshake";
            return false;
        }
        if (lr == LineResult::Timeout) continue;

        if (line == "uciok") {
            gotUciOk = true;
        } else if (line.rfind("id name ", 0) == 0) {
            idName_ = trimCopy(line.substr(8));
        } else if (line.rfind("option name ", 0) == 0) {
            // option name <name> type <type> [default <default>]
            std::string rest = line.substr(12);
            size_t typePos = rest.find(" type ");
            if (typePos == std::string::npos) continue;
            UciOption opt;
            opt.name = trimCopy(rest.substr(0, typePos));
            std::string afterType = rest.substr(typePos + 6);
            size_t defPos = afterType.find(" default ");
            if (defPos == std::string::npos) {
                opt.type = trimCopy(afterType);
            } else {
                opt.type = trimCopy(afterType.substr(0, defPos));
                opt.defaultVal = afterType.substr(defPos + 9);
            }
            options_[opt.name] = opt;
        }
    }

    // Apply engine-specific UCI options that are supported by this engine.
    if (name_ == "stockfish") {
        if (cfg_.threads > 0) setOptionIfSupported("Threads", std::to_string(cfg_.threads));
        if (cfg_.hash_mb > 0) setOptionIfSupported("Hash", std::to_string(cfg_.hash_mb));
        if (cfg_.multipv > 0) setOptionIfSupported("MultiPV", std::to_string(cfg_.multipv));
        if (cfg_.move_overhead_ms >= 0) setOptionIfSupported("Move Overhead", std::to_string(cfg_.move_overhead_ms));
        if (!cfg_.eval_file.empty()) setOptionIfSupported("EvalFile", cfg_.eval_file);
    } else if (name_ == "lc0") {
        if (cfg_.threads > 0) setOptionIfSupported("Threads", std::to_string(cfg_.threads));
        if (cfg_.multipv > 0) setOptionIfSupported("MultiPV", std::to_string(cfg_.multipv));
        if (cfg_.minibatch_size > 0) setOptionIfSupported("MiniBatchSize", std::to_string(cfg_.minibatch_size));
    }

    return isready(cfg_.ready_timeout_ms, err);
}

SearchResult UciEngine::waitBestmove(int timeoutMs, const std::atomic<bool>& stopRequested) {
    SearchResult res;
    res.engineName = name_;

    Process* proc = nullptr;
    {
        std::lock_guard<std::mutex> lk(lifecycleMutex_);
        proc = proc_.get();
    }
    if (!proc) {
        res.error = "engine not running";
        return res;
    }

    using Clock = std::chrono::steady_clock;
    auto start = Clock::now();
    auto maxTime = Clock::time_point::max();
    auto deadline = (timeoutMs > 0) ? (start + std::chrono::milliseconds(timeoutMs)) : maxTime;
    bool stopIssued = false;

    while (true) {
        auto now = Clock::now();

        if (stopRequested.load() && !stopIssued) {
            proc->sendLine("stop");
            stopIssued = true;
            auto grace = now + std::chrono::milliseconds(3000);
            if (deadline == maxTime || grace < deadline) deadline = grace;
        }

        if (deadline != maxTime && now >= deadline) {
            if (!stopIssued) {
                proc->sendLine("stop");
                stopIssued = true;
                deadline = now + std::chrono::milliseconds(1500);
                continue;
            }
            res.error = "timeout waiting for bestmove";
            return res;
        }

        std::string line;
        LineResult lr = proc->waitLine(line, 20);
        if (lr == LineResult::Eof) {
            res.error = "engine exited while searching";
            return res;
        }
        if (lr == LineResult::Timeout) continue;

        if (line.rfind("info", 0) == 0) {
            if (line.find(" score ") != std::string::npos || line.find(" pv ") != std::string::npos) {
                lastInfo_ = line;
            }
            continue;
        }
        if (line.rfind("bestmove", 0) == 0) {
            auto toks = splitSpaces(line);
            if (toks.size() >= 2) {
                res.bestmove = toks[1];
                if (toks.size() >= 4 && toks[2] == "ponder") {
                    res.ponder = toks[3];
                }
            }
            res.infoLine = lastInfo_;
            res.ok = validMoveToken(res.bestmove);
            if (!res.ok) res.error = "invalid bestmove token: " + res.bestmove;
            return res;
        }
        // Ignore other stdout lines while searching.
    }
}

}  // namespace maxxen
