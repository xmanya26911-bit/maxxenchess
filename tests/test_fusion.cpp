#include "maxxen/fusion.hpp"

#include <cmath>
#include <iostream>
#include <string>

using namespace maxxen;

namespace {

void require(bool cond, const std::string& msg) {
    if (!cond) {
        std::cerr << "FAIL: " << msg << std::endl;
        std::exit(1);
    }
}

EngineCandidate mkCand(const std::string& move, int rank, bool hasCp, int cp,
                       bool hasMate = false, int mate = 0) {
    EngineCandidate c;
    c.move = move;
    c.rank = rank;
    c.depth = 12;
    c.hasCp = hasCp;
    c.cp = cp;
    c.hasMate = hasMate;
    c.mate = mate;
    c.nodes = 1000 / rank;
    c.pv = {move, "e7e5"};
    return c;
}

}  // namespace

int main() {
    std::string err;
    PositionFeatures startPos = extractPositionFeatures("position startpos", err);
    require(err.empty(), "startpos parse error: " + err);
    require(startPos.ply == 0 && startPos.fullmove == 1, "startpos ply/fullmove wrong");
    require(startPos.totalPieces == 32 && startPos.nonPawnMaterial == 62, "startpos material wrong");
    require(startPos.whiteToMove, "startpos should be white to move");

    FusionConfig cfg;

    // 1. Opening disagreement + deterministic fusion.
    SearchResult sf;
    sf.ok = true;
    sf.bestmove = "e2e4";
    sf.candidates = {
        mkCand("e2e4", 1, true, 30),
        mkCand("d2d4", 2, true, 20),
        mkCand("g1f3", 3, true, 15),
    };

    SearchResult lc;
    lc.ok = true;
    lc.bestmove = "d2d4";
    EngineCandidate l1 = mkCand("d2d4", 1, true, 25);
    l1.hasWdl = true;
    l1.wdlWin = 0.30;
    l1.wdlDraw = 0.55;
    l1.wdlLoss = 0.15;
    l1.nodes = 120;
    EngineCandidate l2 = mkCand("e2e4", 2, true, 18);
    l2.hasWdl = true;
    l2.wdlWin = 0.28;
    l2.wdlDraw = 0.56;
    l2.wdlLoss = 0.16;
    l2.nodes = 90;
    lc.candidates = {l1, l2};

    FusionDecision d1 = fuseCandidates(startPos, sf, lc, cfg);
    FusionDecision d2 = fuseCandidates(startPos, sf, lc, cfg);
    require(d1.ok && d2.ok, "fusion failed on startpos");
    // Lc0 WDL gives d2d4 0.575 vs e2e4 0.56, outweighing SF's +10cp edge on e2e4.
    require(d1.bestmove == "d2d4", "expected d2d4 from weighted fusion, got " + d1.bestmove);
    require(d1.bestmove == d2.bestmove && std::abs(d1.merged.front().fusedScore - d2.merged.front().fusedScore) < 1e-12,
            "fusion not deterministic");
    require(d1.disagreement && d1.disagreementReason.find("move_mismatch") != std::string::npos,
            "disagreement not detected");
    require(d1.positionClass == "opening", "expected opening class, got " + d1.positionClass);
    require(std::abs(d1.weightSf - 0.50) < 1e-9 && std::abs(d1.weightLc0 - 0.50) < 1e-9,
            "opening weights wrong");
    require(d1.merged.size() >= 3, "expected merged candidates");

    // 2. Tactical routing + mate safety floor.
    PositionFeatures matePos = extractPositionFeatures("position fen 7k/5Q2/6K1/8/8/8/8/8 w - - 0 1", err);
    require(err.empty(), "mate FEN parse error: " + err);
    SearchResult sfMate;
    sfMate.ok = true;
    sfMate.bestmove = "f7g7";
    EngineCandidate m1 = mkCand("f7g7", 1, false, 0, true, 1);
    EngineCandidate m2 = mkCand("f7b7", 2, true, 300);
    sfMate.candidates = {m1, m2};
    SearchResult lcTact = lc;
    lcTact.bestmove = "f7b7";
    EngineCandidate t1 = mkCand("f7b7", 1, true, 100);
    lcTact.candidates = {t1};

    FusionDecision dm = fuseCandidates(matePos, sfMate, lcTact, cfg);
    require(dm.ok, "tactical fusion failed");
    require(dm.positionClass == "tactical", "expected tactical class, got " + dm.positionClass);
    require(std::abs(dm.weightSf - 0.80) < 1e-9 && std::abs(dm.weightLc0 - 0.20) < 1e-9,
            "tactical weights wrong");
    require(dm.bestmove == "f7g7", "mate safety floor failed, got " + dm.bestmove);
    bool hasPenalty = false;
    for (const auto& c : dm.merged) {
        for (const auto& fl : c.tacticalFlags) {
            if (fl == "sf_mate_penalty") hasPenalty = true;
        }
    }
    require(hasPenalty, "expected sf_mate_penalty flag on non-mating move");

    // 3. Endgame classification + weights.
    PositionFeatures endPos = extractPositionFeatures("position fen 4k3/8/8/8/8/8/8/4K2R w K - 0 20", err);
    require(err.empty(), "endgame FEN parse error: " + err);
    SearchResult sfEnd;
    sfEnd.ok = true;
    sfEnd.bestmove = "h1h3";
    sfEnd.candidates = {mkCand("h1h3", 1, true, 450), mkCand("h1h4", 2, true, 420)};
    SearchResult lcEnd = lc;
    lcEnd.bestmove = "h1h3";
    lcEnd.candidates = {mkCand("h1h3", 1, true, 450)};
    FusionDecision de = fuseCandidates(endPos, sfEnd, lcEnd, cfg);
    require(de.positionClass == "endgame", "expected endgame class, got " + de.positionClass);
    require(std::abs(de.weightSf - 0.70) < 1e-9 && std::abs(de.weightLc0 - 0.30) < 1e-9,
            "endgame weights wrong");
    require(de.bestmove == "h1h3", "endgame pick wrong");

    // 4. Missing engine handling.
    SearchResult lcFail;
    lcFail.ok = false;
    FusionDecision df = fuseCandidates(startPos, sf, lcFail, cfg);
    require(df.ok && df.weightSf == 1.0 && df.weightLc0 == 0.0, "missing lc0 weights wrong");
    require(df.bestmove == "e2e4", "missing lc0 fallback should pick SF best");

    std::cout << "FUSION_UNIT_TESTS_PASS" << std::endl;
    return 0;
}
