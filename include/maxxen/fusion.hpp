#pragma once

#include "chess.hpp"
#include "maxxen/engine_types.hpp"

#include <string>
#include <vector>

namespace maxxen {

struct FusionConfig {
    std::string mode = "hybrid";  // hybrid | stockfish_only | lc0_only | triumvirate | single
    int disagreementEvalGapCp = 80;
    bool consensusEarlyStop = false;
    bool useSfWdl = false;        // optional SF WDL scale alignment (default false preserves M4/GPU v4)
    bool useLc0Cp = false;        // optional Lc0 cp+logistic instead of Lc0 WDL (default false)
    bool useTriWdl = false;       // optional Triumviratus WDL expected score (default false = cp logistic)
    double missingPenalty = 0.08; // probability penalty for candidate absent from an engine
    bool missingPenaltyClamp = false;  // cap missing-engine score at engine's last ranked score
    bool sfMpv1Compat = false;    // opt-in SF MPV1 forcing-move tactical classification (T1 only)
    double sfMpv1TrustPenalty = 0.0;  // opt-in extra gate penalty on non-SF-top moves when SF MPV1
    int sfMpv1TrustCp = 100;      // SF advantage (cp) threshold to trigger sfMpv1TrustPenalty
    int tacticalMarginCp = 90;
    int tacticalFloorCp = 300;

    double wSfOpening = 0.50;
    double wLc0Opening = 0.50;
    double wSfMiddlegame = 0.40;
    double wLc0Middlegame = 0.60;
    double wSfTactical = 0.80;
    double wLc0Tactical = 0.20;
    double wSfEndgame = 0.70;
    double wLc0Endgame = 0.30;

    // Triumvirate (SF + Triumviratus + optional Lc0) phase weights & knobs.
    // Defaults do not affect hybrid/single/lc0_only fusion behavior.
    double wTriOpening = 0.50;
    double wTriMiddlegame = 0.50;
    double wTriTactical = 0.35;
    double wTriEndgame = 0.45;
    double triMissingPenalty = -1.0;  // <0 = reuse missingPenalty
    double triAgreementBonus = 0.01;
    bool triRankerCompat = false;     // opt-in old Lc0-trained ranker in triumvirate mode

    bool rankerEnabled = false;
    std::string rankerModelPath;
    double rankerWeight = 0.25;
    double rankerConfidenceThreshold = 0.25;

    std::string stageDir = "stage";
    bool logDisagreements = true;
    bool logAll = false;
    std::string gameIdPrefix = "maxxen";
};

struct PositionFeatures {
    std::string fen;
    int ply = 0;
    int fullmove = 1;
    bool whiteToMove = true;
    int totalPieces = 32;
    int nonPawnMaterial = 62;  // 3*(N+B) + 5*R + 9*Q both sides
    bool inCheck = false;
    chess::Board board;
};

struct FusedCandidate {
    std::string move;
    bool inSf = false;
    bool inLc0 = false;
    bool sfTop = false;
    bool lc0Top = false;

    int sfRank = 0;
    bool sfHasCp = false;
    int sfCp = 0;
    bool sfHasMate = false;
    int sfMate = 0;
    int sfDepth = 0;
    int64_t sfNodes = 0;
    bool sfHasWdl = false;
    double sfWdl[3] = {0.0, 0.0, 0.0};
    std::vector<std::string> sfPv;

    int lc0Rank = 0;
    bool lc0HasCp = false;
    int lc0Cp = 0;
    bool lc0HasMate = false;
    int lc0Mate = 0;
    int lc0Depth = 0;
    int64_t lc0Visits = 0;
    bool lc0HasWdl = false;
    double lc0Wdl[3] = {0.0, 0.0, 0.0};
    std::vector<std::string> lc0Pv;

    double sfScore = 0.5;
    double lc0Score = 0.5;
    double lc0Q = 0.5;

    // Triumviratus (third engine) candidate fields; additive, default unset.
    bool inTri = false;
    bool triTop = false;
    int triRank = 0;
    bool triHasCp = false;
    int triCp = 0;
    bool triHasMate = false;
    int triMate = 0;
    int triDepth = 0;
    int64_t triNodes = 0;
    bool triHasWdl = false;
    double triWdl[3] = {0.0, 0.0, 0.0};
    std::vector<std::string> triPv;
    double triScore = 0.5;

    bool syzHas = false;
    int syzWdl = 0;   // mover POV: -2..+2
    int syzDtz = 0;   // mover POV DTZ
    double syzygyScore = 0.5;
    double fusedScore = 0.0;
    double baseScore = 0.0;
    double gatePenalty = 0.0;
    double rankerLogit = 0.0;
    double rankerProb = 0.0;
    bool rankerUsed = false;
    std::vector<std::string> tacticalFlags;
};

struct FusionDecision {
    bool ok = false;
    std::string bestmove;
    std::string ponder;
    std::string engineSource;
    std::string positionClass;
    bool disagreement = false;
    std::string disagreementReason;
    double weightSf = 0.5;
    double weightLc0 = 0.5;
    double weightTri = 0.0;
    bool triAvailable = false;
    bool triumvirateMode = false;
    double rankerWeight = 0.0;
    bool rankerUsed = false;
    bool syzygyUsed = false;
    PositionFeatures pos;
    std::vector<FusedCandidate> merged;
};

class RankerModel;
class SyzygyTablebase;

double expectedFromCp(int cp);
double cpFromExpected(double expScore);
std::string normalizeMoveToken(const std::string& move);

PositionFeatures extractPositionFeatures(const std::string& positionCmd, std::string& err);
FusionDecision fuseCandidates(const PositionFeatures& pos,
                              const SearchResult& sf,
                              const SearchResult& lc0,
                              const FusionConfig& cfg,
                              const RankerModel* ranker = nullptr,
                              const SyzygyTablebase* syzygy = nullptr);

// Triumvirate overload: SF + Triumviratus (+ optional Lc0 when lc0.ok).
FusionDecision fuseCandidates(const PositionFeatures& pos,
                              const SearchResult& sf,
                              const SearchResult& lc0,
                              const SearchResult& tri,
                              const FusionConfig& cfg,
                              const RankerModel* ranker = nullptr,
                              const SyzygyTablebase* syzygy = nullptr);
std::string fusionSummary(const FusionDecision& dec);

}  // namespace maxxen
