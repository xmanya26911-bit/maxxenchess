#pragma once

#include "maxxen/fusion.hpp"

#include <cstdint>
#include <fstream>
#include <mutex>
#include <string>

namespace maxxen {

// Appends CandidateRecord v1 JSONL records to a per-process stage file.
class DisagreementLogger {
public:
    DisagreementLogger() = default;
    ~DisagreementLogger();
    DisagreementLogger(const DisagreementLogger&) = delete;
    DisagreementLogger& operator=(const DisagreementLogger&) = delete;

    bool open(const std::string& logPath, const std::string& engineLockHash, std::string& err);
    bool isOpen() const { return out_.is_open(); }
    const std::string& path() const { return path_; }
    uint64_t recordCount() const { return recordCount_; }

    bool logDecision(const FusionDecision& dec,
                     const std::string& gameId,
                     int recordIndex,
                     int timeBudgetMs);

    void close();

    static std::string sha256FileHex(const std::string& path);

private:
    std::string path_;
    std::string engineLockHash_;
    std::ofstream out_;
    std::mutex mutex_;
    uint64_t recordCount_ = 0;
};

}  // namespace maxxen
