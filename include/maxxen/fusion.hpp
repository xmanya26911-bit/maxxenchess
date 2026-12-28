#pragma once

#include "chess.hpp"
#include "maxxen/engine_types.hpp"

#include <string>
#include <vector>

namespace maxxen {

struct FusionConfig {
    std::string mode = "hybrid";  // hybrid | stockfish_only | lc0_only
    int disagreementEvalGapCp = 80;
    bool consensusEarlyStop = false;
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
    double fusedScore = 0.0;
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
    PositionFeatures pos;
    std::vector<FusedCandidate> merged;
};

double expectedFromCp(int cp);
double cpFromExpected(double expScore);
std::string normalizeMoveToken(const std::string& move);

PositionFeatures extractPositionFeatures(const std::string& positionCmd, std::string& err);
FusionDecision fuseCandidates(const PositionFeatures& pos,
                              const SearchResult& sf,
                              const SearchResult& lc0,
                              const FusionConfig& cfg);
std::string fusionSummary(const FusionDecision& dec);

}  // namespace maxxen
