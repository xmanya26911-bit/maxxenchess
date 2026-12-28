#pragma once

#include "maxxen/config.hpp"
#include "maxxen/time_manager.hpp"
#include "maxxen/uci_engine.hpp"

#include <atomic>
#include <memory>
#include <mutex>
#include <string>

namespace maxxen {

// Level 1 supervisor: owns independently configurable SF19 and Lc0 engines,
// handles startup/health/crash fallback, and executes searches with time management.
class EngineSupervisor {
public:
    explicit EngineSupervisor(Config cfg);
    ~EngineSupervisor();

    bool initialize(std::string& err);
    bool isInitialized() const { return initialized_; }
    bool isready(std::string& err);
    bool ucinewgame(std::string& err);
    bool setPrimary(const std::string& name, std::string& err);

    SearchResult search(const GoParams& params,
                        const std::string& positionCmd,
                        const std::atomic<bool>& stopRequested);

    void sendStop();
    void shutdown();

    const Config& config() const { return cfg_; }
    std::string primaryName() const { return primary_; }

private:
    bool startEngine(UciEngine& eng, const EngineConfig& ecfg, std::string& err);
    bool ensureHealthy(UciEngine& eng, const EngineConfig& ecfg, std::string& err);
    SearchResult tryFallback(UciEngine* eng,
                             const EngineConfig& ecfg,
                             const std::string& positionCmd,
                             int fallbackMs,
                             const std::atomic<bool>& stopRequested);
    static bool validMove(const std::string& m);
    static void logErr(const std::string& msg);

    Config cfg_;
    std::string primary_;
    std::unique_ptr<UciEngine> sf_;
    std::unique_ptr<UciEngine> lc0_;
    bool initialized_ = false;
    mutable std::mutex stateMutex_;
};

}  // namespace maxxen
