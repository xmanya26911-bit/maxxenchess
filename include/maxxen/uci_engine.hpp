#pragma once

#include "maxxen/config.hpp"
#include "maxxen/process.hpp"

#include <atomic>
#include <map>
#include <memory>
#include <mutex>
#include <string>
#include <vector>

namespace maxxen {

struct UciOption {
    std::string name;
    std::string type;
    std::string defaultVal;
};

struct SearchResult {
    bool ok = false;
    std::string bestmove;
    std::string ponder;
    std::string infoLine;
    std::string engineName;
    std::string error;
    bool usedFallback = false;
};

class UciEngine {
public:
    explicit UciEngine(std::string name);
    ~UciEngine();
    UciEngine(const UciEngine&) = delete;
    UciEngine& operator=(const UciEngine&) = delete;

    bool start(const EngineConfig& cfg, const std::string& home, std::string& err);
    bool restart(const EngineConfig& cfg, const std::string& home, std::string& err);
    void shutdown();

    bool isHealthy() const;
    bool isEnabled() const { return cfg_.enabled; }
    const EngineConfig& config() const { return cfg_; }
    const std::string& name() const { return name_; }
    const std::string& idName() const { return idName_; }

    bool sendLine(const std::string& line);
    bool setOptionIfSupported(const std::string& name, const std::string& value);
    bool isready(int timeoutMs, std::string& err);
    bool ucinewgame(std::string& err);
    bool sendPosition(const std::string& positionCmd);
    bool startGo(const std::vector<std::string>& goArgs);
    SearchResult waitBestmove(int timeoutMs, const std::atomic<bool>& stopRequested);
    void sendStop();

private:
    bool handshakeAndConfigure(std::string& err);
    bool waitForToken(const std::string& token, int timeoutMs, std::string& err);

    std::string name_;
    EngineConfig cfg_;
    mutable std::mutex lifecycleMutex_;
    std::unique_ptr<Process> proc_;
    std::string idName_;
    std::map<std::string, UciOption> options_;
    std::string lastInfo_;
};

}  // namespace maxxen
