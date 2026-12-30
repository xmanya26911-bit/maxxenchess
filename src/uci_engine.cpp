#include "maxxen/uci_engine.hpp"

#include <algorithm>
#include <chrono>
#include <filesystem>
#include <set>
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

bool parseInt(const std::string& s, int& out) {
    try {
        size_t pos = 0;
        int v = std::stoi(s, &pos);
        if (pos != s.size()) return false;
        out = v;
        return true;
    } catch (...) {
        return false;
    }
}

bool parseInt64(const std::string& s, int64_t& out) {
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

bool parseDouble(const std::string& s, double& out) {
    try {
        size_t pos = 0;
        double v = std::stod(s, &pos);
        if (pos != s.size()) return false;
        out = v;
        return true;
    } catch (...) {
        return false;
    }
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

    if (name_ == "stockfish") {
        if (cfg_.threads > 0) setOptionIfSupported("Threads", std::to_string(cfg_.threads));
        if (cfg_.hash_mb > 0) setOptionIfSupported("Hash", std::to_string(cfg_.hash_mb));
        if (cfg_.multipv > 0) setOptionIfSupported("MultiPV", std::to_string(cfg_.multipv));
        if (cfg_.move_overhead_ms >= 0) setOptionIfSupported("Move Overhead", std::to_string(cfg_.move_overhead_ms));
        setOptionIfSupported("UCI_ShowWDL", "true");
        if (!cfg_.eval_file.empty()) setOptionIfSupported("EvalFile", cfg_.eval_file);
    } else if (name_ == "lc0") {
        if (cfg_.threads > 0) setOptionIfSupported("Threads", std::to_string(cfg_.threads));
        if (cfg_.multipv > 0) setOptionIfSupported("MultiPV", std::to_string(cfg_.multipv));
        if (cfg_.minibatch_size > 0) setOptionIfSupported("MinibatchSize", std::to_string(cfg_.minibatch_size));
        // Lc0 defaults MoveOverheadMs to 200 ms; only send when configured
        // (>= 0) so existing configs remain bit-compatible (default -1).
        if (cfg_.move_overhead_ms >= 0) {
            setOptionIfSupported("MoveOverheadMs", std::to_string(cfg_.move_overhead_ms));
        }
        setOptionIfSupported("UCI_ShowWDL", "true");
        setOptionIfSupported("ScoreType", "centipawn");
    } else if (name_ == "triumviratus") {
        if (cfg_.threads > 0) setOptionIfSupported("Threads", std::to_string(cfg_.threads));
        if (cfg_.hash_mb > 0) setOptionIfSupported("Hash", std::to_string(cfg_.hash_mb));
        if (cfg_.multipv > 0) setOptionIfSupported("MultiPV", std::to_string(cfg_.multipv));
        if (cfg_.move_overhead_ms >= 0) setOptionIfSupported("Move Overhead", std::to_string(cfg_.move_overhead_ms));
        setOptionIfSupported("UCI_ShowWDL", "true");
        if (!cfg_.eval_file.empty()) setOptionIfSupported("EvalFile", cfg_.eval_file);
    }
    // Syzygy tablebases (shared by Stockfish and Lc0; each option is sent only
    // if the engine advertises support and the configured directory exists).
    if (!cfg_.syzygy_dir.empty()) {
        std::error_code ec;
        if (std::filesystem::exists(cfg_.syzygy_dir, ec)) {
            setOptionIfSupported("SyzygyPath", cfg_.syzygy_dir);
            if (cfg_.syzygy_pieces > 0) {
                setOptionIfSupported("SyzygyProbeLimit", std::to_string(cfg_.syzygy_pieces));
            }
            if (cfg_.syzygy_probe_depth >= 0) {
                setOptionIfSupported("SyzygyProbeDepth", std::to_string(cfg_.syzygy_probe_depth));
            }
            if (cfg_.syzygy_50move_rule >= 0) {
                setOptionIfSupported("Syzygy50MoveRule", cfg_.syzygy_50move_rule > 0 ? "true" : "false");
            }
        }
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
    std::map<int, EngineCandidate> candMap;

    auto finish = [&](bool ok, const std::string& err) -> SearchResult {
        res.elapsedMs = std::chrono::duration_cast<std::chrono::milliseconds>(Clock::now() - start).count();
        res.ok = ok;
        res.error = err;
        res.candidates.clear();
        if (ok && validMoveToken(res.bestmove)) {
            // Ensure rank 1 matches bestmove and build deduplicated rank-sorted vector.
            auto it1 = candMap.find(1);
            if (it1 == candMap.end() || it1->second.move != res.bestmove) {
                EngineCandidate top = (it1 != candMap.end()) ? it1->second : EngineCandidate{};
                top.move = res.bestmove;
                top.rank = 1;
                candMap[1] = top;
            }
            std::set<std::string> seen;
            for (const auto& kv : candMap) {
                if (!validMoveToken(kv.second.move)) continue;
                if (seen.count(kv.second.move)) continue;
                seen.insert(kv.second.move);
                res.candidates.push_back(kv.second);
            }
        }
        return res;
    };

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
            return finish(false, "timeout waiting for bestmove");
        }

        std::string line;
        LineResult lr = proc->waitLine(line, 20);
        if (lr == LineResult::Eof) {
            return finish(false, "engine exited while searching");
        }
        if (lr == LineResult::Timeout) continue;

        if (line.rfind("info", 0) == 0) {
            bool hasScoreOrPv = (line.find(" score ") != std::string::npos || line.find(" pv ") != std::string::npos);
            if (hasScoreOrPv) lastInfo_ = line;

            auto toks = splitSpaces(line);
            int mpv = 1;
            EngineCandidate c;
            bool hasPv = false;
            bool hasScore = false;
            for (size_t i = 1; i < toks.size(); ++i) {
                const std::string& t = toks[i];
                if (t == "multipv" && i + 1 < toks.size()) {
                    parseInt(toks[++i], mpv);
                } else if (t == "depth" && i + 1 < toks.size()) {
                    parseInt(toks[++i], c.depth);
                } else if (t == "seldepth" && i + 1 < toks.size()) {
                    parseInt(toks[++i], c.seldepth);
                } else if (t == "nodes" && i + 1 < toks.size()) {
                    parseInt64(toks[++i], c.nodes);
                } else if (t == "score" && i + 2 < toks.size()) {
                    if (toks[i + 1] == "cp" && parseInt(toks[i + 2], c.cp)) {
                        c.hasCp = true;
                        c.hasMate = false;
                        hasScore = true;
                        i += 2;
                    } else if (toks[i + 1] == "mate" && parseInt(toks[i + 2], c.mate)) {
                        c.hasMate = true;
                        c.hasCp = false;
                        hasScore = true;
                        i += 2;
                    }
                } else if (t == "wdl" && i + 3 < toks.size()) {
                    double w = 0, d = 0, l = 0;
                    if (parseDouble(toks[i + 1], w) && parseDouble(toks[i + 2], d) && parseDouble(toks[i + 3], l)) {
                        double sum = w + d + l;
                        if (sum > 1.5) {
                            w /= 1000.0;
                            d /= 1000.0;
                            l /= 1000.0;
                        }
                        c.hasWdl = true;
                        c.wdlWin = w;
                        c.wdlDraw = d;
                        c.wdlLoss = l;
                        i += 3;
                    }
                } else if (t == "pv" && i + 1 < toks.size()) {
                    for (size_t j = i + 1; j < toks.size(); ++j) c.pv.push_back(toks[j]);
                    if (!c.pv.empty()) {
                        c.move = c.pv[0];
                        hasPv = true;
                    }
                    break;
                }
            }
            if (hasPv && validMoveToken(c.move)) {
                c.rank = mpv;
                auto it = candMap.find(mpv);
                bool takeover = (it == candMap.end());
                if (!takeover) {
                    if (c.depth > it->second.depth) takeover = true;
                    else if (c.depth == it->second.depth && (hasScore || c.nodes >= it->second.nodes)) takeover = true;
                }
                if (takeover) candMap[mpv] = c;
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
            bool ok = validMoveToken(res.bestmove);
            return finish(ok, ok ? "" : ("invalid bestmove token: " + res.bestmove));
        }
    }
}

}  // namespace maxxen
