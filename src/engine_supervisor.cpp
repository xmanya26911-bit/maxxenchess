#include "maxxen/engine_supervisor.hpp"

#include <algorithm>
#include <iostream>

namespace maxxen {

EngineSupervisor::EngineSupervisor(Config cfg)
    : cfg_(std::move(cfg)),
      primary_(cfg_.primary == "lc0" ? "lc0" : "stockfish"),
      sf_(std::make_unique<UciEngine>("stockfish")),
      lc0_(std::make_unique<UciEngine>("lc0")) {}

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
    bool sfOk = false, lcOk = false;
    std::string sfErr, lcErr;
    if (cfg_.stockfish.enabled) sfOk = startEngine(*sf_, cfg_.stockfish, sfErr);
    if (cfg_.lc0.enabled) lcOk = startEngine(*lc0_, cfg_.lc0, lcErr);
    initialized_ = true;
    if (!sfOk && !lcOk) {
        err = "no engines available: sf=" + sfErr + "; lc0=" + lcErr;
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
    if (!primOk && secOk) {
        logErr("primary unhealthy during isready; switching primary to " + sec->name());
        primary_ = sec->name();
        return true;
    }
    if (!primOk && !secOk) {
        err = "both engines unhealthy: " + primErr + " | " + secErr;
        return false;
    }
    return true;
}

bool EngineSupervisor::ucinewgame(std::string& err) {
    if (!initialized_) {
        return initialize(err);
    }
    // Repair dead engines before forwarding ucinewgame.
    std::string e;
    if (cfg_.stockfish.enabled) ensureHealthy(*sf_, cfg_.stockfish, e);
    if (cfg_.lc0.enabled) ensureHealthy(*lc0_, cfg_.lc0, e);
    if (sf_->isHealthy()) sf_->ucinewgame(e);
    if (lc0_->isHealthy()) lc0_->ucinewgame(e);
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
        if (name == "lc0") {
            return ensureHealthy(*lc0_, cfg_.lc0, err);
        }
        return ensureHealthy(*sf_, cfg_.stockfish, err);
    }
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

SearchResult EngineSupervisor::search(const GoParams& params,
                                      const std::string& positionCmd,
                                      const std::atomic<bool>& stopRequested) {
    UciEngine* prim = (primary_ == "lc0") ? lc0_.get() : sf_.get();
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
    // Keep secondary synchronized for immediate fallback if it is healthy.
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
                return res;
            }
            logErr("primary " + prim->name() + " search failed: " + res.error);
        } else {
            logErr("primary " + prim->name() + " failed to start go");
        }
        // Clean up dead/hung primary; it will be restarted lazily on next move/isready.
        if (!prim->isHealthy()) {
            prim->shutdown();
        } else if (stopRequested.load()) {
            // If we bailed out due to stop, avoid killing a responsive engine unnecessarily.
        } else {
            prim->shutdown();
        }
    } else {
        logErr("primary " + prim->name() + " unavailable: " + err);
    }

    int fbMs = budget.fallback_movetime_ms;
    if (stopRequested.load()) fbMs = 50;

    // Fallback order: healthy secondary first, then restarted primary.
    if (sec && sec != prim) {
        auto r = tryFallback(sec, scfg, positionCmd, fbMs, stopRequested);
        if (r.ok) {
            logErr("used fallback engine " + r.engineName + " (" + std::to_string(fbMs) + "ms)");
            return r;
        }
        logErr("secondary fallback failed: " + r.error);
    }
    auto r2 = tryFallback(prim, pcfg, positionCmd, fbMs, stopRequested);
    if (r2.ok) {
        logErr("used restarted primary fallback " + r2.engineName);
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

void EngineSupervisor::sendStop() {
    if (sf_) sf_->sendStop();
    if (lc0_) lc0_->sendStop();
}

void EngineSupervisor::shutdown() {
    std::lock_guard<std::mutex> lk(stateMutex_);
    if (sf_) sf_->shutdown();
    if (lc0_) lc0_->shutdown();
    initialized_ = false;
}

}  // namespace maxxen
