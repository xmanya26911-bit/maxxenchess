#pragma once

#include "maxxen/config.hpp"
#include "maxxen/fusion.hpp"
#include "maxxen/logger.hpp"
#include "maxxen/ranker.hpp"
#include "maxxen/syzygy.hpp"
#include "maxxen/time_manager.hpp"
#include "maxxen/uci_engine.hpp"

#include <atomic>
#include <cstdint>
#include <memory>
#include <mutex>
#include <string>

namespace maxxen {

// Level 1 + Level 2 supervisor: owns independently configurable SF19 and Lc0
// engines, runs single-engine or parallel hybrid fusion searches, handles crash
// fallback/restart, and logs CandidateRecord v1 disagreement records.
class EngineSupervisor {
public:
    EngineSupervisor(Config cfg, int processPid);
    ~EngineSupervisor();

    bool initialize(std::string& err);
    bool isInitialized() const { return initialized_; }
    bool isready(std::string& err);
    bool ucinewgame(std::string& err);
    bool setPrimary(const std::string& name, std::string& err);
    bool setFusionMode(const std::string& mode, std::string& err);

    SearchResult search(const GoParams& params,
                        const std::string& positionCmd,
                        const std::string& gameId,
                        int moveIndex,
                        const std::atomic<bool>& stopRequested);

    void sendStop();
    void shutdown();

    const Config& config() const { return cfg_; }
    std::string primaryName() const { return primary_; }
    std::string fusionMode() const { return cfg_.fusion.mode; }
    std::string loggerPath() const { return logger_.path(); }
    uint64_t loggedRecords() const { return logger_.recordCount(); }

private:
    bool startEngine(UciEngine& eng, const EngineConfig& ecfg, std::string& err);
    bool ensureHealthy(UciEngine& eng, const EngineConfig& ecfg, std::string& err);
    SearchResult searchSinglePrimary(const std::string& targetPrimary,
                                     const GoParams& params,
                                     const std::string& positionCmd,
                                     const std::atomic<bool>& stopRequested);
    SearchResult searchHybrid(const GoParams& params,
                              const std::string& positionCmd,
                              const std::string& gameId,
                              int moveIndex,
                              const std::atomic<bool>& stopRequested);
    SearchResult searchTriumvirate(const GoParams& params,
                                   const std::string& positionCmd,
                                   const std::string& gameId,
                                   int moveIndex,
                                   const std::atomic<bool>& stopRequested);
    SearchResult tryFallback(UciEngine* eng,
                             const EngineConfig& ecfg,
                             const std::string& positionCmd,
                             int fallbackMs,
                             const std::atomic<bool>& stopRequested);
    bool ensureLoggerOpen();
    static bool validMove(const std::string& m);
    static void logErr(const std::string& msg);

    Config cfg_;
    int pid_ = 0;
    std::string primary_;
    std::unique_ptr<UciEngine> sf_;
    std::unique_ptr<UciEngine> lc0_;
    std::unique_ptr<UciEngine> tri_;
    DisagreementLogger logger_;
    RankerModel rankerModel_;
    bool rankerLoaded_ = false;
    SyzygyTablebase syzygy_;
    bool syzygyLoaded_ = false;
    std::string engineLockHash_;
    bool initialized_ = false;
    mutable std::mutex stateMutex_;
};

}  // namespace maxxen
