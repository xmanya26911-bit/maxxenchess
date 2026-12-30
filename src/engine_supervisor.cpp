#include "maxxen/engine_supervisor.hpp"

#include <algorithm>
#include <filesystem>
#include <iostream>
#include <thread>

namespace maxxen {

namespace {

bool hasForcedMate(const SearchResult& res) {
    if (!res.ok) return false;
    for (const auto& c : res.candidates) {
        if (c.rank == 1 && c.hasMate && c.mate > 0) return true;
    }
    return false;
}

}  // namespace

EngineSupervisor::EngineSupervisor(Config cfg, int processPid)
    : cfg_(std::move(cfg)),
      pid_(processPid),
      primary_(cfg_.primary == "lc0" ? "lc0" : "stockfish"),
      sf_(std::make_unique<UciEngine>("stockfish")),
      lc0_(std::make_unique<UciEngine>("lc0")),
      tri_(std::make_unique<UciEngine>("triumviratus")) {}

EngineSupervisor::~EngineSupervisor() {
    shutdown();
}

void EngineSupervisor::logErr(const std::string& msg) {
    std::cerr << "[maxxen] " << msg << std::endl;
}

bool EngineSupervisor::validMove(const std::string& m) {
    return !m.empty() && m != "0000" && m != "(none)";
}

bool EngineSupervisor::startEngine(UciEngine& eng, const EngineConfig& ecfg, std::string& err) {
    if (!ecfg.enabled) {
        err = eng.name() + " disabled in config";
        return false;
    }
    std::string localErr;
    if (!eng.start(ecfg, cfg_.home, localErr)) {
        err = localErr;
        logErr("failed to start " + eng.name() + ": " + localErr);
        return false;
    }
    return true;
}

bool EngineSupervisor::initialize(std::string& err) {
    std::lock_guard<std::mutex> lk(stateMutex_);
    if (initialized_) return true;
    bool sfOk = false, lcOk = false, triOk = false;
    std::string sfErr, lcErr, triErr;
    if (cfg_.stockfish.enabled) sfOk = startEngine(*sf_, cfg_.stockfish, sfErr);
    if (cfg_.lc0.enabled) lcOk = startEngine(*lc0_, cfg_.lc0, lcErr);
    if (cfg_.triumviratus.enabled) triOk = startEngine(*tri_, cfg_.triumviratus, triErr);
    initialized_ = true;

    engineLockHash_ = DisagreementLogger::sha256FileHex(cfg_.baseline_lock_path);

    rankerLoaded_ = false;
    if (cfg_.fusion.rankerEnabled) {
        std::string rerr;
        if (rankerModel_.load(cfg_.fusion.rankerModelPath, rerr)) {
            rankerLoaded_ = true;
            logErr("ranker loaded: " + cfg_.fusion.rankerModelPath + " weight=" +
                   std::to_string(cfg_.fusion.rankerWeight));
        } else {
            logErr("ranker disabled: " + rerr);
        }
    }

    syzygyLoaded_ = false;
    if (!cfg_.syzygy_dir.empty()) {
        std::error_code sec;
        if (std::filesystem::is_directory(cfg_.syzygy_dir, sec) && syzygy_.init(cfg_.syzygy_dir)) {
            syzygyLoaded_ = true;
            logErr("syzygy loaded: " + cfg_.syzygy_dir + " max_pieces=" +
                   std::to_string(syzygy_.maxPieces()));
        } else {
            logErr("syzygy disabled: tablebase dir not initialized: " + cfg_.syzygy_dir);
        }
    }

    if (!sfOk && !lcOk && !triOk) {
        err = "no engines available: sf=" + sfErr + "; lc0=" + lcErr + "; tri=" + triErr;
        return false;
    }
    if (primary_ == "stockfish" && !sfOk && lcOk) {
        logErr("primary stockfish failed; falling back to lc0");
        primary_ = "lc0";
    } else if (primary_ == "lc0" && !lcOk && sfOk) {
        logErr("primary lc0 failed; falling back to stockfish");
        primary_ = "stockfish";
    }
    return true;
}

bool EngineSupervisor::ensureLoggerOpen() {
    if (logger_.isOpen()) return true;
    std::filesystem::path dir = std::filesystem::path(cfg_.fusion.stageDir) / "disagreements";
    std::filesystem::path file = dir / ("hybrid_" + std::to_string(pid_) + ".jsonl");
    std::string lerr;
    if (!logger_.open(file.string(), engineLockHash_, lerr)) {
        logErr("logger open failed: " + lerr);
        return false;
    }
    return true;
}

bool EngineSupervisor::ensureHealthy(UciEngine& eng, const EngineConfig& ecfg, std::string& err) {
    if (!ecfg.enabled) {
        err = eng.name() + " disabled";
        return false;
    }
    if (eng.isHealthy()) return true;
    logErr("engine " + eng.name() + " unhealthy; attempting restart");
    if (eng.restart(ecfg, cfg_.home, err)) {
        logErr("engine " + eng.name() + " restarted successfully");
        return true;
    }
    logErr("engine " + eng.name() + " restart failed: " + err);
    return false;
}

bool EngineSupervisor::isready(std::string& err) {
    if (!initialized_) {
        return initialize(err);
    }
    UciEngine* prim = (primary_ == "lc0") ? lc0_.get() : sf_.get();
    const EngineConfig& pcfg = (prim == sf_.get()) ? cfg_.stockfish : cfg_.lc0;
    UciEngine* sec = (prim == sf_.get()) ? lc0_.get() : sf_.get();
    const EngineConfig& scfg = (sec == sf_.get()) ? cfg_.stockfish : cfg_.lc0;

    std::string primErr;
    bool primOk = ensureHealthy(*prim, pcfg, primErr);
    std::string secErr;
    bool secOk = false;
    if (scfg.enabled) {
        secOk = ensureHealthy(*sec, scfg, secErr);
    }
    bool triErrOk = false;
    if (cfg_.triumviratus.enabled) {
        std::string triErr;
        triErrOk = ensureHealthy(*tri_, cfg_.triumviratus, triErr);
    }
    if (!primOk && secOk) {
        logErr("primary unhealthy during isready; switching primary to " + sec->name());
        primary_ = sec->name();
        return true;
    }
    if (!primOk && !secOk) {
        if (triErrOk) return true;
        err = "both engines unhealthy: " + primErr + " | " + secErr;
        return false;
    }
    return true;
}

bool EngineSupervisor::ucinewgame(std::string& err) {
    if (!initialized_) {
        return initialize(err);
    }
    std::string e;
    if (cfg_.stockfish.enabled) ensureHealthy(*sf_, cfg_.stockfish, e);
    if (cfg_.lc0.enabled) ensureHealthy(*lc0_, cfg_.lc0, e);
    if (cfg_.triumviratus.enabled) ensureHealthy(*tri_, cfg_.triumviratus, e);
    if (sf_->isHealthy()) sf_->ucinewgame(e);
    if (lc0_->isHealthy()) lc0_->ucinewgame(e);
    if (tri_->isHealthy()) tri_->ucinewgame(e);
    return true;
}

bool EngineSupervisor::setPrimary(const std::string& name, std::string& err) {
    if (name != "stockfish" && name != "lc0") {
        err = "invalid PrimaryEngine value: " + name;
        return false;
    }
    if (name == "lc0" && !cfg_.lc0.enabled) {
        err = "lc0 is disabled in config";
        return false;
    }
    if (name == "stockfish" && !cfg_.stockfish.enabled) {
        err = "stockfish is disabled in config";
        return false;
    }
    std::lock_guard<std::mutex> lk(stateMutex_);
    primary_ = name;
    if (initialized_) {
        if (name == "lc0") return ensureHealthy(*lc0_, cfg_.lc0, err);
        return ensureHealthy(*sf_, cfg_.stockfish, err);
    }
    return true;
}

bool EngineSupervisor::setFusionMode(const std::string& mode, std::string& err) {
    if (mode != "hybrid" && mode != "single" && mode != "stockfish_only" &&
        mode != "lc0_only" && mode != "triumvirate") {
        err = "invalid FusionMode value: " + mode;
        return false;
    }
    cfg_.fusion.mode = mode;
    return true;
}

SearchResult EngineSupervisor::tryFallback(UciEngine* eng,
                                           const EngineConfig& ecfg,
                                           const std::string& positionCmd,
                                           int fallbackMs,
                                           const std::atomic<bool>& stopRequested) {
    SearchResult fail;
    fail.engineName = eng ? eng->name() : "none";
    if (!eng || !ecfg.enabled) {
        fail.error = "fallback engine unavailable";
        return fail;
    }
    std::string err;
    if (!ensureHealthy(*eng, ecfg, err)) {
        fail.error = "fallback restart failed: " + err;
        return fail;
    }
    if (!eng->sendPosition(positionCmd)) {
        fail.error = "fallback failed to send position";
        return fail;
    }
    int ms = std::max(50, fallbackMs);
    if (stopRequested.load()) ms = 50;
    if (!eng->startGo({"movetime", std::to_string(ms)})) {
        fail.error = "fallback failed to start go";
        return fail;
    }
    auto res = eng->waitBestmove(ms + 15000, stopRequested);
    if (res.ok && validMove(res.bestmove)) {
        res.engineName = eng->name();
        res.usedFallback = true;
        return res;
    }
    fail.error = "fallback search failed: " + res.error;
    return fail;
}

SearchResult EngineSupervisor::searchSinglePrimary(const std::string& targetPrimary,
                                                   const GoParams& params,
                                                   const std::string& positionCmd,
                                                   const std::atomic<bool>& stopRequested) {
    UciEngine* prim = (targetPrimary == "lc0") ? lc0_.get() : sf_.get();
    const EngineConfig& pcfg = (prim == sf_.get()) ? cfg_.stockfish : cfg_.lc0;
    UciEngine* sec = (prim == sf_.get()) ? lc0_.get() : sf_.get();
    const EngineConfig& scfg = (sec == sf_.get()) ? cfg_.stockfish : cfg_.lc0;

    TimeBudget budget = computeBudget(params);

    std::string err;
    bool primReady = ensureHealthy(*prim, pcfg, err);
    if (primReady) {
        if (!prim->sendPosition(positionCmd)) {
            primReady = false;
            err = "sendPosition failed";
        }
    }
    if (sec && scfg.enabled && sec->isHealthy()) {
        sec->sendPosition(positionCmd);
    }

    if (primReady) {
        if (prim->startGo(budget.go_args)) {
            int waitMs = budget.hard_timeout_ms;
            if (waitMs > 0) waitMs += std::max(0, pcfg.search_grace_ms);
            auto res = prim->waitBestmove(waitMs, stopRequested);
            if (res.ok && validMove(res.bestmove)) {
                res.engineName = prim->name();
                res.usedFallback = false;
                res.telemetry = "mode=single engine=" + prim->name();
                return res;
            }
            logErr("primary " + prim->name() + " search failed: " + res.error);
        } else {
            logErr("primary " + prim->name() + " failed to start go");
        }
        if (!prim->isHealthy()) {
            prim->shutdown();
        } else if (!stopRequested.load()) {
            prim->shutdown();
        }
    } else {
        logErr("primary " + prim->name() + " unavailable: " + err);
    }

    int fbMs = budget.fallback_movetime_ms;
    if (stopRequested.load()) fbMs = 50;

    if (sec && sec != prim) {
        auto r = tryFallback(sec, scfg, positionCmd, fbMs, stopRequested);
        if (r.ok) {
            logErr("used fallback engine " + r.engineName + " (" + std::to_string(fbMs) + "ms)");
            r.telemetry = "mode=single-fallback engine=" + r.engineName;
            return r;
        }
        logErr("secondary fallback failed: " + r.error);
    }
    auto r2 = tryFallback(prim, pcfg, positionCmd, fbMs, stopRequested);
    if (r2.ok) {
        logErr("used restarted primary fallback " + r2.engineName);
        r2.telemetry = "mode=single-fallback engine=" + r2.engineName;
        return r2;
    }
    logErr("all engines failed: " + r2.error);

    SearchResult fail;
    fail.ok = false;
    fail.bestmove = "0000";
    fail.engineName = "none";
    fail.error = "all engines failed";
    return fail;
}

SearchResult EngineSupervisor::searchHybrid(const GoParams& params,
                                            const std::string& positionCmd,
                                            const std::string& gameId,
                                            int moveIndex,
                                            const std::atomic<bool>& stopRequested) {
    std::string perr;
    PositionFeatures pos = extractPositionFeatures(positionCmd, perr);
    if (!perr.empty()) {
        logErr("position feature parse warning (using best effort): " + perr);
    }

    // Make sure both enabled engines are alive before starting parallel workers.
    std::string e1, e2;
    bool sfReady = cfg_.stockfish.enabled && ensureHealthy(*sf_, cfg_.stockfish, e1);
    bool lcReady = cfg_.lc0.enabled && ensureHealthy(*lc0_, cfg_.lc0, e2);

    TimeBudget tb = computeBudget(params);
    std::vector<std::string> goArgs;
    int sfWaitMs = 0, lc0WaitMs = 0;
    bool clockMode = (params.wtime >= 0 && params.btime >= 0 && params.movetime < 0 &&
                      params.depth < 0 && params.nodes < 0 && !params.infinite && !params.ponder);

    if (params.infinite || params.ponder) {
        goArgs = {"infinite"};
        sfWaitMs = 0;
        lc0WaitMs = 0;
    } else if (params.movetime >= 0) {
        int64_t mt = std::max<int64_t>(1, params.movetime);
        goArgs = {"movetime", std::to_string(mt)};
        sfWaitMs = static_cast<int>(std::min<int64_t>(mt + std::max(500, cfg_.stockfish.search_grace_ms + 250), 3600000));
        lc0WaitMs = static_cast<int>(std::min<int64_t>(mt + std::max(1000, cfg_.lc0.search_grace_ms), 3600000));
    } else if (params.depth >= 0 || params.nodes >= 0) {
        goArgs = tb.go_args;
        int base = tb.hard_timeout_ms > 0 ? tb.hard_timeout_ms : 180000;
        sfWaitMs = base + std::max(0, cfg_.stockfish.search_grace_ms);
        lc0WaitMs = base + std::max(0, cfg_.lc0.search_grace_ms);
    } else if (clockMode) {
        // Pass the player clock directly so internal engines apply their own
        // time management, move overhead and movestogo handling (matching
        // single-engine mode); computeBudget already bounds hard timeout.
        goArgs = tb.go_args;
        int hardMs = tb.hard_timeout_ms > 0 ? tb.hard_timeout_ms : 30000;
        sfWaitMs = hardMs + std::max(0, cfg_.stockfish.search_grace_ms);
        lc0WaitMs = hardMs + std::max(0, cfg_.lc0.search_grace_ms);
    } else {
        goArgs = {"infinite"};
        sfWaitMs = 0;
        lc0WaitMs = 0;
    }

    auto runEngine = [&](UciEngine* eng, int waitMs) -> SearchResult {
        SearchResult r;
        r.engineName = eng ? eng->name() : "none";
        if (!eng || !eng->isHealthy()) {
            r.ok = false;
            r.error = "engine not healthy";
            return r;
        }
        if (!eng->sendPosition(positionCmd)) {
            r.ok = false;
            r.error = "sendPosition failed";
            return r;
        }
        if (!eng->startGo(goArgs)) {
            r.ok = false;
            r.error = "startGo failed";
            return r;
        }
        return eng->waitBestmove(waitMs, stopRequested);
    };

    SearchResult sfRes, lcRes;
    sfRes.engineName = "stockfish";
    lcRes.engineName = "lc0";
    sfRes.ok = false;
    lcRes.ok = false;
    std::atomic<bool> lcDone{false};

    std::thread sfThread;
    std::thread lcThread;
    if (sfReady) {
        sfThread = std::thread([&]() { sfRes = runEngine(sf_.get(), sfWaitMs); });
    } else {
        sfRes.error = e1.empty() ? "stockfish unavailable" : e1;
    }
    if (lcReady) {
        lcThread = std::thread([&]() {
            lcRes = runEngine(lc0_.get(), lc0WaitMs);
            lcDone.store(true);
        });
    } else {
        lcRes.error = e2.empty() ? "lc0 unavailable" : e2;
    }
    if (sfThread.joinable()) sfThread.join();
    // Optional consensus early-stop: if SF has a forced mate and Lc0 is still
    // searching, stop Lc0 immediately to preserve clock time (no-op by default).
    if (cfg_.fusion.consensusEarlyStop && !lcDone.load() && hasForcedMate(sfRes) && lc0_) {
        lc0_->sendStop();
    }
    if (lcThread.joinable()) lcThread.join();

    // Clean up engines that hung/crashed during the parallel window.
    if (sfRes.error.find("exited") != std::string::npos || sfRes.error.find("timeout") != std::string::npos) {
        sf_->shutdown();
    }
    if (lcRes.error.find("exited") != std::string::npos || lcRes.error.find("timeout") != std::string::npos) {
        lc0_->shutdown();
    }

    FusionDecision dec = fuseCandidates(pos, sfRes, lcRes, cfg_.fusion,
                                        rankerLoaded_ ? &rankerModel_ : nullptr,
                                        syzygyLoaded_ ? &syzygy_ : nullptr);

    const bool shouldLog = cfg_.fusion.logAll || (cfg_.fusion.logDisagreements && dec.disagreement);
    if (shouldLog && dec.ok) {
        if (ensureLoggerOpen()) {
            int budgetMs = 0;
            if (params.movetime >= 0) budgetMs = static_cast<int>(params.movetime);
            else if (clockMode) budgetMs = tb.soft_budget_ms;
            else if (tb.hard_timeout_ms > 0) budgetMs = tb.hard_timeout_ms;
            if (!logger_.logDecision(dec, gameId, moveIndex, budgetMs)) {
                logErr("failed to write disagreement log record");
            }
        }
    }

    if (dec.ok) {
        SearchResult out;
        out.ok = true;
        out.bestmove = dec.bestmove;
        out.ponder = dec.ponder;
        out.engineName = dec.engineSource;
        out.usedFallback = (!sfRes.ok && !lcRes.ok);
        out.elapsedMs = std::max(sfRes.elapsedMs, lcRes.elapsedMs);
        out.telemetry = fusionSummary(dec);
        out.positionClass = dec.positionClass;
        out.disagreement = dec.disagreement;
        return out;
    }

    // Both engines failed: use M1 fallback chain.
    int fbMs = std::max(50, tb.fallback_movetime_ms);
    if (stopRequested.load()) fbMs = 50;
    auto r1 = tryFallback(sf_.get(), cfg_.stockfish, positionCmd, fbMs, stopRequested);
    if (r1.ok) {
        r1.telemetry = "mode=level2-fallback engine=" + r1.engineName;
        return r1;
    }
    auto r2 = tryFallback(lc0_.get(), cfg_.lc0, positionCmd, fbMs, stopRequested);
    if (r2.ok) {
        r2.telemetry = "mode=level2-fallback engine=" + r2.engineName;
        return r2;
    }
    SearchResult fail;
    fail.ok = false;
    fail.bestmove = "0000";
    fail.engineName = "fusion-failed";
    fail.error = "all engines failed";
    return fail;
}

SearchResult EngineSupervisor::searchTriumvirate(const GoParams& params,
                                                 const std::string& positionCmd,
                                                 const std::string& gameId,
                                                 int moveIndex,
                                                 const std::atomic<bool>& stopRequested) {
    std::string perr;
    PositionFeatures pos = extractPositionFeatures(positionCmd, perr);
    if (!perr.empty()) {
        logErr("position feature parse warning (using best effort): " + perr);
    }

    std::string e1, e2, e3;
    bool sfReady = cfg_.stockfish.enabled && ensureHealthy(*sf_, cfg_.stockfish, e1);
    bool lcReady = cfg_.lc0.enabled && ensureHealthy(*lc0_, cfg_.lc0, e2);
    bool triReady = cfg_.triumviratus.enabled && ensureHealthy(*tri_, cfg_.triumviratus, e3);

    TimeBudget tb = computeBudget(params);
    std::vector<std::string> goArgs;
    int sfWaitMs = 0, lc0WaitMs = 0, triWaitMs = 0;
    bool clockMode = (params.wtime >= 0 && params.btime >= 0 && params.movetime < 0 &&
                      params.depth < 0 && params.nodes < 0 && !params.infinite && !params.ponder);

    if (params.infinite || params.ponder) {
        goArgs = {"infinite"};
        sfWaitMs = lc0WaitMs = triWaitMs = 0;
    } else if (params.movetime >= 0) {
        int64_t mt = std::max<int64_t>(1, params.movetime);
        goArgs = {"movetime", std::to_string(mt)};
        sfWaitMs = static_cast<int>(std::min<int64_t>(mt + std::max(500, cfg_.stockfish.search_grace_ms + 250), 3600000));
        lc0WaitMs = static_cast<int>(std::min<int64_t>(mt + std::max(1000, cfg_.lc0.search_grace_ms), 3600000));
        triWaitMs = static_cast<int>(std::min<int64_t>(mt + std::max(500, cfg_.triumviratus.search_grace_ms + 250), 3600000));
    } else if (params.depth >= 0 || params.nodes >= 0) {
        goArgs = tb.go_args;
        int base = tb.hard_timeout_ms > 0 ? tb.hard_timeout_ms : 180000;
        sfWaitMs = base + std::max(0, cfg_.stockfish.search_grace_ms);
        lc0WaitMs = base + std::max(0, cfg_.lc0.search_grace_ms);
        triWaitMs = base + std::max(0, cfg_.triumviratus.search_grace_ms);
    } else if (clockMode) {
        goArgs = tb.go_args;
        int hardMs = tb.hard_timeout_ms > 0 ? tb.hard_timeout_ms : 30000;
        sfWaitMs = hardMs + std::max(0, cfg_.stockfish.search_grace_ms);
        lc0WaitMs = hardMs + std::max(0, cfg_.lc0.search_grace_ms);
        triWaitMs = hardMs + std::max(0, cfg_.triumviratus.search_grace_ms);
    } else {
        goArgs = {"infinite"};
        sfWaitMs = lc0WaitMs = triWaitMs = 0;
    }

    auto runEngine = [&](UciEngine* eng, int waitMs) -> SearchResult {
        SearchResult r;
        r.engineName = eng ? eng->name() : "none";
        if (!eng || !eng->isHealthy()) {
            r.ok = false;
            r.error = "engine not healthy";
            return r;
        }
        if (!eng->sendPosition(positionCmd)) {
            r.ok = false;
            r.error = "sendPosition failed";
            return r;
        }
        if (!eng->startGo(goArgs)) {
            r.ok = false;
            r.error = "startGo failed";
            return r;
        }
        return eng->waitBestmove(waitMs, stopRequested);
    };

    SearchResult sfRes, lcRes, triRes;
    sfRes.engineName = "stockfish";
    lcRes.engineName = "lc0";
    triRes.engineName = "triumviratus";
    sfRes.ok = false;
    lcRes.ok = false;
    triRes.ok = false;
    std::atomic<bool> lcDone{false};
    std::atomic<bool> triDone{false};

    std::thread sfThread;
    std::thread lcThread;
    std::thread triThread;
    if (sfReady) {
        sfThread = std::thread([&]() { sfRes = runEngine(sf_.get(), sfWaitMs); });
    } else {
        sfRes.error = e1.empty() ? "stockfish unavailable" : e1;
    }
    if (triReady) {
        triThread = std::thread([&]() {
            triRes = runEngine(tri_.get(), triWaitMs);
            triDone.store(true);
        });
    } else {
        triRes.error = e3.empty() ? "triumviratus unavailable" : e3;
    }
    if (lcReady) {
        lcThread = std::thread([&]() {
            lcRes = runEngine(lc0_.get(), lc0WaitMs);
            lcDone.store(true);
        });
    } else {
        lcRes.error = e2.empty() ? "lc0 unavailable" : e2;
    }
    if (sfThread.joinable()) sfThread.join();
    // Optional consensus early-stop: if SF has a forced mate and another
    // engine is still searching, stop it immediately (no-op by default).
    if (cfg_.fusion.consensusEarlyStop && hasForcedMate(sfRes)) {
        if (!triDone.load() && tri_) tri_->sendStop();
        if (!lcDone.load() && lc0_) lc0_->sendStop();
    }
    if (triThread.joinable()) triThread.join();
    if (lcThread.joinable()) lcThread.join();

    auto cleanupIfCrashed = [&](UciEngine* eng, const SearchResult& res) {
        if (!eng) return;
        if (res.error.find("exited") != std::string::npos || res.error.find("timeout") != std::string::npos) {
            eng->shutdown();
        }
    };
    cleanupIfCrashed(sf_.get(), sfRes);
    cleanupIfCrashed(lc0_.get(), lcRes);
    cleanupIfCrashed(tri_.get(), triRes);

    FusionDecision dec = fuseCandidates(pos, sfRes, lcRes, triRes, cfg_.fusion,
                                        rankerLoaded_ ? &rankerModel_ : nullptr,
                                        syzygyLoaded_ ? &syzygy_ : nullptr);

    const bool shouldLog = cfg_.fusion.logAll || (cfg_.fusion.logDisagreements && dec.disagreement);
    if (shouldLog && dec.ok) {
        if (ensureLoggerOpen()) {
            int budgetMs = 0;
            if (params.movetime >= 0) budgetMs = static_cast<int>(params.movetime);
            else if (clockMode) budgetMs = tb.soft_budget_ms;
            else if (tb.hard_timeout_ms > 0) budgetMs = tb.hard_timeout_ms;
            if (!logger_.logDecision(dec, gameId, moveIndex, budgetMs)) {
                logErr("failed to write disagreement log record");
            }
        }
    }

    if (dec.ok) {
        SearchResult out;
        out.ok = true;
        out.bestmove = dec.bestmove;
        out.ponder = dec.ponder;
        out.engineName = dec.engineSource;
        out.usedFallback = (!sfRes.ok && !lcRes.ok && !triRes.ok);
        out.elapsedMs = std::max({sfRes.elapsedMs, lcRes.elapsedMs, triRes.elapsedMs});
        out.telemetry = fusionSummary(dec);
        out.positionClass = dec.positionClass;
        out.disagreement = dec.disagreement;
        return out;
    }

    // All engines failed: use M1 fallback chain (SF -> Tri -> Lc0).
    int fbMs = std::max(50, tb.fallback_movetime_ms);
    if (stopRequested.load()) fbMs = 50;
    auto r1 = tryFallback(sf_.get(), cfg_.stockfish, positionCmd, fbMs, stopRequested);
    if (r1.ok) {
        r1.telemetry = "mode=level2-fallback engine=" + r1.engineName;
        return r1;
    }
    auto rTri = tryFallback(tri_.get(), cfg_.triumviratus, positionCmd, fbMs, stopRequested);
    if (rTri.ok) {
        rTri.telemetry = "mode=level2-fallback engine=" + rTri.engineName;
        return rTri;
    }
    auto r2 = tryFallback(lc0_.get(), cfg_.lc0, positionCmd, fbMs, stopRequested);
    if (r2.ok) {
        r2.telemetry = "mode=level2-fallback engine=" + r2.engineName;
        return r2;
    }
    SearchResult fail;
    fail.ok = false;
    fail.bestmove = "0000";
    fail.engineName = "fusion-failed";
    fail.error = "all engines failed";
    return fail;
}

SearchResult EngineSupervisor::search(const GoParams& params,
                                      const std::string& positionCmd,
                                      const std::string& gameId,
                                      int moveIndex,
                                      const std::atomic<bool>& stopRequested) {
    if (cfg_.fusion.mode == "hybrid") {
        return searchHybrid(params, positionCmd, gameId, moveIndex, stopRequested);
    }
    if (cfg_.fusion.mode == "triumvirate") {
        return searchTriumvirate(params, positionCmd, gameId, moveIndex, stopRequested);
    }
    if (cfg_.fusion.mode == "lc0_only") {
        return searchSinglePrimary("lc0", params, positionCmd, stopRequested);
    }
    if (cfg_.fusion.mode == "single") {
        return searchSinglePrimary(primary_, params, positionCmd, stopRequested);
    }
    return searchSinglePrimary("stockfish", params, positionCmd, stopRequested);
}

void EngineSupervisor::sendStop() {
    if (sf_) sf_->sendStop();
    if (lc0_) lc0_->sendStop();
    if (tri_) tri_->sendStop();
}

void EngineSupervisor::shutdown() {
    std::lock_guard<std::mutex> lk(stateMutex_);
    logger_.close();
    if (sf_) sf_->shutdown();
    if (lc0_) lc0_->shutdown();
    if (tri_) tri_->shutdown();
    initialized_ = false;
}

}  // namespace maxxen
