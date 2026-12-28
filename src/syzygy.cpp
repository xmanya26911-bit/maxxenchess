#include "maxxen/syzygy.hpp"

extern "C" {
#include "tbprobe.h"
}

namespace maxxen {

namespace {

unsigned epSquareFor(const chess::Board& board) {
    chess::Square ep = board.enpassantSq();
    if (ep == chess::Square::NO_SQ) return 0u;
    return static_cast<unsigned>(ep.index());
}

bool probeDirect(const chess::Board& board, unsigned& wdlRaw) {
    if (!board.castlingRights().isEmpty()) return false;
    uint64_t white = board.us(chess::Color::WHITE).getBits();
    uint64_t black = board.us(chess::Color::BLACK).getBits();
    uint64_t kings = board.pieces(chess::PieceType::KING).getBits();
    uint64_t queens = board.pieces(chess::PieceType::QUEEN).getBits();
    uint64_t rooks = board.pieces(chess::PieceType::ROOK).getBits();
    uint64_t bishops = board.pieces(chess::PieceType::BISHOP).getBits();
    uint64_t knights = board.pieces(chess::PieceType::KNIGHT).getBits();
    uint64_t pawns = board.pieces(chess::PieceType::PAWN).getBits();
    bool whiteToMove = (board.sideToMove() == chess::Color::WHITE);
    unsigned res = tb_probe_wdl(white, black, kings, queens, rooks, bishops, knights, pawns,
                                0u, 0u, epSquareFor(board), whiteToMove);
    if (res == TB_RESULT_FAILED) return false;
    wdlRaw = res;
    return true;
}

unsigned dtzRaw(const chess::Board& board) {
    uint64_t white = board.us(chess::Color::WHITE).getBits();
    uint64_t black = board.us(chess::Color::BLACK).getBits();
    uint64_t kings = board.pieces(chess::PieceType::KING).getBits();
    uint64_t queens = board.pieces(chess::PieceType::QUEEN).getBits();
    uint64_t rooks = board.pieces(chess::PieceType::ROOK).getBits();
    uint64_t bishops = board.pieces(chess::PieceType::BISHOP).getBits();
    uint64_t knights = board.pieces(chess::PieceType::KNIGHT).getBits();
    uint64_t pawns = board.pieces(chess::PieceType::PAWN).getBits();
    bool whiteToMove = (board.sideToMove() == chess::Color::WHITE);
    unsigned res = tb_probe_root(white, black, kings, queens, rooks, bishops, knights, pawns,
                                 board.halfMoveClock(), 0u, epSquareFor(board), whiteToMove,
                                 nullptr);
    if (res == TB_RESULT_FAILED || res == TB_RESULT_CHECKMATE || res == TB_RESULT_STALEMATE) {
        return 0u;
    }
    return TB_GET_DTZ(res);
}

}  // namespace

SyzygyTablebase::~SyzygyTablebase() {
    free();
}

bool SyzygyTablebase::init(const std::string& path) {
    free();
    path_ = path;
    if (path.empty()) {
        return false;
    }
    tb_init(path.c_str());
    maxPieces_ = TB_LARGEST;
    active_ = (maxPieces_ > 0);
    return active_;
}

void SyzygyTablebase::free() {
    if (active_) {
        tb_free();
    }
    active_ = false;
    maxPieces_ = 0;
}

bool SyzygyTablebase::probeWdl(const chess::Board& board, int& wdlStm) const {
    if (!active_ || static_cast<unsigned>(board.occ().count()) > maxPieces_) return false;
    unsigned raw = 0;
    if (!probeDirect(board, raw)) return false;
    // Fathom raw: 0 loss, 1 blessed loss, 2 draw, 3 cursed win, 4 win.
    wdlStm = static_cast<int>(raw) - 2;
    return true;
}

bool SyzygyTablebase::probeAfterMove(const chess::Board& board,
                                     const chess::Move& move,
                                     int& wdlMover,
                                     int* dtzMover) const {
    if (!active_ || !board.isLegal(move)) return false;
    chess::Board after = board;
    after.makeMove(move);
    if (static_cast<unsigned>(after.occ().count()) > maxPieces_ || !after.castlingRights().isEmpty()) {
        return false;
    }
    if (after.isInsufficientMaterial()) {
        wdlMover = 0;
        if (dtzMover) *dtzMover = 0;
        return true;
    }
    if (!chess::movegen::anylegalmoves(after)) {
        if (after.inCheck()) {
            wdlMover = 2;
            if (dtzMover) *dtzMover = 0;
        } else {
            wdlMover = 0;
            if (dtzMover) *dtzMover = 0;
        }
        return true;
    }
    unsigned raw = 0;
    if (!probeDirect(after, raw)) return false;
    int wdlOpponent = static_cast<int>(raw) - 2;
    wdlMover = -wdlOpponent;
    if (dtzMover) {
        unsigned absDtz = dtzRaw(after);
        if (wdlOpponent > 0) *dtzMover = -static_cast<int>(absDtz);
        else if (wdlOpponent < 0) *dtzMover = static_cast<int>(absDtz);
        else *dtzMover = 0;
    }
    return true;
}

}  // namespace maxxen
