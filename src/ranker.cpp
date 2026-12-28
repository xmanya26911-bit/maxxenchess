#include "maxxen/ranker.hpp"

#include <algorithm>
#include <cmath>
#include <fstream>
#include <sstream>

namespace maxxen {

namespace {

constexpr int kV1Features = 28;
constexpr int kV2Features = 49;
constexpr double kLogisticK = 0.00368208;

double clampd(double x, double lo, double hi) {
    return std::max(lo, std::min(hi, x));
}

double expectedFromCpLocal(int cp) {
    double v = 1.0 / (1.0 + std::exp(-kLogisticK * static_cast<double>(cp)));
    return clampd(v, 0.0, 1.0);
}

double expectedFromLc0(const FusedCandidate& f) {
    if (f.lc0HasWdl) {
        return clampd(f.lc0Wdl[0] + 0.5 * f.lc0Wdl[1], 0.0, 1.0);
    }
    if (f.lc0HasMate) {
        if (f.lc0Mate > 0) return 1.0;
        if (f.lc0Mate < 0) return 0.0;
        return 0.5;
    }
    if (f.lc0HasCp) return expectedFromCpLocal(f.lc0Cp);
    return 0.5;
}

double sfPieceValue(chess::PieceType pt) {
    if (pt == chess::PieceType::PAWN) return 1.0;
    if (pt == chess::PieceType::KNIGHT || pt == chess::PieceType::BISHOP) return 3.0;
    if (pt == chess::PieceType::ROOK) return 5.0;
    if (pt == chess::PieceType::QUEEN) return 9.0;
    return 0.0;
}

double movedPieceValue(chess::PieceType pt) {
    if (pt == chess::PieceType::PAWN) return 1.0;
    if (pt == chess::PieceType::KNIGHT || pt == chess::PieceType::BISHOP) return 3.0;
    if (pt == chess::PieceType::ROOK) return 5.0;
    if (pt == chess::PieceType::QUEEN) return 9.0;
    if (pt == chess::PieceType::KING) return 10.0;
    return 0.0;
}

struct MoveStatic {
    double isCapture = 0.0;
    double isCheck = 0.0;
    double isCastle = 0.0;
    double isPromotion = 0.0;
    double isEp = 0.0;
    double captureValNorm = 0.0;
    double movedPieceValNorm = 0.0;
    double moveCenterNorm = 0.0;
};

MoveStatic computeMoveStatic(const chess::Board& board, const std::string& moveStr) {
    MoveStatic ms;
    if (moveStr.empty() || moveStr == "0000" || moveStr == "(none)") return ms;
    try {
        chess::Move m = chess::uci::uciToMove(board, moveStr);
        if (m == chess::Move::NO_MOVE || !board.isLegal(m)) return ms;
        bool ep = (m.typeOf() == chess::Move::ENPASSANT);
        bool castle = (m.typeOf() == chess::Move::CASTLING);
        bool promo = (m.typeOf() == chess::Move::PROMOTION);
        bool cap = board.isCapture(m);
        chess::Board after = board;
        after.makeMove(m);
        bool chk = after.inCheck();

        ms.isCapture = cap ? 1.0 : 0.0;
        ms.isCheck = chk ? 1.0 : 0.0;
        ms.isCastle = castle ? 1.0 : 0.0;
        ms.isPromotion = promo ? 1.0 : 0.0;
        ms.isEp = ep ? 1.0 : 0.0;

        if (cap) {
            double captured = 1.0;  // en passant captures a pawn
            if (!ep && !castle) {
                captured = sfPieceValue(board.at<chess::PieceType>(m.to()));
            }
            ms.captureValNorm = clampd(captured, 0.0, 9.0) / 9.0;
        }
        ms.movedPieceValNorm = clampd(movedPieceValue(board.at<chess::PieceType>(m.from())), 0.0, 10.0) / 10.0;
        int idx = m.to().index();
        double file = static_cast<double>(idx % 8);
        double rank = static_cast<double>(idx / 8);
        double cheb = std::max(std::abs(file - 3.5), std::abs(rank - 3.5));
        ms.moveCenterNorm = clampd(1.0 - cheb / 3.5, 0.0, 1.0);
    } catch (...) {
        // Leave zeroed for unparseable moves.
    }
    return ms;
}

bool hasFlag(const std::vector<std::string>& flags, const std::string& name) {
    return std::find(flags.begin(), flags.end(), name) != flags.end();
}

std::vector<std::string> splitComma(const std::string& s) {
    std::vector<std::string> out;
    std::string cur;
    for (char c : s) {
        if (c == ',') {
            out.push_back(cur);
            cur.clear();
        } else {
            cur.push_back(c);
        }
    }
    if (!cur.empty()) out.push_back(cur);
    return out;
}

const std::vector<std::string>& expectedFeatureNamesV1() {
    static const std::vector<std::string> names = {
        "ply_norm", "phase_opening", "phase_middlegame", "phase_endgame", "material_norm",
        "white_to_move", "in_check", "sf_rank_inv", "is_sf_top", "sf_cp_norm", "sf_has_cp",
        "sf_mate_norm", "sf_has_mate", "sf_wdl_win", "sf_wdl_draw", "sf_wdl_loss",
        "sf_pv_len_norm", "sf_depth_norm", "is_capture", "is_check", "is_castle",
        "is_promotion", "is_en_passant", "syz_has", "syz_wdl_norm", "syz_dtz_norm",
        "sf_rank_gap_norm", "sf_cp_minus_top_norm",
    };
    return names;
}

const std::vector<std::string>& expectedFeatureNamesV2() {
    static const std::vector<std::string> names = {
        "ply_norm", "phase_opening", "phase_middlegame", "phase_endgame", "phase_tactical",
        "material_norm", "white_to_move", "in_check", "total_pieces_norm",
        "in_sf", "sf_rank_inv", "is_sf_top", "sf_cp_norm", "sf_has_cp", "sf_mate_norm",
        "sf_has_mate", "sf_wdl_win", "sf_wdl_draw", "sf_wdl_loss", "sf_pv_len_norm",
        "sf_depth_norm", "sf_cp_minus_top_norm",
        "in_lc0", "lc0_rank_inv", "is_lc0_top", "lc0_cp_norm", "lc0_has_cp", "lc0_q",
        "lc0_q_minus_best_norm", "lc0_wdl_win", "lc0_wdl_draw", "lc0_wdl_loss",
        "lc0_visits_norm", "lc0_cp_minus_sf_cp_norm",
        "is_capture", "is_check", "is_castle", "is_promotion", "is_en_passant",
        "capture_val_norm", "moved_piece_val_norm", "move_center_norm",
        "syz_has", "syz_wdl_norm", "syz_dtz_norm",
        "sf_top_gap_norm", "engines_agree_top", "lc0_available", "candidate_count_norm",
    };
    return names;
}

bool computeV1Feature(const PositionFeatures& pos,
                      const std::string& positionClass,
                      const std::vector<FusedCandidate>& cands,
                      size_t ci,
                      std::vector<double>& x) {
    const double plyNorm = std::min(pos.ply, 120) / 120.0;
    const double phaseOpening = (positionClass == "opening") ? 1.0 : 0.0;
    const double phaseMid = (positionClass == "middlegame") ? 1.0 : 0.0;
    const double phaseEnd = (positionClass == "endgame") ? 1.0 : 0.0;
    const double materialNorm = pos.nonPawnMaterial / 62.0;
    const double whiteToMove = pos.whiteToMove ? 1.0 : 0.0;
    const double inCheck = pos.inCheck ? 1.0 : 0.0;

    bool haveTopSfCp = false;
    double topSfCp = 0.0;
    for (const auto& c : cands) {
        if (c.inSf && c.sfRank == 1 && c.sfHasCp) {
            topSfCp = static_cast<double>(c.sfCp);
            haveTopSfCp = true;
            break;
        }
    }

    const auto& c = cands[ci];
    const int sfRank = c.inSf ? std::max(1, c.sfRank) : 6;
    const bool hasCp = c.inSf && c.sfHasCp;
    const double sfCp = hasCp ? static_cast<double>(c.sfCp) : 0.0;
    const bool hasMate = c.inSf && c.sfHasMate;
    const double sfMate = hasMate ? static_cast<double>(c.sfMate) : 0.0;
    double w = 0.5, d = 0.5, l = 0.5;
    if (c.inSf && c.sfHasWdl) {
        w = c.sfWdl[0];
        d = c.sfWdl[1];
        l = c.sfWdl[2];
    }
    const double pvLenNorm = std::min<double>(c.inSf ? static_cast<double>(c.sfPv.size()) : 0.0, 12.0) / 12.0;
    const double depthNorm = std::min<double>(c.inSf ? static_cast<double>(c.sfDepth) : 0.0, 30.0) / 30.0;
    const double isCap = hasFlag(c.tacticalFlags, "capture") ? 1.0 : 0.0;
    const double isChk = hasFlag(c.tacticalFlags, "check") ? 1.0 : 0.0;
    const double isCastle = hasFlag(c.tacticalFlags, "castle") ? 1.0 : 0.0;
    const double isPromo = hasFlag(c.tacticalFlags, "promotion") ? 1.0 : 0.0;
    const double isEp = hasFlag(c.tacticalFlags, "enpassant") ? 1.0 : 0.0;
    const double cpMinusTop = (hasCp && haveTopSfCp)
                                  ? clampd(sfCp - topSfCp, -500.0, 500.0) / 500.0
                                  : 0.0;

    x.assign(kV1Features, 0.0);
    x[0] = plyNorm;
    x[1] = phaseOpening;
    x[2] = phaseMid;
    x[3] = phaseEnd;
    x[4] = materialNorm;
    x[5] = whiteToMove;
    x[6] = inCheck;
    x[7] = 1.0 / static_cast<double>(sfRank);
    x[8] = (sfRank == 1 && c.inSf) ? 1.0 : 0.0;
    x[9] = hasCp ? clampd(sfCp, -1000.0, 1000.0) / 1000.0 : 0.0;
    x[10] = hasCp ? 1.0 : 0.0;
    x[11] = hasMate ? clampd(sfMate, -10.0, 10.0) / 10.0 : 0.0;
    x[12] = hasMate ? 1.0 : 0.0;
    x[13] = w;
    x[14] = d;
    x[15] = l;
    x[16] = pvLenNorm;
    x[17] = depthNorm;
    x[18] = isCap;
    x[19] = isChk;
    x[20] = isCastle;
    x[21] = isPromo;
    x[22] = isEp;
    x[23] = c.syzHas ? 1.0 : 0.0;
    x[24] = c.syzHas ? clampd(static_cast<double>(c.syzWdl) / 2.0, -1.0, 1.0) : 0.0;
    x[25] = c.syzHas ? clampd(static_cast<double>(c.syzDtz), -50.0, 50.0) / 50.0 : 0.0;
    x[26] = std::min<double>(sfRank - 1, 4.0) / 4.0;
    x[27] = cpMinusTop;
    return true;
}

bool computeV2Feature(const PositionFeatures& pos,
                      const std::string& positionClass,
                      const std::vector<FusedCandidate>& cands,
                      size_t ci,
                      std::vector<double>& x) {
    bool haveTopSfCp = false;
    double topSfCp = 0.0;
    bool haveSecondSfCp = false;
    double secondSfCp = 0.0;
    int secondSfRank = 1000000;
    std::string sfTopMove;
    std::string lc0TopMove;
    double bestLc0Q = 0.5;
    bool haveLc0 = false;

    for (const auto& c : cands) {
        if (c.inSf) {
            if (c.sfRank == 1) {
                if (sfTopMove.empty()) sfTopMove = c.move;
                if (c.sfHasCp) {
                    topSfCp = static_cast<double>(c.sfCp);
                    haveTopSfCp = true;
                }
            } else if (c.sfRank > 1 && c.sfRank < secondSfRank) {
                secondSfRank = c.sfRank;
                if (c.sfHasCp) {
                    secondSfCp = static_cast<double>(c.sfCp);
                    haveSecondSfCp = true;
                }
            }
        }
        if (c.inLc0) {
            haveLc0 = true;
            double q = expectedFromLc0(c);
            if (c.lc0Rank == 1 && lc0TopMove.empty()) lc0TopMove = c.move;
            if (q > bestLc0Q || !haveLc0) bestLc0Q = q;
        }
    }
    // Ensure bestLc0Q is max across Lc0 candidates even if all are below 0.5.
    if (haveLc0) {
        bool first = true;
        double mx = 0.0;
        for (const auto& c : cands) {
            if (!c.inLc0) continue;
            double q = expectedFromLc0(c);
            if (first || q > mx) {
                mx = q;
                first = false;
            }
        }
        bestLc0Q = mx;
    }

    const auto& c = cands[ci];
    const double plyNorm = std::min(pos.ply, 120) / 120.0;
    const double phaseOpening = (positionClass == "opening") ? 1.0 : 0.0;
    const double phaseMid = (positionClass == "middlegame") ? 1.0 : 0.0;
    const double phaseEnd = (positionClass == "endgame") ? 1.0 : 0.0;
    const double phaseTactical = (positionClass == "tactical") ? 1.0 : 0.0;
    const double materialNorm = pos.nonPawnMaterial / 62.0;
    const double whiteToMove = pos.whiteToMove ? 1.0 : 0.0;
    const double inCheck = pos.inCheck ? 1.0 : 0.0;
    const double totalPiecesNorm = pos.totalPieces / 32.0;

    const bool inSf = c.inSf;
    const int sfRank = inSf ? std::max(1, c.sfRank) : 6;
    const bool hasCp = inSf && c.sfHasCp;
    const double sfCp = hasCp ? static_cast<double>(c.sfCp) : 0.0;
    const bool hasMate = inSf && c.sfHasMate;
    const double sfMate = hasMate ? static_cast<double>(c.sfMate) : 0.0;
    double sfW = 0.5, sfD = 0.5, sfL = 0.5;
    if (inSf && c.sfHasWdl) {
        sfW = c.sfWdl[0];
        sfD = c.sfWdl[1];
        sfL = c.sfWdl[2];
    }
    const double sfPvLenNorm = inSf ? std::min<double>(static_cast<double>(c.sfPv.size()), 12.0) / 12.0 : 0.0;
    const double sfDepthNorm = inSf ? std::min<double>(static_cast<double>(c.sfDepth), 30.0) / 30.0 : 0.0;
    const double sfCpMinusTop = (hasCp && haveTopSfCp)
                                    ? clampd(sfCp - topSfCp, -500.0, 500.0) / 500.0
                                    : 0.0;

    const bool inLc0 = c.inLc0;
    const int lc0Rank = inLc0 ? std::max(1, c.lc0Rank) : 6;
    const bool lc0HasCp = inLc0 && c.lc0HasCp;
    const double lc0Cp = lc0HasCp ? static_cast<double>(c.lc0Cp) : 0.0;
    const double lc0Q = inLc0 ? expectedFromLc0(c) : 0.5;
    const double lc0QMinusBest = inLc0 ? clampd(lc0Q - bestLc0Q, -1.0, 1.0) : 0.0;
    double lc0W = 0.5, lc0D = 0.5, lc0L = 0.5;
    if (inLc0 && c.lc0HasWdl) {
        lc0W = c.lc0Wdl[0];
        lc0D = c.lc0Wdl[1];
        lc0L = c.lc0Wdl[2];
    }
    double lc0VisitsNorm = 0.0;
    if (inLc0 && c.lc0Visits > 0) {
        lc0VisitsNorm = clampd(std::log10(1.0 + static_cast<double>(c.lc0Visits)) / 3.5, 0.0, 1.0);
    }
    const double lc0MinusSfCp = (lc0HasCp && hasCp)
                                    ? clampd(lc0Cp - sfCp, -800.0, 800.0) / 800.0
                                    : 0.0;

    MoveStatic ms = computeMoveStatic(pos.board, c.move);

    const double syzHas = c.syzHas ? 1.0 : 0.0;
    const double syzWdlNorm = c.syzHas ? clampd(static_cast<double>(c.syzWdl) / 2.0, -1.0, 1.0) : 0.0;
    const double syzDtzNorm = c.syzHas ? clampd(static_cast<double>(c.syzDtz), -50.0, 50.0) / 50.0 : 0.0;

    const double sfTopGapNorm = (haveTopSfCp && haveSecondSfCp)
                                    ? clampd(topSfCp - secondSfCp, 0.0, 400.0) / 400.0
                                    : 0.0;
    const double enginesAgreeTop =
        (!sfTopMove.empty() && !lc0TopMove.empty() && sfTopMove == lc0TopMove) ? 1.0 : 0.0;
    const double lc0Available = haveLc0 ? 1.0 : 0.0;
    const double candidateCountNorm = std::min<double>(static_cast<double>(cands.size()), 8.0) / 8.0;

    x.assign(kV2Features, 0.0);
    x[0] = plyNorm;
    x[1] = phaseOpening;
    x[2] = phaseMid;
    x[3] = phaseEnd;
    x[4] = phaseTactical;
    x[5] = materialNorm;
    x[6] = whiteToMove;
    x[7] = inCheck;
    x[8] = totalPiecesNorm;
    x[9] = inSf ? 1.0 : 0.0;
    x[10] = inSf ? (1.0 / static_cast<double>(sfRank)) : 0.0;
    x[11] = (inSf && sfRank == 1) ? 1.0 : 0.0;
    x[12] = hasCp ? clampd(sfCp, -1000.0, 1000.0) / 1000.0 : 0.0;
    x[13] = hasCp ? 1.0 : 0.0;
    x[14] = hasMate ? clampd(sfMate, -10.0, 10.0) / 10.0 : 0.0;
    x[15] = hasMate ? 1.0 : 0.0;
    x[16] = sfW;
    x[17] = sfD;
    x[18] = sfL;
    x[19] = sfPvLenNorm;
    x[20] = sfDepthNorm;
    x[21] = sfCpMinusTop;
    x[22] = inLc0 ? 1.0 : 0.0;
    x[23] = inLc0 ? (1.0 / static_cast<double>(lc0Rank)) : 0.0;
    x[24] = (inLc0 && lc0Rank == 1) ? 1.0 : 0.0;
    x[25] = lc0HasCp ? clampd(lc0Cp, -1000.0, 1000.0) / 1000.0 : 0.0;
    x[26] = lc0HasCp ? 1.0 : 0.0;
    x[27] = lc0Q;
    x[28] = lc0QMinusBest;
    x[29] = lc0W;
    x[30] = lc0D;
    x[31] = lc0L;
    x[32] = lc0VisitsNorm;
    x[33] = lc0MinusSfCp;
    x[34] = ms.isCapture;
    x[35] = ms.isCheck;
    x[36] = ms.isCastle;
    x[37] = ms.isPromotion;
    x[38] = ms.isEp;
    x[39] = ms.captureValNorm;
    x[40] = ms.movedPieceValNorm;
    x[41] = ms.moveCenterNorm;
    x[42] = syzHas;
    x[43] = syzWdlNorm;
    x[44] = syzDtzNorm;
    x[45] = sfTopGapNorm;
    x[46] = enginesAgreeTop;
    x[47] = lc0Available;
    x[48] = candidateCountNorm;
    return true;
}

}  // namespace

bool RankerModel::load(const std::string& path, std::string& err) {
    loaded_ = false;
    version_ = 0;
    path_ = path;
    std::ifstream in(path);
    if (!in.is_open()) {
        err = "cannot open ranker model: " + path;
        return false;
    }

    std::string tag;
    int version = 0;
    if (!(in >> tag >> version) || tag != "MAXXENRANKER") {
        err = "invalid ranker header (expected MAXXENRANKER 1|2)";
        return false;
    }
    if (version != 1 && version != 2) {
        err = "unsupported ranker version " + std::to_string(version);
        return false;
    }
    std::string key;
    if (!(in >> key >> inputDim_) || key != "input_dim" || inputDim_ <= 0) {
        err = "invalid input_dim in ranker model";
        return false;
    }
    if (!(in >> key >> hiddenDim_) || key != "hidden_dim" || hiddenDim_ <= 0) {
        err = "invalid hidden_dim in ranker model";
        return false;
    }
    const int expectedDim = (version == 1) ? kV1Features : kV2Features;
    if (inputDim_ != expectedDim) {
        err = "unsupported ranker feature dim " + std::to_string(inputDim_) +
              " for version " + std::to_string(version) + " (expected " + std::to_string(expectedDim) + ")";
        return false;
    }
    std::string featCsv;
    if (!(in >> key >> featCsv) || key != "features") {
        err = "missing features line in ranker model";
        return false;
    }
    features_ = splitComma(featCsv);
    if (static_cast<int>(features_.size()) != inputDim_) {
        err = "feature name count mismatch in ranker model";
        return false;
    }
    const auto& expectedNames = (version == 1) ? expectedFeatureNamesV1() : expectedFeatureNamesV2();
    if (features_ != expectedNames) {
        err = "feature name schema mismatch for ranker version " + std::to_string(version);
        return false;
    }

    auto readDoubles = [&](const std::string& expectedKey, size_t n, std::vector<double>& dst) -> bool {
        std::string k;
        if (!(in >> k) || k != expectedKey) return false;
        dst.resize(n);
        for (size_t i = 0; i < n; ++i) {
            if (!(in >> dst[i]) || !std::isfinite(dst[i])) return false;
        }
        return true;
    };

    if (!readDoubles("W1", static_cast<size_t>(inputDim_) * static_cast<size_t>(hiddenDim_), W1_)) {
        err = "invalid W1 weights in ranker model";
        return false;
    }
    if (!readDoubles("b1", static_cast<size_t>(hiddenDim_), b1_)) {
        err = "invalid b1 weights in ranker model";
        return false;
    }
    if (!readDoubles("W2", static_cast<size_t>(hiddenDim_), W2_)) {
        err = "invalid W2 weights in ranker model";
        return false;
    }
    if (!readDoubles("b2", 1, b2_)) {
        err = "invalid b2 weights in ranker model";
        return false;
    }

    version_ = version;
    loaded_ = true;
    return true;
}

bool RankerModel::scoreCandidates(const PositionFeatures& pos,
                                  const std::string& positionClass,
                                  const std::vector<FusedCandidate>& cands,
                                  std::vector<double>& logits) const {
    if (!loaded_) return false;
    logits.assign(cands.size(), 0.0);
    if (cands.empty()) return true;

    std::vector<double> x;
    std::vector<double> a1(static_cast<size_t>(hiddenDim_), 0.0);

    for (size_t ci = 0; ci < cands.size(); ++ci) {
        if (version_ == 1) {
            computeV1Feature(pos, positionClass, cands, ci, x);
        } else if (version_ == 2) {
            computeV2Feature(pos, positionClass, cands, ci, x);
        } else {
            return false;
        }
        for (int j = 0; j < hiddenDim_; ++j) {
            double z = b1_[static_cast<size_t>(j)];
            for (int i = 0; i < inputDim_; ++i) {
                z += W1_[static_cast<size_t>(i) * static_cast<size_t>(hiddenDim_) + static_cast<size_t>(j)] *
                     x[static_cast<size_t>(i)];
            }
            a1[static_cast<size_t>(j)] = std::max(0.0, z);
        }
        double logit = b2_[0];
        for (int j = 0; j < hiddenDim_; ++j) {
            logit += W2_[static_cast<size_t>(j)] * a1[static_cast<size_t>(j)];
        }
        if (!std::isfinite(logit)) return false;
        logits[ci] = logit;
    }
    return true;
}

}  // namespace maxxen
