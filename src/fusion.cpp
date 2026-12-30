#include "maxxen/fusion.hpp"
#include "maxxen/ranker.hpp"
#include "maxxen/syzygy.hpp"

#include <algorithm>
#include <cctype>
#include <cmath>
#include <map>
#include <sstream>
#include <stdexcept>

namespace maxxen {

namespace {

constexpr double kLogisticK = 0.00368208;

std::vector<std::string> splitSpaces(const std::string& s) {
    std::istringstream iss(s);
    std::vector<std::string> out;
    std::string tok;
    while (iss >> tok) out.push_back(tok);
    return out;
}

bool validMove(const std::string& m) {
    return !m.empty() && m != "0000" && m != "(none)";
}

double clamp01(double v) {
    return std::max(0.0, std::min(1.0, v));
}

double expectedFromSfFields(bool hasMate, int mate, bool hasCp, int cp,
                            bool useWdl = false, bool hasWdl = false,
                            double wdlWin = 0.0, double wdlDraw = 0.0) {
    if (hasMate) {
        if (mate > 0) return 1.0;
        if (mate < 0) return 0.0;
        return 0.5;
    }
    if (useWdl && hasWdl) return clamp01(wdlWin + 0.5 * wdlDraw);
    if (hasCp) return expectedFromCp(cp);
    return 0.5;
}

double expectedFromLc0Fields(const FusedCandidate& f, bool useLc0Cp = false) {
    if (f.lc0HasMate) {
        if (f.lc0Mate > 0) return 1.0;
        if (f.lc0Mate < 0) return 0.0;
        return 0.5;
    }
    if (useLc0Cp && f.lc0HasCp) return expectedFromCp(f.lc0Cp);
    if (f.lc0HasWdl) return clamp01(f.lc0Wdl[0] + 0.5 * f.lc0Wdl[1]);
    if (f.lc0HasCp) return expectedFromCp(f.lc0Cp);
    return 0.5;
}

void addUniqueFlag(std::vector<std::string>& flags, const std::string& f) {
    if (std::find(flags.begin(), flags.end(), f) == flags.end()) flags.push_back(f);
}

std::vector<std::string> analyzeMoveFlags(const chess::Board& board, const std::string& moveStr) {
    std::vector<std::string> flags;
    if (!validMove(moveStr)) return flags;
    try {
        chess::Move m = chess::uci::uciToMove(board, moveStr);
        if (m == chess::Move::NO_MOVE || !board.isLegal(m)) return flags;
        if (board.isCapture(m)) flags.push_back("capture");
        if (m.typeOf() == chess::Move::PROMOTION) flags.push_back("promotion");
        if (m.typeOf() == chess::Move::CASTLING) flags.push_back("castle");
        if (m.typeOf() == chess::Move::ENPASSANT) flags.push_back("enpassant");
        chess::Board after = board;
        after.makeMove(m);
        if (after.inCheck()) flags.push_back("check");
    } catch (...) {
        // Illegal or unparsable move token: no flags.
    }
    return flags;
}

}  // namespace

double expectedFromCp(int cp) {
    double v = 1.0 / (1.0 + std::exp(-kLogisticK * static_cast<double>(cp)));
    return clamp01(v);
}

double cpFromExpected(double expScore) {
    double e = std::max(0.0005, std::min(0.9995, expScore));
    double cp = std::log(e / (1.0 - e)) / kLogisticK;
    return std::max(-3000.0, std::min(3000.0, cp));
}

std::string normalizeMoveToken(const std::string& move) {
    std::string out;
    out.reserve(move.size());
    for (char c : move) {
        if (c == ' ' || c == '\t' || c == '\r' || c == '\n') continue;
        out.push_back(static_cast<char>(std::tolower(static_cast<unsigned char>(c))));
    }
    return out;
}

PositionFeatures extractPositionFeatures(const std::string& positionCmd, std::string& err) {
    PositionFeatures pos;
    auto tokens = splitSpaces(positionCmd);
    if (tokens.size() < 2 || tokens[0] != "position") {
        err = "invalid position command";
        return pos;
    }

    size_t moveStart = tokens.size();
    if (tokens[1] == "startpos") {
        pos.board = chess::Board();
        for (size_t i = 2; i < tokens.size(); ++i) {
            if (tokens[i] == "moves") {
                moveStart = i + 1;
                break;
            }
        }
    } else if (tokens[1] == "fen") {
        std::vector<std::string> fenParts;
        size_t i = 2;
        for (; i < tokens.size() && tokens[i] != "moves"; ++i) {
            fenParts.push_back(tokens[i]);
        }
        if (i < tokens.size() && tokens[i] == "moves") moveStart = i + 1;
        if (fenParts.size() < 4) {
            err = "incomplete FEN in position command";
            return pos;
        }
        while (fenParts.size() < 6) {
            fenParts.push_back(fenParts.size() == 4 ? "0" : "1");
        }
        std::string fen;
        for (size_t k = 0; k < fenParts.size(); ++k) {
            if (k) fen.push_back(' ');
            fen += fenParts[k];
        }
        try {
            pos.board = chess::Board(fen);
        } catch (const std::exception& e) {
            err = std::string("FEN parse failed: ") + e.what();
            return pos;
        }
    } else {
        err = "unsupported position form";
        return pos;
    }

    for (size_t i = moveStart; i < tokens.size(); ++i) {
        try {
            chess::Move m = chess::uci::uciToMove(pos.board, tokens[i]);
            if (m == chess::Move::NO_MOVE || !pos.board.isLegal(m)) {
                err = "illegal move token in position: " + tokens[i];
                break;
            }
            pos.board.makeMove(m);
        } catch (const std::exception& e) {
            err = std::string("move apply failed (") + tokens[i] + "): " + e.what();
            break;
        }
    }

    pos.fen = pos.board.getFen(true);
    pos.whiteToMove = (pos.board.sideToMove() == chess::Color::WHITE);
    pos.fullmove = static_cast<int>(pos.board.fullMoveNumber());
    pos.ply = (pos.fullmove - 1) * 2 + (pos.whiteToMove ? 0 : 1);
    pos.totalPieces = pos.board.occ().count();
    pos.inCheck = pos.board.inCheck();

    auto countP = [&](chess::PieceType pt) -> int {
        return pos.board.pieces(pt, chess::Color::WHITE).count() +
               pos.board.pieces(pt, chess::Color::BLACK).count();
    };
    int n = countP(chess::PieceType::KNIGHT);
    int b = countP(chess::PieceType::BISHOP);
    int r = countP(chess::PieceType::ROOK);
    int q = countP(chess::PieceType::QUEEN);
    pos.nonPawnMaterial = 3 * (n + b) + 5 * r + 9 * q;
    return pos;
}

FusionDecision fuseCandidates(const PositionFeatures& pos,
                              const SearchResult& sf,
                              const SearchResult& lc0,
                              const FusionConfig& cfg,
                              const RankerModel* ranker,
                              const SyzygyTablebase* syzygy) {
    FusionDecision dec;
    dec.pos = pos;
    const bool sfAvail = sf.ok && validMove(sf.bestmove);
    const bool lc0Avail = lc0.ok && validMove(lc0.bestmove);

    std::map<std::string, FusedCandidate> items;

    auto setSf = [&](const EngineCandidate& c) {
        std::string mv = normalizeMoveToken(c.move);
        if (!validMove(mv)) return;
        auto& f = items[mv];
        f.move = mv;
        f.inSf = true;
        if (f.sfRank == 0 || c.rank < f.sfRank) {
            f.sfRank = c.rank;
            f.sfHasCp = c.hasCp;
            f.sfCp = c.cp;
            f.sfHasMate = c.hasMate;
            f.sfMate = c.mate;
            f.sfDepth = c.depth;
            f.sfNodes = c.nodes;
            f.sfHasWdl = c.hasWdl;
            f.sfWdl[0] = c.wdlWin;
            f.sfWdl[1] = c.wdlDraw;
            f.sfWdl[2] = c.wdlLoss;
            f.sfPv = c.pv;
        }
    };
    auto setLc0 = [&](const EngineCandidate& c) {
        std::string mv = normalizeMoveToken(c.move);
        if (!validMove(mv)) return;
        auto& f = items[mv];
        f.move = mv;
        f.inLc0 = true;
        if (f.lc0Rank == 0 || c.rank < f.lc0Rank) {
            f.lc0Rank = c.rank;
            f.lc0HasCp = c.hasCp;
            f.lc0Cp = c.cp;
            f.lc0HasMate = c.hasMate;
            f.lc0Mate = c.mate;
            f.lc0Depth = c.depth;
            f.lc0Visits = c.nodes;
            f.lc0HasWdl = c.hasWdl;
            f.lc0Wdl[0] = c.wdlWin;
            f.lc0Wdl[1] = c.wdlDraw;
            f.lc0Wdl[2] = c.wdlLoss;
            f.lc0Pv = c.pv;
        }
    };

    if (sfAvail) {
        for (const auto& c : sf.candidates) setSf(c);
        if (items.find(normalizeMoveToken(sf.bestmove)) == items.end()) {
            EngineCandidate top;
            top.move = sf.bestmove;
            top.rank = 1;
            setSf(top);
        }
    }
    if (lc0Avail) {
        for (const auto& c : lc0.candidates) setLc0(c);
        if (items.find(normalizeMoveToken(lc0.bestmove)) == items.end()) {
            EngineCandidate top;
            top.move = lc0.bestmove;
            top.rank = 1;
            setLc0(top);
        }
    }

    if (sfAvail) {
        items[normalizeMoveToken(sf.bestmove)].sfTop = true;
    }
    if (lc0Avail) {
        items[normalizeMoveToken(lc0.bestmove)].lc0Top = true;
    }

    // SF top evaluation and margin.
    double sfBestExp = 0.5;
    double sfBestCpExp = 0.5;
    bool sfTopHasMate = false;
    int sfTopMate = 0;
    bool sfSecondExists = false;
    double sfSecondExp = 0.5;
    if (sfAvail) {
        auto it = items.find(normalizeMoveToken(sf.bestmove));
        if (it != items.end()) {
            sfBestExp = expectedFromSfFields(it->second.sfHasMate, it->second.sfMate,
                                             it->second.sfHasCp, it->second.sfCp,
                                             cfg.useSfWdl, it->second.sfHasWdl,
                                             it->second.sfWdl[0], it->second.sfWdl[1]);
            sfBestCpExp = expectedFromSfFields(it->second.sfHasMate, it->second.sfMate,
                                               it->second.sfHasCp, it->second.sfCp);
            sfTopHasMate = it->second.sfHasMate;
            sfTopMate = it->second.sfMate;
        }
        // Find second-best SF candidate by rank.
        int bestSecondRank = 1e9;
        for (const auto& kv : items) {
            const auto& f = kv.second;
            if (!f.inSf || f.sfTop || f.move == normalizeMoveToken(sf.bestmove)) continue;
            double e = expectedFromSfFields(f.sfHasMate, f.sfMate, f.sfHasCp, f.sfCp);
            if (f.sfRank < bestSecondRank) {
                bestSecondRank = f.sfRank;
                sfSecondExp = e;
                sfSecondExists = true;
            }
        }
    }

    double lc0BestExp = 0.5;
    if (lc0Avail) {
        auto it = items.find(normalizeMoveToken(lc0.bestmove));
        if (it != items.end()) {
            lc0BestExp = expectedFromLc0Fields(it->second, cfg.useLc0Cp);
        }
    }

    // Last-ranked score per engine (for optional relative missing-candidate clamp).
    double sfLastRankExp = sfBestExp;
    double lc0LastRankExp = lc0BestExp;
    int sfMaxRank = 0;
    int lc0MaxRank = 0;
    for (const auto& kv : items) {
        const auto& f = kv.second;
        if (f.inSf && f.sfRank > sfMaxRank) {
            sfMaxRank = f.sfRank;
            sfLastRankExp = expectedFromSfFields(f.sfHasMate, f.sfMate, f.sfHasCp, f.sfCp,
                                                 cfg.useSfWdl, f.sfHasWdl,
                                                 f.sfWdl[0], f.sfWdl[1]);
        }
        if (f.inLc0 && f.lc0Rank > lc0MaxRank) {
            lc0MaxRank = f.lc0Rank;
            lc0LastRankExp = expectedFromLc0Fields(f, cfg.useLc0Cp);
        }
    }

    // Tactical / position classification.
    double sfMarginCp = 0.0;
    if (sfAvail && sfSecondExists) {
        sfMarginCp = cpFromExpected(sfBestCpExp) - cpFromExpected(sfSecondExp);
    }
    auto sfTopFlags = sfAvail ? analyzeMoveFlags(pos.board, sf.bestmove) : std::vector<std::string>{};
    bool sfTopForcing = false;
    for (const auto& fl : sfTopFlags) {
        if (fl == "capture" || fl == "check" || fl == "promotion") sfTopForcing = true;
    }

    bool tactical = false;
    if (sfTopHasMate && sfTopMate != 0) tactical = true;
    if (sfAvail && sfSecondExists && sfMarginCp >= cfg.tacticalMarginCp) tactical = true;
    if (sfTopForcing && sfSecondExists && sfMarginCp >= 40.0) tactical = true;
    if (cfg.sfMpv1Compat && sfAvail && !sfSecondExists && sfTopForcing) tactical = true;

    if (tactical) {
        dec.positionClass = "tactical";
    } else if (pos.fullmove <= 8) {
        dec.positionClass = "opening";
    } else if (pos.nonPawnMaterial <= 13) {
        dec.positionClass = "endgame";
    } else {
        dec.positionClass = "middlegame";
    }

    // Weights by position class.
    double wSf = 0.5, wLc0 = 0.5;
    if (dec.positionClass == "tactical") {
        wSf = cfg.wSfTactical;
        wLc0 = cfg.wLc0Tactical;
    } else if (dec.positionClass == "opening") {
        wSf = cfg.wSfOpening;
        wLc0 = cfg.wLc0Opening;
    } else if (dec.positionClass == "endgame") {
        wSf = cfg.wSfEndgame;
        wLc0 = cfg.wLc0Endgame;
    } else {
        wSf = cfg.wSfMiddlegame;
        wLc0 = cfg.wLc0Middlegame;
    }
    if (!sfAvail && lc0Avail) {
        wSf = 0.0;
        wLc0 = 1.0;
    } else if (sfAvail && !lc0Avail) {
        wSf = 1.0;
        wLc0 = 0.0;
    } else if (sfAvail && lc0Avail) {
        wSf = std::max(0.0, wSf);
        wLc0 = std::max(0.0, wLc0);
        const double wsum = wSf + wLc0;
        if (wsum > 1e-9) {
            wSf /= wsum;
            wLc0 /= wsum;
        } else {
            wSf = 0.5;
            wLc0 = 0.5;
        }
    }
    dec.weightSf = wSf;
    dec.weightLc0 = wLc0;

    // Syzygy 5-piece probing per candidate (when available).
    const bool rootInTb = syzygy && syzygy->active() &&
                          static_cast<unsigned>(pos.totalPieces) <= syzygy->maxPieces() &&
                          pos.board.castlingRights().isEmpty();
    for (auto& kv : items) {
        auto& f = kv.second;
        if (!syzygy || !syzygy->active()) continue;
        try {
            chess::Move m = chess::uci::uciToMove(pos.board, f.move);
            if (m == chess::Move::NO_MOVE || !pos.board.isLegal(m)) continue;
            int wdl = 0, dtz = 0;
            if (syzygy->probeAfterMove(pos.board, m, wdl, &dtz)) {
                f.syzHas = true;
                f.syzWdl = wdl;
                f.syzDtz = dtz;
                switch (wdl) {
                    case 2: f.syzygyScore = 1.0; break;
                    case 1: f.syzygyScore = 0.75; break;
                    case 0: f.syzygyScore = 0.5; break;
                    case -1: f.syzygyScore = 0.25; break;
                    default: f.syzygyScore = 0.0; break;
                }
                addUniqueFlag(f.tacticalFlags, "syzygy");
            }
        } catch (...) {
            // Invalid move token: leave Syzygy fields unset.
        }
    }

    // Score every merged candidate.
    const double missingPenalty = std::max(0.0, cfg.missingPenalty);
    auto missingExp = [&](double bestExp, double lastRankExp) {
        double v = clamp01(bestExp - missingPenalty);
        if (cfg.missingPenaltyClamp) v = std::min(v, clamp01(lastRankExp));
        return v;
    };
    for (auto& kv : items) {
        auto& f = kv.second;
        double sfExp;
        if (f.inSf) {
            sfExp = expectedFromSfFields(f.sfHasMate, f.sfMate, f.sfHasCp, f.sfCp,
                                         cfg.useSfWdl, f.sfHasWdl, f.sfWdl[0], f.sfWdl[1]);
        } else {
            sfExp = missingExp(sfBestExp, sfLastRankExp);
        }
        double lc0Exp;
        if (f.inLc0) {
            lc0Exp = expectedFromLc0Fields(f, cfg.useLc0Cp);
        } else {
            lc0Exp = missingExp(lc0BestExp, lc0LastRankExp);
        }
        f.sfScore = sfExp;
        f.lc0Score = lc0Exp;
        f.lc0Q = lc0Exp;

        double score = wSf * sfExp + wLc0 * lc0Exp;
        if (f.inSf && f.inLc0) score += 0.01;
        if (f.syzHas) {
            if (rootInTb) {
                double dtzTie = 0.0;
                if (f.syzDtz != 0) {
                    double mag = std::min(std::abs(f.syzDtz), 100) * 0.0002;
                    dtzTie = (f.syzWdl > 0) ? -mag : ((f.syzWdl < 0) ? mag : 0.0);
                }
                score = f.syzygyScore + dtzTie + 0.0001 * score;
                dec.syzygyUsed = true;
            } else if (f.syzWdl > 0) {
                score += 0.05;
            } else if (f.syzWdl < 0) {
                score -= 0.05;
            }
        }
        f.baseScore = score;
        f.gatePenalty = 0.0;

        if (sfAvail) {
            double sfCandCpExp;
            if (f.inSf) {
                sfCandCpExp = expectedFromSfFields(f.sfHasMate, f.sfMate, f.sfHasCp, f.sfCp);
            } else {
                sfCandCpExp = clamp01(sfBestCpExp - missingPenalty);
            }
            double drop = cpFromExpected(sfBestCpExp) - cpFromExpected(sfCandCpExp);
            if (drop > cfg.tacticalFloorCp) {
                f.gatePenalty += 0.35;
                addUniqueFlag(f.tacticalFlags, "sf_floor_penalty");
            }
            if (sfTopHasMate && sfTopMate > 0) {
                if (!(f.sfHasMate && f.sfMate > 0)) {
                    f.gatePenalty += 0.50;
                    addUniqueFlag(f.tacticalFlags, "sf_mate_penalty");
                }
            } else if (f.sfHasMate && f.sfMate < 0) {
                f.gatePenalty += 1.0;
                addUniqueFlag(f.tacticalFlags, "sf_losing_mate");
            }
        }
        // Opt-in SF MPV1 trust penalty: when SF has no second candidate and values
        // its top move much higher than Lc0 values its own top move, penalize
        // non-SF-top candidates (val-supported trigger: sf_adv_cp >= 100, penalty 0.10).
        if (sfAvail && !sfSecondExists && lc0Avail && cfg.sfMpv1TrustPenalty > 0.0) {
            const double sfAdvCp = cpFromExpected(sfBestExp) - cpFromExpected(lc0BestExp);
            if (sfAdvCp >= static_cast<double>(cfg.sfMpv1TrustCp) &&
                f.move != normalizeMoveToken(sf.bestmove)) {
                f.gatePenalty += std::max(0.0, cfg.sfMpv1TrustPenalty);
                addUniqueFlag(f.tacticalFlags, "sf_mpv1_trust_penalty");
            }
        }

        for (const auto& fl : analyzeMoveFlags(pos.board, f.move)) {
            addUniqueFlag(f.tacticalFlags, fl);
        }
        f.fusedScore = f.baseScore - f.gatePenalty;
    }

    // Level 3 candidate-ranking model (optional).
    double appliedRankerWeight = 0.0;
    if (ranker && cfg.rankerEnabled && cfg.rankerWeight > 0.0 && !items.empty()) {
        std::vector<FusedCandidate> tmp;
        tmp.reserve(items.size());
        for (const auto& kv : items) tmp.push_back(kv.second);
        std::vector<double> logits;
        if (ranker->scoreCandidates(pos, dec.positionClass, tmp, logits) &&
            logits.size() == tmp.size()) {
            double mx = *std::max_element(logits.begin(), logits.end());
            std::vector<double> probs(logits.size(), 0.0);
            double sum = 0.0;
            for (size_t i = 0; i < logits.size(); ++i) {
                probs[i] = std::exp(logits[i] - mx);
                sum += probs[i];
            }
            if (sum > 0.0) {
                double maxProb = 0.0;
                for (size_t i = 0; i < probs.size(); ++i) {
                    probs[i] /= sum;
                    if (probs[i] > maxProb) maxProb = probs[i];
                }
                bool useRanker = (maxProb >= cfg.rankerConfidenceThreshold);
                for (size_t i = 0; i < tmp.size(); ++i) {
                    auto& f = items[tmp[i].move];
                    f.rankerLogit = logits[i];
                    f.rankerProb = probs[i];
                    f.rankerUsed = useRanker;
                }
                if (useRanker) appliedRankerWeight = cfg.rankerWeight;
            }
        }
    }
    if (appliedRankerWeight > 0.0) {
        auto sigmoid = [](double x) { return 1.0 / (1.0 + std::exp(-x)); };
        for (auto& kv : items) {
            auto& f = kv.second;
            double blended = (1.0 - appliedRankerWeight) * f.baseScore +
                             appliedRankerWeight * sigmoid(f.rankerLogit);
            f.fusedScore = blended - f.gatePenalty;
        }
    }
    // Exact Syzygy tablebase routing takes precedence inside 5-piece endgames.
    if (rootInTb && dec.syzygyUsed) {
        for (auto& kv : items) {
            auto& f = kv.second;
            if (!f.syzHas) continue;
            double dtzTie = 0.0;
            if (f.syzDtz != 0) {
                double mag = std::min(std::abs(f.syzDtz), 100) * 0.0002;
                dtzTie = (f.syzWdl > 0) ? -mag : ((f.syzWdl < 0) ? mag : 0.0);
            }
            f.fusedScore = f.syzygyScore + dtzTie + 0.0001 * f.baseScore - f.gatePenalty;
        }
        appliedRankerWeight = 0.0;
    }
    dec.rankerWeight = appliedRankerWeight;
    dec.rankerUsed = (appliedRankerWeight > 0.0);

    // Disagreement detection.
    const bool bothAvail = sfAvail && lc0Avail;
    const bool moveMismatch = bothAvail && normalizeMoveToken(sf.bestmove) != normalizeMoveToken(lc0.bestmove);
    const double evalGap = std::abs(cpFromExpected(sfBestExp) - cpFromExpected(lc0BestExp));
    const bool evalGapFlag = bothAvail && evalGap > static_cast<double>(cfg.disagreementEvalGapCp);
    dec.disagreement = moveMismatch || evalGapFlag;
    if (moveMismatch && evalGapFlag) dec.disagreementReason = "move_mismatch+eval_gap";
    else if (moveMismatch) dec.disagreementReason = "move_mismatch";
    else if (evalGapFlag) dec.disagreementReason = "eval_gap";

    // Deterministic sort.
    dec.merged.reserve(items.size());
    for (auto& kv : items) dec.merged.push_back(kv.second);
    std::sort(dec.merged.begin(), dec.merged.end(), [](const FusedCandidate& a, const FusedCandidate& b) {
        if (std::abs(a.fusedScore - b.fusedScore) > 1e-12) return a.fusedScore > b.fusedScore;
        int aboth = (a.inSf && a.inLc0) ? 0 : 1;
        int bboth = (b.inSf && b.inLc0) ? 0 : 1;
        if (aboth != bboth) return aboth < bboth;
        int ar = a.inSf ? a.sfRank : 100000;
        int br = b.inSf ? b.sfRank : 100000;
        if (ar != br) return ar < br;
        int al = a.inLc0 ? a.lc0Rank : 100000;
        int bl = b.inLc0 ? b.lc0Rank : 100000;
        if (al != bl) return al < bl;
        return a.move < b.move;
    });

    if (!dec.merged.empty()) {
        const auto& top = dec.merged.front();
        dec.bestmove = top.move;
        if (top.inSf && top.sfPv.size() >= 2) dec.ponder = top.sfPv[1];
        else if (top.inLc0 && top.lc0Pv.size() >= 2) dec.ponder = top.lc0Pv[1];
    } else if (sfAvail) {
        dec.bestmove = normalizeMoveToken(sf.bestmove);
    } else if (lc0Avail) {
        dec.bestmove = normalizeMoveToken(lc0.bestmove);
    }

    if (bothAvail && dec.bestmove == normalizeMoveToken(sf.bestmove) &&
        dec.bestmove == normalizeMoveToken(lc0.bestmove)) {
        dec.engineSource = "fusion-consensus";
    } else if (bothAvail) {
        dec.engineSource = "fusion-level2";
    } else if (sfAvail) {
        dec.engineSource = "stockfish";
    } else if (lc0Avail) {
        dec.engineSource = "lc0";
    } else {
        dec.engineSource = "none";
    }

    dec.ok = validMove(dec.bestmove) && validMove(dec.bestmove) && dec.bestmove != "0000";
    return dec;
}

// Triumvirate overload: SF + Triumviratus (+ optional Lc0 when lc0.ok).
// Existing 6-argument fuseCandidates above is untouched so hybrid/single
// behavior remains byte-identical.
FusionDecision fuseCandidates(const PositionFeatures& pos,
                              const SearchResult& sf,
                              const SearchResult& lc0,
                              const SearchResult& tri,
                              const FusionConfig& cfg,
                              const RankerModel* ranker,
                              const SyzygyTablebase* syzygy) {
    FusionDecision dec;
    dec.pos = pos;
    dec.triumvirateMode = true;
    const bool sfAvail = sf.ok && validMove(sf.bestmove);
    const bool lc0Avail = lc0.ok && validMove(lc0.bestmove);
    const bool triAvail = tri.ok && validMove(tri.bestmove);
    dec.triAvailable = triAvail;

    std::map<std::string, FusedCandidate> items;

    auto setSf = [&](const EngineCandidate& c) {
        std::string mv = normalizeMoveToken(c.move);
        if (!validMove(mv)) return;
        auto& f = items[mv];
        f.move = mv;
        f.inSf = true;
        if (f.sfRank == 0 || c.rank < f.sfRank) {
            f.sfRank = c.rank;
            f.sfHasCp = c.hasCp;
            f.sfCp = c.cp;
            f.sfHasMate = c.hasMate;
            f.sfMate = c.mate;
            f.sfDepth = c.depth;
            f.sfNodes = c.nodes;
            f.sfHasWdl = c.hasWdl;
            f.sfWdl[0] = c.wdlWin;
            f.sfWdl[1] = c.wdlDraw;
            f.sfWdl[2] = c.wdlLoss;
            f.sfPv = c.pv;
        }
    };
    auto setLc0 = [&](const EngineCandidate& c) {
        std::string mv = normalizeMoveToken(c.move);
        if (!validMove(mv)) return;
        auto& f = items[mv];
        f.move = mv;
        f.inLc0 = true;
        if (f.lc0Rank == 0 || c.rank < f.lc0Rank) {
            f.lc0Rank = c.rank;
            f.lc0HasCp = c.hasCp;
            f.lc0Cp = c.cp;
            f.lc0HasMate = c.hasMate;
            f.lc0Mate = c.mate;
            f.lc0Depth = c.depth;
            f.lc0Visits = c.nodes;
            f.lc0HasWdl = c.hasWdl;
            f.lc0Wdl[0] = c.wdlWin;
            f.lc0Wdl[1] = c.wdlDraw;
            f.lc0Wdl[2] = c.wdlLoss;
            f.lc0Pv = c.pv;
        }
    };
    auto setTri = [&](const EngineCandidate& c) {
        std::string mv = normalizeMoveToken(c.move);
        if (!validMove(mv)) return;
        auto& f = items[mv];
        f.move = mv;
        f.inTri = true;
        if (f.triRank == 0 || c.rank < f.triRank) {
            f.triRank = c.rank;
            f.triHasCp = c.hasCp;
            f.triCp = c.cp;
            f.triHasMate = c.hasMate;
            f.triMate = c.mate;
            f.triDepth = c.depth;
            f.triNodes = c.nodes;
            f.triHasWdl = c.hasWdl;
            f.triWdl[0] = c.wdlWin;
            f.triWdl[1] = c.wdlDraw;
            f.triWdl[2] = c.wdlLoss;
            f.triPv = c.pv;
        }
    };

    if (sfAvail) {
        for (const auto& c : sf.candidates) setSf(c);
        if (items.find(normalizeMoveToken(sf.bestmove)) == items.end()) {
            EngineCandidate top;
            top.move = sf.bestmove;
            top.rank = 1;
            setSf(top);
        }
    }
    if (lc0Avail) {
        for (const auto& c : lc0.candidates) setLc0(c);
        if (items.find(normalizeMoveToken(lc0.bestmove)) == items.end()) {
            EngineCandidate top;
            top.move = lc0.bestmove;
            top.rank = 1;
            setLc0(top);
        }
    }
    if (triAvail) {
        for (const auto& c : tri.candidates) setTri(c);
        if (items.find(normalizeMoveToken(tri.bestmove)) == items.end()) {
            EngineCandidate top;
            top.move = tri.bestmove;
            top.rank = 1;
            setTri(top);
        }
    }

    if (sfAvail) items[normalizeMoveToken(sf.bestmove)].sfTop = true;
    if (lc0Avail) items[normalizeMoveToken(lc0.bestmove)].lc0Top = true;
    if (triAvail) items[normalizeMoveToken(tri.bestmove)].triTop = true;

    // SF top evaluation, second-best margin and mate status.
    double sfBestExp = 0.5;
    double sfBestCpExp = 0.5;
    bool sfTopHasMate = false;
    int sfTopMate = 0;
    bool sfSecondExists = false;
    double sfSecondExp = 0.5;
    if (sfAvail) {
        auto it = items.find(normalizeMoveToken(sf.bestmove));
        if (it != items.end()) {
            sfBestExp = expectedFromSfFields(it->second.sfHasMate, it->second.sfMate,
                                             it->second.sfHasCp, it->second.sfCp,
                                             cfg.useSfWdl, it->second.sfHasWdl,
                                             it->second.sfWdl[0], it->second.sfWdl[1]);
            sfBestCpExp = expectedFromSfFields(it->second.sfHasMate, it->second.sfMate,
                                               it->second.sfHasCp, it->second.sfCp);
            sfTopHasMate = it->second.sfHasMate;
            sfTopMate = it->second.sfMate;
        }
        int bestSecondRank = 1e9;
        for (const auto& kv : items) {
            const auto& f = kv.second;
            if (!f.inSf || f.sfTop || f.move == normalizeMoveToken(sf.bestmove)) continue;
            double e = expectedFromSfFields(f.sfHasMate, f.sfMate, f.sfHasCp, f.sfCp);
            if (f.sfRank < bestSecondRank) {
                bestSecondRank = f.sfRank;
                sfSecondExp = e;
                sfSecondExists = true;
            }
        }
    }

    // Triumviratus top evaluation, second-best margin and mate status.
    double triBestExp = 0.5;
    double triBestCpExp = 0.5;
    bool triTopHasMate = false;
    int triTopMate = 0;
    bool triSecondExists = false;
    double triSecondExp = 0.5;
    if (triAvail) {
        auto it = items.find(normalizeMoveToken(tri.bestmove));
        if (it != items.end()) {
            triBestExp = expectedFromSfFields(it->second.triHasMate, it->second.triMate,
                                              it->second.triHasCp, it->second.triCp,
                                              cfg.useTriWdl, it->second.triHasWdl,
                                              it->second.triWdl[0], it->second.triWdl[1]);
            triBestCpExp = expectedFromSfFields(it->second.triHasMate, it->second.triMate,
                                                it->second.triHasCp, it->second.triCp);
            triTopHasMate = it->second.triHasMate;
            triTopMate = it->second.triMate;
        }
        int bestSecondRank = 1e9;
        for (const auto& kv : items) {
            const auto& f = kv.second;
            if (!f.inTri || f.triTop || f.move == normalizeMoveToken(tri.bestmove)) continue;
            double e = expectedFromSfFields(f.triHasMate, f.triMate, f.triHasCp, f.triCp);
            if (f.triRank < bestSecondRank) {
                bestSecondRank = f.triRank;
                triSecondExp = e;
                triSecondExists = true;
            }
        }
    }

    double lc0BestExp = 0.5;
    if (lc0Avail) {
        auto it = items.find(normalizeMoveToken(lc0.bestmove));
        if (it != items.end()) {
            lc0BestExp = expectedFromLc0Fields(it->second, cfg.useLc0Cp);
        }
    }

    // Last-ranked score per engine (for optional relative missing-candidate clamp).
    double sfLastRankExp = sfBestExp;
    double lc0LastRankExp = lc0BestExp;
    double triLastRankExp = triBestExp;
    int sfMaxRank = 0;
    int lc0MaxRank = 0;
    int triMaxRank = 0;
    for (const auto& kv : items) {
        const auto& f = kv.second;
        if (f.inSf && f.sfRank > sfMaxRank) {
            sfMaxRank = f.sfRank;
            sfLastRankExp = expectedFromSfFields(f.sfHasMate, f.sfMate, f.sfHasCp, f.sfCp,
                                                 cfg.useSfWdl, f.sfHasWdl, f.sfWdl[0], f.sfWdl[1]);
        }
        if (f.inLc0 && f.lc0Rank > lc0MaxRank) {
            lc0MaxRank = f.lc0Rank;
            lc0LastRankExp = expectedFromLc0Fields(f, cfg.useLc0Cp);
        }
        if (f.inTri && f.triRank > triMaxRank) {
            triMaxRank = f.triRank;
            triLastRankExp = expectedFromSfFields(f.triHasMate, f.triMate, f.triHasCp, f.triCp,
                                                  cfg.useTriWdl, f.triHasWdl, f.triWdl[0], f.triWdl[1]);
        }
    }

    // Tactical / position classification (SF and Triumviratus both contribute).
    auto isForcingMove = [&](const std::string& moveStr) {
        auto flags = analyzeMoveFlags(pos.board, moveStr);
        for (const auto& fl : flags) {
            if (fl == "capture" || fl == "check" || fl == "promotion") return true;
        }
        return false;
    };
    double sfMarginCp = 0.0;
    if (sfAvail && sfSecondExists) {
        sfMarginCp = cpFromExpected(sfBestCpExp) - cpFromExpected(sfSecondExp);
    }
    double triMarginCp = 0.0;
    if (triAvail && triSecondExists) {
        triMarginCp = cpFromExpected(triBestCpExp) - cpFromExpected(triSecondExp);
    }
    bool tactical = false;
    if (sfAvail) {
        if (sfTopHasMate && sfTopMate != 0) tactical = true;
        if (sfSecondExists && sfMarginCp >= cfg.tacticalMarginCp) tactical = true;
        bool sfForcing = isForcingMove(sf.bestmove);
        if (sfForcing && sfSecondExists && sfMarginCp >= 40.0) tactical = true;
        if (cfg.sfMpv1Compat && !sfSecondExists && sfForcing) tactical = true;
    }
    if (triAvail) {
        if (triTopHasMate && triTopMate != 0) tactical = true;
        if (triSecondExists && triMarginCp >= cfg.tacticalMarginCp) tactical = true;
        bool triForcing = isForcingMove(tri.bestmove);
        if (triForcing && triSecondExists && triMarginCp >= 40.0) tactical = true;
        if (cfg.sfMpv1Compat && !triSecondExists && triForcing) tactical = true;
    }

    if (tactical) {
        dec.positionClass = "tactical";
    } else if (pos.fullmove <= 8) {
        dec.positionClass = "opening";
    } else if (pos.nonPawnMaterial <= 13) {
        dec.positionClass = "endgame";
    } else {
        dec.positionClass = "middlegame";
    }

    // Weights by position class, restricted to available engines and normalized.
    double wSf = 0.5, wTri = 0.5, wLc0 = 0.0;
    if (dec.positionClass == "tactical") {
        wSf = cfg.wSfTactical;
        wTri = cfg.wTriTactical;
        wLc0 = cfg.wLc0Tactical;
    } else if (dec.positionClass == "opening") {
        wSf = cfg.wSfOpening;
        wTri = cfg.wTriOpening;
        wLc0 = cfg.wLc0Opening;
    } else if (dec.positionClass == "endgame") {
        wSf = cfg.wSfEndgame;
        wTri = cfg.wTriEndgame;
        wLc0 = cfg.wLc0Endgame;
    } else {
        wSf = cfg.wSfMiddlegame;
        wTri = cfg.wTriMiddlegame;
        wLc0 = cfg.wLc0Middlegame;
    }
    if (!sfAvail) wSf = 0.0;
    if (!triAvail) wTri = 0.0;
    if (!lc0Avail) wLc0 = 0.0;
    wSf = std::max(0.0, wSf);
    wTri = std::max(0.0, wTri);
    wLc0 = std::max(0.0, wLc0);
    const double wsum = wSf + wTri + wLc0;
    if (wsum > 1e-9) {
        wSf /= wsum;
        wTri /= wsum;
        wLc0 /= wsum;
    } else {
        const int n = (sfAvail ? 1 : 0) + (triAvail ? 1 : 0) + (lc0Avail ? 1 : 0);
        if (n > 0) {
            wSf = sfAvail ? 1.0 / n : 0.0;
            wTri = triAvail ? 1.0 / n : 0.0;
            wLc0 = lc0Avail ? 1.0 / n : 0.0;
        } else {
            wSf = 0.5;
            wTri = 0.5;
            wLc0 = 0.0;
        }
    }
    dec.weightSf = wSf;
    dec.weightTri = wTri;
    dec.weightLc0 = wLc0;

    // Syzygy 5-piece probing per candidate (when available).
    const bool rootInTb = syzygy && syzygy->active() &&
                          static_cast<unsigned>(pos.totalPieces) <= syzygy->maxPieces() &&
                          pos.board.castlingRights().isEmpty();
    for (auto& kv : items) {
        auto& f = kv.second;
        if (!syzygy || !syzygy->active()) continue;
        try {
            chess::Move m = chess::uci::uciToMove(pos.board, f.move);
            if (m == chess::Move::NO_MOVE || !pos.board.isLegal(m)) continue;
            int wdl = 0, dtz = 0;
            if (syzygy->probeAfterMove(pos.board, m, wdl, &dtz)) {
                f.syzHas = true;
                f.syzWdl = wdl;
                f.syzDtz = dtz;
                switch (wdl) {
                    case 2: f.syzygyScore = 1.0; break;
                    case 1: f.syzygyScore = 0.75; break;
                    case 0: f.syzygyScore = 0.5; break;
                    case -1: f.syzygyScore = 0.25; break;
                    default: f.syzygyScore = 0.0; break;
                }
                addUniqueFlag(f.tacticalFlags, "syzygy");
            }
        } catch (...) {
            // Invalid move token: leave Syzygy fields unset.
        }
    }

    const double missingPenalty = std::max(0.0, cfg.missingPenalty);
    const double triMissingPenalty = cfg.triMissingPenalty >= 0.0 ? cfg.triMissingPenalty : missingPenalty;
    auto missingExp = [&](double bestExp, double lastRankExp, double penalty) {
        double v = clamp01(bestExp - penalty);
        if (cfg.missingPenaltyClamp) v = std::min(v, clamp01(lastRankExp));
        return v;
    };
    for (auto& kv : items) {
        auto& f = kv.second;
        double sfExp;
        if (f.inSf) {
            sfExp = expectedFromSfFields(f.sfHasMate, f.sfMate, f.sfHasCp, f.sfCp,
                                         cfg.useSfWdl, f.sfHasWdl, f.sfWdl[0], f.sfWdl[1]);
        } else {
            sfExp = missingExp(sfBestExp, sfLastRankExp, missingPenalty);
        }
        double triExp;
        if (f.inTri) {
            triExp = expectedFromSfFields(f.triHasMate, f.triMate, f.triHasCp, f.triCp,
                                          cfg.useTriWdl, f.triHasWdl, f.triWdl[0], f.triWdl[1]);
        } else {
            triExp = missingExp(triBestExp, triLastRankExp, triMissingPenalty);
        }
        double lc0Exp;
        if (f.inLc0) {
            lc0Exp = expectedFromLc0Fields(f, cfg.useLc0Cp);
        } else {
            lc0Exp = missingExp(lc0BestExp, lc0LastRankExp, missingPenalty);
        }
        f.sfScore = sfExp;
        f.triScore = triExp;
        f.lc0Score = lc0Exp;
        f.lc0Q = lc0Exp;

        double score = wSf * sfExp + wTri * triExp + wLc0 * lc0Exp;
        if (f.inSf && f.inTri) score += cfg.triAgreementBonus;
        if (f.inLc0 && (f.inSf || f.inTri)) score += 0.01;
        if (f.syzHas) {
            if (rootInTb) {
                double dtzTie = 0.0;
                if (f.syzDtz != 0) {
                    double mag = std::min(std::abs(f.syzDtz), 100) * 0.0002;
                    dtzTie = (f.syzWdl > 0) ? -mag : ((f.syzWdl < 0) ? mag : 0.0);
                }
                score = f.syzygyScore + dtzTie + 0.0001 * score;
                dec.syzygyUsed = true;
            } else if (f.syzWdl > 0) {
                score += 0.05;
            } else if (f.syzWdl < 0) {
                score -= 0.05;
            }
        }
        f.baseScore = score;
        f.gatePenalty = 0.0;

        if (sfAvail) {
            double sfCandCpExp;
            if (f.inSf) {
                sfCandCpExp = expectedFromSfFields(f.sfHasMate, f.sfMate, f.sfHasCp, f.sfCp);
            } else {
                sfCandCpExp = clamp01(sfBestCpExp - missingPenalty);
            }
            double drop = cpFromExpected(sfBestCpExp) - cpFromExpected(sfCandCpExp);
            if (drop > cfg.tacticalFloorCp) {
                f.gatePenalty += 0.35;
                addUniqueFlag(f.tacticalFlags, "sf_floor_penalty");
            }
            if (sfTopHasMate && sfTopMate > 0) {
                if (!(f.sfHasMate && f.sfMate > 0)) {
                    f.gatePenalty += 0.50;
                    addUniqueFlag(f.tacticalFlags, "sf_mate_penalty");
                }
            } else if (f.sfHasMate && f.sfMate < 0) {
                f.gatePenalty += 1.0;
                addUniqueFlag(f.tacticalFlags, "sf_losing_mate");
            }
        }
        if (triAvail) {
            double triCandCpExp;
            if (f.inTri) {
                triCandCpExp = expectedFromSfFields(f.triHasMate, f.triMate, f.triHasCp, f.triCp);
            } else {
                triCandCpExp = clamp01(triBestCpExp - triMissingPenalty);
            }
            double drop = cpFromExpected(triBestCpExp) - cpFromExpected(triCandCpExp);
            if (drop > cfg.tacticalFloorCp) {
                f.gatePenalty += 0.35;
                addUniqueFlag(f.tacticalFlags, "tri_floor_penalty");
            }
            if (triTopHasMate && triTopMate > 0) {
                if (!(f.triHasMate && f.triMate > 0)) {
                    f.gatePenalty += 0.50;
                    addUniqueFlag(f.tacticalFlags, "tri_mate_penalty");
                }
            } else if (f.triHasMate && f.triMate < 0) {
                f.gatePenalty += 1.0;
                addUniqueFlag(f.tacticalFlags, "tri_losing_mate");
            }
        }
        // Opt-in SF MPV1 trust penalty (existing semantics when Lc0 is the
        // second engine; in Triumvirate without Lc0 compare against Tri top).
        if (sfAvail && !sfSecondExists && cfg.sfMpv1TrustPenalty > 0.0 && (lc0Avail || triAvail)) {
            const double otherBestExp = lc0Avail ? lc0BestExp : triBestExp;
            const double sfAdvCp = cpFromExpected(sfBestExp) - cpFromExpected(otherBestExp);
            if (sfAdvCp >= static_cast<double>(cfg.sfMpv1TrustCp) &&
                f.move != normalizeMoveToken(sf.bestmove)) {
                f.gatePenalty += std::max(0.0, cfg.sfMpv1TrustPenalty);
                addUniqueFlag(f.tacticalFlags, "sf_mpv1_trust_penalty");
            }
        }

        for (const auto& fl : analyzeMoveFlags(pos.board, f.move)) {
            addUniqueFlag(f.tacticalFlags, fl);
        }
        f.fusedScore = f.baseScore - f.gatePenalty;
    }

    // Level 3 candidate-ranking model: opt-in only for Triumvirate mode via
    // tri_ranker_compat (old Lc0-trained models are OOD without Lc0 features).
    double appliedRankerWeight = 0.0;
    if (ranker && cfg.triRankerCompat && cfg.rankerEnabled && cfg.rankerWeight > 0.0 && !items.empty()) {
        std::vector<FusedCandidate> tmp;
        tmp.reserve(items.size());
        for (const auto& kv : items) tmp.push_back(kv.second);
        std::vector<double> logits;
        if (ranker->scoreCandidates(pos, dec.positionClass, tmp, logits) &&
            logits.size() == tmp.size()) {
            double mx = *std::max_element(logits.begin(), logits.end());
            std::vector<double> probs(logits.size(), 0.0);
            double sum = 0.0;
            for (size_t i = 0; i < logits.size(); ++i) {
                probs[i] = std::exp(logits[i] - mx);
                sum += probs[i];
            }
            if (sum > 0.0) {
                double maxProb = 0.0;
                for (size_t i = 0; i < probs.size(); ++i) {
                    probs[i] /= sum;
                    if (probs[i] > maxProb) maxProb = probs[i];
                }
                bool useRanker = (maxProb >= cfg.rankerConfidenceThreshold);
                for (size_t i = 0; i < tmp.size(); ++i) {
                    auto& f = items[tmp[i].move];
                    f.rankerLogit = logits[i];
                    f.rankerProb = probs[i];
                    f.rankerUsed = useRanker;
                }
                if (useRanker) appliedRankerWeight = cfg.rankerWeight;
            }
        }
    }
    if (appliedRankerWeight > 0.0) {
        auto sigmoid = [](double x) { return 1.0 / (1.0 + std::exp(-x)); };
        for (auto& kv : items) {
            auto& f = kv.second;
            double blended = (1.0 - appliedRankerWeight) * f.baseScore +
                             appliedRankerWeight * sigmoid(f.rankerLogit);
            f.fusedScore = blended - f.gatePenalty;
        }
    }
    if (rootInTb && dec.syzygyUsed) {
        for (auto& kv : items) {
            auto& f = kv.second;
            if (!f.syzHas) continue;
            double dtzTie = 0.0;
            if (f.syzDtz != 0) {
                double mag = std::min(std::abs(f.syzDtz), 100) * 0.0002;
                dtzTie = (f.syzWdl > 0) ? -mag : ((f.syzWdl < 0) ? mag : 0.0);
            }
            f.fusedScore = f.syzygyScore + dtzTie + 0.0001 * f.baseScore - f.gatePenalty;
        }
        appliedRankerWeight = 0.0;
    }
    dec.rankerWeight = appliedRankerWeight;
    dec.rankerUsed = (appliedRankerWeight > 0.0);

    // Disagreement detection on the primary SF-vs-Tri pair (or available pair).
    bool moveMismatch = false;
    double evalGap = 0.0;
    bool evalGapFlag = false;
    if (sfAvail && triAvail) {
        moveMismatch = normalizeMoveToken(sf.bestmove) != normalizeMoveToken(tri.bestmove);
        evalGap = std::abs(cpFromExpected(sfBestExp) - cpFromExpected(triBestExp));
        evalGapFlag = evalGap > static_cast<double>(cfg.disagreementEvalGapCp);
    } else if (sfAvail && lc0Avail) {
        moveMismatch = normalizeMoveToken(sf.bestmove) != normalizeMoveToken(lc0.bestmove);
        evalGap = std::abs(cpFromExpected(sfBestExp) - cpFromExpected(lc0BestExp));
        evalGapFlag = evalGap > static_cast<double>(cfg.disagreementEvalGapCp);
    } else if (triAvail && lc0Avail) {
        moveMismatch = normalizeMoveToken(tri.bestmove) != normalizeMoveToken(lc0.bestmove);
        evalGap = std::abs(cpFromExpected(triBestExp) - cpFromExpected(lc0BestExp));
        evalGapFlag = evalGap > static_cast<double>(cfg.disagreementEvalGapCp);
    }
    dec.disagreement = moveMismatch || evalGapFlag;
    if (moveMismatch && evalGapFlag) dec.disagreementReason = "move_mismatch+eval_gap";
    else if (moveMismatch) dec.disagreementReason = "move_mismatch";
    else if (evalGapFlag) dec.disagreementReason = "eval_gap";

    // Deterministic sort.
    dec.merged.reserve(items.size());
    for (auto& kv : items) dec.merged.push_back(kv.second);
    std::sort(dec.merged.begin(), dec.merged.end(), [](const FusedCandidate& a, const FusedCandidate& b) {
        if (std::abs(a.fusedScore - b.fusedScore) > 1e-12) return a.fusedScore > b.fusedScore;
        int aPair = (a.inSf && a.inTri) ? 0 : 1;
        int bPair = (b.inSf && b.inTri) ? 0 : 1;
        if (aPair != bPair) return aPair < bPair;
        int aLc = ((a.inSf && a.inLc0) || (a.inTri && a.inLc0)) ? 0 : 1;
        int bLc = ((b.inSf && b.inLc0) || (b.inTri && b.inLc0)) ? 0 : 1;
        if (aLc != bLc) return aLc < bLc;
        int ar = a.inSf ? a.sfRank : 100000;
        int br = b.inSf ? b.sfRank : 100000;
        if (ar != br) return ar < br;
        int atr = a.inTri ? a.triRank : 100000;
        int btr = b.inTri ? b.triRank : 100000;
        if (atr != btr) return atr < btr;
        int al = a.inLc0 ? a.lc0Rank : 100000;
        int bl = b.inLc0 ? b.lc0Rank : 100000;
        if (al != bl) return al < bl;
        return a.move < b.move;
    });

    if (!dec.merged.empty()) {
        const auto& top = dec.merged.front();
        dec.bestmove = top.move;
        if (top.inSf && top.sfPv.size() >= 2) dec.ponder = top.sfPv[1];
        else if (top.inTri && top.triPv.size() >= 2) dec.ponder = top.triPv[1];
        else if (top.inLc0 && top.lc0Pv.size() >= 2) dec.ponder = top.lc0Pv[1];
    } else if (sfAvail) {
        dec.bestmove = normalizeMoveToken(sf.bestmove);
    } else if (triAvail) {
        dec.bestmove = normalizeMoveToken(tri.bestmove);
    } else if (lc0Avail) {
        dec.bestmove = normalizeMoveToken(lc0.bestmove);
    }

    const int availCount = (sfAvail ? 1 : 0) + (triAvail ? 1 : 0) + (lc0Avail ? 1 : 0);
    bool agreeAll = false;
    if (sfAvail && triAvail) {
        agreeAll = dec.bestmove == normalizeMoveToken(sf.bestmove) &&
                   dec.bestmove == normalizeMoveToken(tri.bestmove) &&
                   (!lc0Avail || dec.bestmove == normalizeMoveToken(lc0.bestmove));
    } else if (lc0Avail && (sfAvail || triAvail)) {
        const std::string other = sfAvail ? normalizeMoveToken(sf.bestmove)
                                          : normalizeMoveToken(tri.bestmove);
        agreeAll = dec.bestmove == other && dec.bestmove == normalizeMoveToken(lc0.bestmove);
    }
    if (agreeAll) {
        dec.engineSource = "fusion-consensus";
    } else if (availCount >= 2) {
        dec.engineSource = "fusion-triumvirate";
    } else if (sfAvail) {
        dec.engineSource = "stockfish";
    } else if (triAvail) {
        dec.engineSource = "triumviratus";
    } else if (lc0Avail) {
        dec.engineSource = "lc0";
    } else {
        dec.engineSource = "none";
    }

    dec.ok = validMove(dec.bestmove) && dec.bestmove != "0000";
    return dec;
}

std::string fusionSummary(const FusionDecision& dec) {
    std::ostringstream oss;
    oss.setf(std::ios::fixed);
    oss.precision(2);
    oss << "mode=level2 class=" << dec.positionClass
        << " src=" << dec.engineSource
        << " disagree=" << (dec.disagreement ? 1 : 0)
        << " reason=" << (dec.disagreementReason.empty() ? "none" : dec.disagreementReason)
        << " w_sf=" << dec.weightSf;
    if (dec.triumvirateMode) {
        oss << " w_tri=" << dec.weightTri;
    }
    oss << " w_lc0=" << dec.weightLc0;
    if (dec.triumvirateMode) {
        oss << " tri=" << (dec.triAvailable ? 1 : 0);
    }
    oss << " ranker=" << (dec.rankerUsed ? 1 : 0)
        << " w_rank=" << dec.rankerWeight
        << " syz=" << (dec.syzygyUsed ? 1 : 0)
        << " chosen=" << dec.bestmove
        << " merged=" << dec.merged.size();
    return oss.str();
}

}  // namespace maxxen
