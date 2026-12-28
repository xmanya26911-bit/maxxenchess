#pragma once

#include <cstdint>
#include <string>
#include <vector>

namespace maxxen {

struct EngineCandidate {
    std::string move;  // UCI move (usually pv[0])
    int rank = 1;      // MultiPV index (1 = best)
    int depth = 0;
    int seldepth = 0;
    bool hasCp = false;
    int cp = 0;        // side-to-move POV centipawns
    bool hasMate = false;
    int mate = 0;      // side-to-move POV mate distance (positive = side to move mates)
    int64_t nodes = 0; // SF nodes or Lc0 visits
    bool hasWdl = false;
    double wdlWin = 0.0, wdlDraw = 0.0, wdlLoss = 0.0;  // normalized 0..1
    std::vector<std::string> pv;
};

struct SearchResult {
    bool ok = false;
    std::string bestmove;
    std::string ponder;
    std::string infoLine;
    std::string engineName;
    std::string error;
    bool usedFallback = false;
    int64_t elapsedMs = 0;
    std::vector<EngineCandidate> candidates;
    std::string telemetry;
    std::string positionClass;
    bool disagreement = false;
};

}  // namespace maxxen
