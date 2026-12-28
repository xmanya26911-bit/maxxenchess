#pragma once

#include "chess.hpp"

#include <string>

namespace maxxen {

// Thin wrapper over Fathom Syzygy tablebase probing (3-5 piece WDL/DTZ).
class SyzygyTablebase {
public:
    SyzygyTablebase() = default;
    ~SyzygyTablebase();

    SyzygyTablebase(const SyzygyTablebase&) = delete;
    SyzygyTablebase& operator=(const SyzygyTablebase&) = delete;

    bool init(const std::string& path);
    void free();
    bool active() const { return active_; }
    unsigned maxPieces() const { return maxPieces_; }
    const std::string& path() const { return path_; }

    // Probe board directly. wdlStm is from side-to-move POV in [-2, +2]:
    // -2 loss, -1 blessed loss, 0 draw, +1 cursed win, +2 win.
    bool probeWdl(const chess::Board& board, int& wdlStm) const;

    // Probe after playing move from board. Returns WDL/DTZ from mover POV.
    bool probeAfterMove(const chess::Board& board,
                        const chess::Move& move,
                        int& wdlMover,
                        int* dtzMover = nullptr) const;

private:
    bool active_ = false;
    unsigned maxPieces_ = 0;
    std::string path_;
};

}  // namespace maxxen
