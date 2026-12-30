#include "maxxen/fusion.hpp"
#include "maxxen/ranker.hpp"
#include "maxxen/syzygy.hpp"

#include <chrono>
#include <cmath>
#include <filesystem>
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

    // 4b. Configurable SF-dominant phase weights and weight normalization.
    FusionConfig cfgsf = cfg;
    cfgsf.wSfOpening = 0.70;
    cfgsf.wLc0Opening = 0.30;
    FusionDecision dsfsf = fuseCandidates(startPos, sf, lc, cfgsf);
    require(dsfsf.ok && dsfsf.bestmove == "e2e4",
            "SF-dominant opening weights should pick e2e4, got " + dsfsf.bestmove);
    require(std::abs(dsfsf.weightSf - 0.70) < 1e-9 && std::abs(dsfsf.weightLc0 - 0.30) < 1e-9,
            "SF-dominant opening weights wrong");
    FusionConfig cfgnorm = cfg;
    cfgnorm.wSfOpening = 0.55;
    cfgnorm.wLc0Opening = 0.40;
    FusionDecision dnorm = fuseCandidates(startPos, sf, lc, cfgnorm);
    require(std::abs(dnorm.weightSf + dnorm.weightLc0 - 1.0) < 1e-9,
            "phase weights not normalized to 1.0");

    // 4c. Optional SF WDL scale alignment clears false eval_gap disagreement.
    SearchResult sfWdl = sf;
    sfWdl.candidates[0].hasWdl = true;
    sfWdl.candidates[0].wdlWin = 0.401;
    sfWdl.candidates[0].wdlDraw = 0.599;
    sfWdl.candidates[0].wdlLoss = 0.0;
    sfWdl.candidates[1].hasWdl = true;
    sfWdl.candidates[1].wdlWin = 0.30;
    sfWdl.candidates[1].wdlDraw = 0.65;
    sfWdl.candidates[1].wdlLoss = 0.05;
    SearchResult lcGap = lc;
    lcGap.candidates[0].wdlWin = 0.477;
    lcGap.candidates[0].wdlDraw = 0.44;
    lcGap.candidates[0].wdlLoss = 0.083;
    lcGap.candidates[1].wdlWin = 0.28;
    lcGap.candidates[1].wdlDraw = 0.56;
    lcGap.candidates[1].wdlLoss = 0.16;
    FusionDecision dgapOld = fuseCandidates(startPos, sfWdl, lcGap, cfg);
    require(dgapOld.disagreementReason.find("eval_gap") != std::string::npos,
            "expected eval_gap under cp-logistic SF vs WDL Lc0, got " + dgapOld.disagreementReason);
    FusionConfig cfgWdl = cfg;
    cfgWdl.useSfWdl = true;
    FusionDecision dgapNew = fuseCandidates(startPos, sfWdl, lcGap, cfgWdl);
    require(dgapNew.disagreementReason.find("eval_gap") == std::string::npos,
            "expected eval_gap cleared with SF WDL alignment, got " + dgapNew.disagreementReason);

    // 4d. Optional Lc0 cp+logistic scale clears false eval_gap vs SF cp.
    SearchResult sfCp90 = sf;
    sfCp90.candidates[0] = mkCand("e2e4", 1, true, 90);
    sfCp90.candidates[1] = mkCand("d2d4", 2, true, 80);
    SearchResult lcCp63 = lc;
    lcCp63.bestmove = "e2e4";
    EngineCandidate lc1c = mkCand("e2e4", 1, true, 63);
    lc1c.hasWdl = true;
    lc1c.wdlWin = 0.477;
    lc1c.wdlDraw = 0.44;
    lc1c.wdlLoss = 0.083;
    EngineCandidate lc2c = mkCand("d2d4", 2, true, 40);
    lc2c.hasWdl = true;
    lc2c.wdlWin = 0.324;
    lc2c.wdlDraw = 0.541;
    lc2c.wdlLoss = 0.135;
    lcCp63.candidates = {lc1c, lc2c};
    FusionDecision dcpOld = fuseCandidates(startPos, sfCp90, lcCp63, cfg);
    require(dcpOld.disagreement && dcpOld.disagreementReason.find("eval_gap") != std::string::npos,
            "expected eval_gap for SF cp90 vs Lc0 WDL 0.697, got " + dcpOld.disagreementReason);
    FusionConfig cfgLcCp = cfg;
    cfgLcCp.useLc0Cp = true;
    FusionDecision dcpNew = fuseCandidates(startPos, sfCp90, lcCp63, cfgLcCp);
    require(!dcpNew.disagreement,
            "expected eval_gap cleared with use_lc0_cp=true, got " + dcpNew.disagreementReason);

    // 4e. Configurable missing_penalty and relative missing-candidate clamp.
    SearchResult sfMiss;
    sfMiss.ok = true;
    sfMiss.bestmove = "e2e4";
    sfMiss.candidates = {
        mkCand("e2e4", 1, true, 90),
        mkCand("d2d4", 2, true, 80),
        mkCand("g1f3", 3, true, 32),
    };
    SearchResult lcMiss;
    lcMiss.ok = true;
    lcMiss.bestmove = "e2e4";
    EngineCandidate ml1 = mkCand("e2e4", 1, true, 63);
    ml1.hasWdl = true;
    ml1.wdlWin = 0.477;
    ml1.wdlDraw = 0.44;
    ml1.wdlLoss = 0.083;
    EngineCandidate ml2 = mkCand("d2d4", 2, true, 27);
    ml2.hasWdl = true;
    ml2.wdlWin = 0.324;
    ml2.wdlDraw = 0.541;
    ml2.wdlLoss = 0.135;
    EngineCandidate ml3 = mkCand("b1c3", 3, true, 13);
    ml3.hasWdl = true;
    ml3.wdlWin = 0.253;
    ml3.wdlDraw = 0.59;
    ml3.wdlLoss = 0.157;
    lcMiss.candidates = {ml1, ml2, ml3};
    auto findCand = [](const FusionDecision& d, const std::string& mv) -> const FusedCandidate* {
        for (const auto& c : d.merged) {
            if (c.move == mv) return &c;
        }
        return nullptr;
    };
    FusionDecision dmissBase = fuseCandidates(startPos, sfMiss, lcMiss, cfg);
    const FusedCandidate* g1Base = findCand(dmissBase, "g1f3");
    require(g1Base != nullptr && std::abs(g1Base->lc0Score - 0.617) < 1e-6,
            "expected flat missing Lc0 score 0.617 for g1f3");
    FusionConfig cfgMissClamp = cfg;
    cfgMissClamp.missingPenaltyClamp = true;
    FusionDecision dmissClamp = fuseCandidates(startPos, sfMiss, lcMiss, cfgMissClamp);
    const FusedCandidate* g1Clamp = findCand(dmissClamp, "g1f3");
    require(g1Clamp != nullptr && std::abs(g1Clamp->lc0Score - 0.548) < 1e-6,
            "expected clamped missing Lc0 score 0.548 for g1f3");
    FusionConfig cfgMissBig = cfg;
    cfgMissBig.missingPenalty = 0.20;
    FusionDecision dmissBig = fuseCandidates(startPos, sfMiss, lcMiss, cfgMissBig);
    const FusedCandidate* g1Big = findCand(dmissBig, "g1f3");
    require(g1Big != nullptr && std::abs(g1Big->lc0Score - 0.497) < 1e-6,
            "expected missing_penalty=0.20 score 0.497 for g1f3");

    // 4f. Opt-in SF MPV1 compat: T1 forcing-move tactical classification only.
    PositionFeatures capPos = extractPositionFeatures(
        "position fen rnbqkbnr/ppp1pppp/8/3p4/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2", err);
    require(err.empty(), "cap FEN parse error: " + err);
    SearchResult sfMpv1Forcing;
    sfMpv1Forcing.ok = true;
    sfMpv1Forcing.bestmove = "e4d5";
    sfMpv1Forcing.candidates = {mkCand("e4d5", 1, true, 50)};
    SearchResult lcMpv1Forcing;
    lcMpv1Forcing.ok = true;
    lcMpv1Forcing.bestmove = "e4d5";
    EngineCandidate lf1 = mkCand("e4d5", 1, true, 40);
    EngineCandidate lf2 = mkCand("g1f3", 2, true, 20);
    lcMpv1Forcing.candidates = {lf1, lf2};
    FusionDecision dForcingOff = fuseCandidates(capPos, sfMpv1Forcing, lcMpv1Forcing, cfg);
    require(dForcingOff.positionClass == "opening",
            "MPV1 forcing should not be tactical by default, got " + dForcingOff.positionClass);
    FusionConfig cfgMpv1 = cfg;
    cfgMpv1.sfMpv1Compat = true;
    FusionDecision dForcingOn = fuseCandidates(capPos, sfMpv1Forcing, lcMpv1Forcing, cfgMpv1);
    require(dForcingOn.positionClass == "tactical",
            "MPV1 forcing should be tactical with sf_mpv1_compat=true, got " + dForcingOn.positionClass);
    require(std::abs(dForcingOn.weightSf - 0.80) < 1e-9 && std::abs(dForcingOn.weightLc0 - 0.20) < 1e-9,
            "MPV1 tactical weights wrong");
    SearchResult sfMpv1Quiet;
    sfMpv1Quiet.ok = true;
    sfMpv1Quiet.bestmove = "g1f3";
    sfMpv1Quiet.candidates = {mkCand("g1f3", 1, true, 30)};
    SearchResult lcMpv1Quiet;
    lcMpv1Quiet.ok = true;
    lcMpv1Quiet.bestmove = "g1f3";
    lcMpv1Quiet.candidates = {mkCand("g1f3", 1, true, 25)};
    FusionDecision dQuietMpv1 = fuseCandidates(startPos, sfMpv1Quiet, lcMpv1Quiet, cfgMpv1);
    require(dQuietMpv1.positionClass == "opening",
            "MPV1 quiet move must stay opening with compat=true, got " + dQuietMpv1.positionClass);

    // 4g. Opt-in SF MPV1 trust penalty (sf_adv_cp >= threshold penalizes non-SF-top).
    PositionFeatures midPos = extractPositionFeatures(
        "position fen r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 9 10", err);
    require(err.empty(), "mid FEN parse error: " + err);
    SearchResult sfTrust;
    sfTrust.ok = true;
    sfTrust.bestmove = "a1a2";
    sfTrust.candidates = {mkCand("a1a2", 1, true, 200)};
    SearchResult lcTrust;
    lcTrust.ok = true;
    lcTrust.bestmove = "h1h2";
    EngineCandidate lt1 = mkCand("h1h2", 1, true, 20);
    EngineCandidate lt2 = mkCand("a1a2", 2, true, -100);
    lcTrust.candidates = {lt1, lt2};
    FusionDecision dTrustOff = fuseCandidates(midPos, sfTrust, lcTrust, cfg);
    require(dTrustOff.positionClass == "middlegame", "expected middlegame, got " + dTrustOff.positionClass);
    require(dTrustOff.bestmove == "h1h2",
            "expected Lc0 top h1h2 default override, got " + dTrustOff.bestmove);
    FusionConfig cfgTrust = cfg;
    cfgTrust.sfMpv1TrustPenalty = 0.10;
    cfgTrust.sfMpv1TrustCp = 100;
    FusionDecision dTrustOn = fuseCandidates(midPos, sfTrust, lcTrust, cfgTrust);
    require(dTrustOn.bestmove == "a1a2",
            "expected trust penalty to protect SF top a1a2, got " + dTrustOn.bestmove);
    const FusedCandidate* h1h2 = findCand(dTrustOn, "h1h2");
    require(h1h2 != nullptr && std::abs(h1h2->gatePenalty - 0.10) < 1e-9,
            "expected 0.10 trust gate penalty on h1h2");
    bool hasTrustFlag = false;
    if (h1h2) {
        for (const auto& fl : h1h2->tacticalFlags) {
            if (fl == "sf_mpv1_trust_penalty") hasTrustFlag = true;
        }
    }
    require(hasTrustFlag, "expected sf_mpv1_trust_penalty flag");
    FusionConfig cfgTrustHigh = cfgTrust;
    cfgTrustHigh.sfMpv1TrustCp = 250;  // sfAdvCp=180 < 250 -> no trust penalty
    FusionDecision dTrustHigh = fuseCandidates(midPos, sfTrust, lcTrust, cfgTrustHigh);
    require(dTrustHigh.bestmove == "h1h2",
            "expected no trust penalty when sfAdvCp < threshold, got " + dTrustHigh.bestmove);

    // 4h. Triumvirate (SF + Triumviratus + optional Lc0) fusion overload.
    {
        FusionConfig tcfg;
        tcfg.mode = "triumvirate";
        tcfg.wSfOpening = 0.50;
        tcfg.wTriOpening = 0.50;
        tcfg.wSfMiddlegame = 0.55;
        tcfg.wTriMiddlegame = 0.45;
        tcfg.wSfTactical = 0.70;
        tcfg.wTriTactical = 0.30;
        tcfg.wSfEndgame = 0.60;
        tcfg.wTriEndgame = 0.40;

        SearchResult sfT;
        sfT.ok = true;
        sfT.bestmove = "e2e4";
        sfT.candidates = {mkCand("e2e4", 1, true, 30), mkCand("d2d4", 2, true, 20)};
        SearchResult triT;
        triT.ok = true;
        triT.bestmove = "d2d4";
        triT.candidates = {mkCand("d2d4", 1, true, 40), mkCand("g1f3", 2, true, 10)};
        SearchResult lcOff;
        lcOff.ok = false;

        FusionDecision dt = fuseCandidates(startPos, sfT, lcOff, triT, tcfg);
        require(dt.ok && dt.triumvirateMode && dt.triAvailable, "triumvirate fusion failed");
        require(std::abs(dt.weightSf - 0.50) < 1e-9 && std::abs(dt.weightTri - 0.50) < 1e-9 && dt.weightLc0 == 0.0,
                "triumvirate opening weights wrong");
        // e2e4 (SF cp30=0.528, Tri missing=0.457): 0.492; d2d4 (SF cp20=0.518, Tri cp40=0.537): 0.527 + agreement bonus.
        require(dt.bestmove == "d2d4", "triumvirate opening expected d2d4, got " + dt.bestmove);
        require(dt.engineSource == "fusion-triumvirate", "triumvirate source wrong: " + dt.engineSource);
        require(dt.positionClass == "opening", "triumvirate opening class wrong: " + dt.positionClass);
        auto findTriCand = [](const FusionDecision& d, const std::string& mv) -> const FusedCandidate* {
            for (const auto& c : d.merged) {
                if (c.move == mv) return &c;
            }
            return nullptr;
        };
        const FusedCandidate* cE4 = findTriCand(dt, "e2e4");
        const FusedCandidate* cD4 = findTriCand(dt, "d2d4");
        require(cE4 && cE4->inSf && !cE4->inTri && cE4->triScore > 0.0, "e2e4 tri fields wrong");
        require(cD4 && cD4->inSf && cD4->inTri && cD4->inTri && cD4->triTop, "d2d4 should be in SF+Tri");
        require(std::abs(cE4->triScore - (expectedFromCp(40) - 0.08)) < 1e-6,
                "missing Tri penalty wrong: " + std::to_string(cE4->triScore));
        // Agreement bonus: d2d4 gets +0.01 on top of weighted expected score.
        double d4Weighted = 0.50 * expectedFromCp(20) + 0.50 * expectedFromCp(40);
        require(std::abs(cD4->baseScore - (d4Weighted + 0.01)) < 1e-6,
                "Tri agreement bonus wrong: " + std::to_string(cD4->baseScore));

        // Tri missing penalty override.
        FusionConfig tcfgPen = tcfg;
        tcfgPen.triMissingPenalty = 0.20;
        FusionDecision dtPen = fuseCandidates(startPos, sfT, lcOff, triT, tcfgPen);
        const FusedCandidate* cE4Pen = findTriCand(dtPen, "e2e4");
        require(cE4Pen && std::abs(cE4Pen->triScore - (expectedFromCp(40) - 0.20)) < 1e-6,
                "tri_missing_penalty override wrong");

        // Missing engine weights: Tri fails -> SF 1.0; SF fails -> Tri 1.0.
        SearchResult triFail;
        triFail.ok = false;
        FusionDecision dTriFail = fuseCandidates(startPos, sfT, lcOff, triFail, tcfg);
        require(dTriFail.ok && dTriFail.weightSf == 1.0 && dTriFail.weightTri == 0.0 &&
                    dTriFail.bestmove == "e2e4" && dTriFail.engineSource == "stockfish",
                "tri failed fallback wrong");
        SearchResult sfFail;
        sfFail.ok = false;
        FusionDecision dSfFail = fuseCandidates(startPos, sfFail, lcOff, triT, tcfg);
        require(dSfFail.ok && dSfFail.weightSf == 0.0 && dSfFail.weightTri == 1.0 &&
                    dSfFail.bestmove == "d2d4" && dSfFail.engineSource == "triumviratus",
                "sf failed fallback wrong");

        // Lc0 enabled: three-way normalization + consensus when all agree.
        FusionDecision d3 = fuseCandidates(startPos, sfT, lc, triT, tcfg);
        require(d3.ok && std::abs(d3.weightSf + d3.weightTri + d3.weightLc0 - 1.0) < 1e-9 &&
                    d3.weightSf > 0.0 && d3.weightTri > 0.0 && d3.weightLc0 > 0.0,
                "triumvirate three-way weights wrong");
        SearchResult triAgree = sfT;
        FusionDecision dCons = fuseCandidates(startPos, sfT, lcOff, triAgree, tcfg);
        require(dCons.bestmove == "e2e4" && dCons.engineSource == "fusion-consensus",
                "triumvirate consensus source wrong: " + dCons.engineSource);

        // Telemetry: triumvirate mode includes w_tri/tri; hybrid summary unchanged.
        const std::string tsum = fusionSummary(dt);
        require(tsum.find("w_tri=") != std::string::npos && tsum.find("tri=1") != std::string::npos &&
                    tsum.find("w_sf=") != std::string::npos && tsum.find("chosen=") != std::string::npos &&
                    tsum.find("merged=") != std::string::npos,
                "triumvirate telemetry missing fields: " + tsum);
        const std::string hsum = fusionSummary(d1);
        require(hsum.find("w_tri=") == std::string::npos && hsum.find(" tri=") == std::string::npos,
                "hybrid telemetry unexpectedly changed: " + hsum);

        // Opt-in use_tri_wdl: WDL 0.95 vs cp0 0.50 changes triScore.
        SearchResult sfZero;
        sfZero.ok = true;
        sfZero.bestmove = "e2e4";
        sfZero.candidates = {mkCand("e2e4", 1, true, 0)};
        SearchResult triWdl = triT;
        triWdl.candidates[0].hasCp = true;
        triWdl.candidates[0].cp = 0;
        triWdl.candidates[0].hasWdl = true;
        triWdl.candidates[0].wdlWin = 0.95;
        triWdl.candidates[0].wdlDraw = 0.0;
        triWdl.candidates[0].wdlLoss = 0.05;
        FusionConfig tWdl = tcfg;
        tWdl.useTriWdl = true;
        FusionDecision dWdlOff = fuseCandidates(startPos, sfZero, lcOff, triWdl, tcfg);
        FusionDecision dWdlOn = fuseCandidates(startPos, sfZero, lcOff, triWdl, tWdl);
        const FusedCandidate* wOff = findTriCand(dWdlOff, "d2d4");
        const FusedCandidate* wOn = findTriCand(dWdlOn, "d2d4");
        require(wOff && wOn && std::abs(wOff->triScore - 0.5) < 1e-9 &&
                    std::abs(wOn->triScore - 0.95) < 1e-9,
                "use_tri_wdl expected score wrong");

        // Tri mate gate: Tri top mate-in-1 protects mating move over SF top.
        SearchResult triMateM;
        triMateM.ok = true;
        triMateM.bestmove = "f7g7";
        triMateM.candidates = {mkCand("f7g7", 1, false, 0, true, 1), mkCand("f7b7", 2, true, 300)};
        SearchResult sfOther;
        sfOther.ok = true;
        sfOther.bestmove = "f7b7";
        sfOther.candidates = {mkCand("f7b7", 1, true, 100)};
        FusionDecision dMat = fuseCandidates(matePos, sfOther, lcOff, triMateM, tcfg);
        require(dMat.ok && dMat.positionClass == "tactical" && dMat.bestmove == "f7g7",
                "tri mate gate failed, got " + dMat.bestmove);
        require(std::abs(dMat.weightSf - 0.70) < 1e-9 && std::abs(dMat.weightTri - 0.30) < 1e-9,
                "tri tactical weights wrong");
        const FusedCandidate* f7b7 = findTriCand(dMat, "f7b7");
        bool sawTriMatePenalty = false;
        if (f7b7) {
            for (const auto& fl : f7b7->tacticalFlags) {
                if (fl == "tri_mate_penalty") sawTriMatePenalty = true;
            }
        }
        require(sawTriMatePenalty, "expected tri_mate_penalty flag on non-mating move");
    }

    std::cout << "FUSION_UNIT_TESTS_PASS" << std::endl;

    // 5. Level 3 ranker integration (if trained model file exists).
    RankerModel ranker;
    std::string rerr;
    if (ranker.load("D:/MAXXENCHESS/models/maxxen1.0.0.ranker", rerr)) {
        FusionConfig rc = cfg;
        rc.rankerEnabled = true;
        rc.rankerWeight = 0.35;
        rc.rankerConfidenceThreshold = 0.0;

        FusionDecision r1 = fuseCandidates(startPos, sf, lc, rc, &ranker);
        FusionDecision r2 = fuseCandidates(startPos, sf, lc, rc, &ranker);
        require(r1.ok && r1.rankerUsed && std::abs(r1.rankerWeight - 0.35) < 1e-9,
                "ranker should be active with threshold 0");
        require(r1.bestmove == r2.bestmove,
                "ranker fusion not deterministic");
        require(std::abs(r1.merged.front().fusedScore - r2.merged.front().fusedScore) < 1e-12,
                "ranker scores not deterministic");
        double probSum = 0.0;
        for (const auto& c : r1.merged) probSum += c.rankerProb;
        require(std::abs(probSum - 1.0) < 1e-6, "ranker softmax probs do not sum to 1");

        // Confidence fallback threshold above 1.0 must disable ranker and match no-ranker baseline.
        FusionConfig rh = rc;
        rh.rankerConfidenceThreshold = 2.0;
        FusionDecision rfall = fuseCandidates(startPos, sf, lc, rh, &ranker);
        require(!rfall.rankerUsed && rfall.rankerWeight == 0.0, "confidence fallback failed");
        require(rfall.bestmove == d1.bestmove, "fallback should match no-ranker move");

        // Safety gate still protects mate-in-1 even with ranker active.
        FusionDecision rmate = fuseCandidates(matePos, sfMate, lcTact, rc, &ranker);
        require(rmate.ok && rmate.bestmove == "f7g7", "ranker bypassed mate safety floor");

        // Triumvirate: old Lc0-trained ranker must NOT apply unless tri_ranker_compat=true.
        SearchResult triEmpty;
        triEmpty.ok = false;
        FusionConfig triRc = cfg;
        triRc.rankerEnabled = true;
        triRc.rankerWeight = 0.35;
        triRc.rankerConfidenceThreshold = 0.0;
        triRc.triRankerCompat = false;
        FusionDecision triNoR = fuseCandidates(startPos, sf, lc, triEmpty, triRc, &ranker);
        require(triNoR.ok && !triNoR.rankerUsed && triNoR.rankerWeight == 0.0,
                "tri ranker must be gated off by default");
        triRc.triRankerCompat = true;
        FusionDecision triWithR = fuseCandidates(startPos, sf, lc, triEmpty, triRc, &ranker);
        require(triWithR.ok && triWithR.rankerUsed && std::abs(triWithR.rankerWeight - 0.35) < 1e-9,
                "tri ranker opt-in compat failed");

        // Inference latency benchmark (< 2 ms per position target).
        const int iters = 2000;
        auto t0 = std::chrono::steady_clock::now();
        std::vector<double> latLogits;
        for (int i = 0; i < iters; ++i) {
            ranker.scoreCandidates(startPos, "opening", r1.merged, latLogits);
        }
        auto t1 = std::chrono::steady_clock::now();
        double avgMs = std::chrono::duration<double, std::milli>(t1 - t0).count() / iters;
        require(avgMs < 2.0, "ranker inference latency exceeds 2ms: " + std::to_string(avgMs));
        std::cout << "RANKER_UNIT_TESTS_PASS latency_ms=" << avgMs
                  << " version=" << ranker.version() << std::endl;
    } else {
        std::cout << "RANKER_UNIT_TESTS_SKIP: " << rerr << std::endl;
    }

    // 6. Syzygy 5-piece probing via Fathom (if tablebase directory exists).
    if (std::filesystem::is_directory("D:/MAXXENCHESS/bench/syzygy")) {
        SyzygyTablebase tb;
        require(tb.init("D:/MAXXENCHESS/bench/syzygy"), "syzygy tb_init failed");
        require(tb.active() && tb.maxPieces() >= 5, "syzygy max pieces < 5");
        chess::Board krk("8/8/8/8/4k3/8/8/4K2R w - - 0 1");
        int wdl = 0;
        require(tb.probeWdl(krk, wdl) && wdl == 2, "KRvK expected WDL +2, got " + std::to_string(wdl));
        chess::Board kvk("8/8/8/8/4k3/8/8/4K3 w - - 0 1");
        require(tb.probeWdl(kvk, wdl) && wdl == 0, "KvK expected WDL 0, got " + std::to_string(wdl));
        chess::Move h1h8 = chess::uci::uciToMove(krk, "h1h8");
        int wdlMover = 0, dtzMover = 0;
        require(tb.probeAfterMove(krk, h1h8, wdlMover, &dtzMover),
                "probeAfterMove h1h8 failed");
        require(wdlMover == 2 && dtzMover == 28,
                "KRvK h1h8 expected wdl=2 dtz=28, got wdl=" + std::to_string(wdlMover) +
                    " dtz=" + std::to_string(dtzMover));

        // Fusion must route <=5-piece endgames through exact Syzygy WDL.
        PositionFeatures kqkPos = extractPositionFeatures(
            "position fen 8/8/8/8/4k3/8/8/3QK3 w - - 0 1", err);
        require(err.empty(), "KQK FEN parse error: " + err);
        SearchResult sfKqk;
        sfKqk.ok = true;
        sfKqk.bestmove = "d1d5";  // blunders queen -> draw
        sfKqk.candidates = {mkCand("d1d5", 1, true, 200), mkCand("e1f2", 2, true, -50)};
        SearchResult lcKqk;
        lcKqk.ok = true;
        lcKqk.bestmove = "d1d5";
        lcKqk.candidates = {mkCand("d1d5", 1, true, 200)};
        FusionDecision dsyz = fuseCandidates(kqkPos, sfKqk, lcKqk, cfg, nullptr, &tb);
        require(dsyz.ok && dsyz.syzygyUsed, "syzygy routing did not activate");
        require(dsyz.bestmove == "e1f2",
                "syzygy routing should pick winning e1f2 over drawing d1d5, got " + dsyz.bestmove);
        bool sawSyzWdl = false;
        for (const auto& c : dsyz.merged) {
            if (c.move == "d1d5" && c.syzHas && c.syzWdl == 0) sawSyzWdl = true;
        }
        require(sawSyzWdl, "d1d5 should be marked Syzygy draw");

        // Triumvirate mode uses the same exact Syzygy root override.
        SearchResult triKqk;
        triKqk.ok = true;
        triKqk.bestmove = "d1d5";
        triKqk.candidates = {mkCand("d1d5", 1, true, 200)};
        FusionConfig tcfgSyz = cfg;
        tcfgSyz.mode = "triumvirate";
        FusionDecision dsyzTri = fuseCandidates(kqkPos, sfKqk, lcKqk, triKqk, tcfgSyz, nullptr, &tb);
        require(dsyzTri.ok && dsyzTri.syzygyUsed, "tri syzygy routing not active");
        require(dsyzTri.bestmove == "e1f2", "tri syzygy should pick e1f2, got " + dsyzTri.bestmove);
        require(dsyzTri.triAvailable &&
                    std::abs(dsyzTri.weightSf + dsyzTri.weightTri + dsyzTri.weightLc0 - 1.0) < 1e-9,
                "tri syzygy weights wrong");
        std::cout << "SYZYGY_UNIT_TESTS_PASS" << std::endl;
    } else {
        std::cout << "SYZYGY_UNIT_TESTS_SKIP: bench/syzygy missing" << std::endl;
    }
    return 0;
}
