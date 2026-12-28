#!/usr/bin/env python3
"""Shared feature extraction, Level-2 heuristic simulation, and ranker I/O for MAXXEN 1.0.0.

Feature definitions must stay bit-for-bit consistent with src/ranker.cpp.
"""
from __future__ import annotations

import math
from pathlib import Path

import chess

K_LOGISTIC = 0.00368208

FEATURE_NAMES_V1 = [
    "ply_norm",
    "phase_opening",
    "phase_middlegame",
    "phase_endgame",
    "material_norm",
    "white_to_move",
    "in_check",
    "sf_rank_inv",
    "is_sf_top",
    "sf_cp_norm",
    "sf_has_cp",
    "sf_mate_norm",
    "sf_has_mate",
    "sf_wdl_win",
    "sf_wdl_draw",
    "sf_wdl_loss",
    "sf_pv_len_norm",
    "sf_depth_norm",
    "is_capture",
    "is_check",
    "is_castle",
    "is_promotion",
    "is_en_passant",
    "syz_has",
    "syz_wdl_norm",
    "syz_dtz_norm",
    "sf_rank_gap_norm",
    "sf_cp_minus_top_norm",
]

FEATURE_NAMES_V2 = [
    "ply_norm",
    "phase_opening",
    "phase_middlegame",
    "phase_endgame",
    "phase_tactical",
    "material_norm",
    "white_to_move",
    "in_check",
    "total_pieces_norm",
    "in_sf",
    "sf_rank_inv",
    "is_sf_top",
    "sf_cp_norm",
    "sf_has_cp",
    "sf_mate_norm",
    "sf_has_mate",
    "sf_wdl_win",
    "sf_wdl_draw",
    "sf_wdl_loss",
    "sf_pv_len_norm",
    "sf_depth_norm",
    "sf_cp_minus_top_norm",
    "in_lc0",
    "lc0_rank_inv",
    "is_lc0_top",
    "lc0_cp_norm",
    "lc0_has_cp",
    "lc0_q",
    "lc0_q_minus_best_norm",
    "lc0_wdl_win",
    "lc0_wdl_draw",
    "lc0_wdl_loss",
    "lc0_visits_norm",
    "lc0_cp_minus_sf_cp_norm",
    "is_capture",
    "is_check",
    "is_castle",
    "is_promotion",
    "is_en_passant",
    "capture_val_norm",
    "moved_piece_val_norm",
    "move_center_norm",
    "syz_has",
    "syz_wdl_norm",
    "syz_dtz_norm",
    "sf_top_gap_norm",
    "engines_agree_top",
    "lc0_available",
    "candidate_count_norm",
]

PIECE_NON_PAWN_VAL = {chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9}
PIECE_FULL_VAL = {
    chess.PAWN: 1.0,
    chess.KNIGHT: 3.0,
    chess.BISHOP: 3.0,
    chess.ROOK: 5.0,
    chess.QUEEN: 9.0,
    chess.KING: 10.0,
}


def clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def expected_from_cp(cp: int) -> float:
    v = 1.0 / (1.0 + math.exp(-K_LOGISTIC * float(cp)))
    return clamp(v, 0.0, 1.0)


def cp_from_expected(exp_score: float) -> float:
    e = max(0.0005, min(0.9995, float(exp_score)))
    cp = math.log(e / (1.0 - e)) / K_LOGISTIC
    return clamp(cp, -3000.0, 3000.0)


def non_pawn_material(board: chess.Board) -> int:
    total = 0
    for pt, val in PIECE_NON_PAWN_VAL.items():
        total += (len(board.pieces(pt, chess.WHITE)) + len(board.pieces(pt, chess.BLACK))) * val
    return total


def ply_of(board: chess.Board) -> int:
    return (board.fullmove_number - 1) * 2 + (0 if board.turn == chess.WHITE else 1)


def is_in_sf(c: dict) -> bool:
    if "in_sf" in c:
        return bool(c["in_sf"])
    return c.get("sf_rank") is not None


def is_in_lc0(c: dict) -> bool:
    if "in_lc0" in c:
        return bool(c["in_lc0"])
    return c.get("lc0_rank") is not None


def expected_from_sf_fields(c: dict) -> float:
    if c.get("sf_mate") is not None:
        m = int(c["sf_mate"])
        if m > 0:
            return 1.0
        if m < 0:
            return 0.0
        return 0.5
    if c.get("sf_cp") is not None:
        return expected_from_cp(int(c["sf_cp"]))
    return 0.5


def expected_from_lc0_fields(c: dict) -> float:
    w = c.get("lc0_wdl")
    if w is not None and len(w) >= 3:
        return clamp(float(w[0]) + 0.5 * float(w[1]), 0.0, 1.0)
    if c.get("lc0_mate") is not None:
        m = int(c["lc0_mate"])
        if m > 0:
            return 1.0
        if m < 0:
            return 0.0
        return 0.5
    if c.get("lc0_cp") is not None:
        return expected_from_cp(int(c["lc0_cp"]))
    return 0.5


def move_static(board: chess.Board, move_uci: str) -> tuple[float, ...]:
    """Returns (is_cap, chk, castle, promo, ep, cap_val_norm, moved_val_norm, center_norm)."""
    try:
        mv = chess.Move.from_uci(move_uci)
        if mv not in board.legal_moves:
            return (0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
        is_ep = board.is_en_passant(mv)
        is_cap = board.is_capture(mv)
        is_castle = board.is_castling(mv)
        is_promo = mv.promotion is not None
        b2 = board.copy(stack=False)
        b2.push(mv)
        is_chk = b2.is_check()

        cap_val_norm = 0.0
        if is_cap:
            if is_ep:
                captured_val = 1.0
            else:
                p = board.piece_at(mv.to_square)
                captured_val = PIECE_FULL_VAL.get(p.piece_type, 0.0) if p is not None else 0.0
            cap_val_norm = clamp(captured_val, 0.0, 9.0) / 9.0
        mover = board.piece_at(mv.from_square)
        moved_val = PIECE_FULL_VAL.get(mover.piece_type, 0.0) if mover is not None else 0.0
        moved_val_norm = clamp(moved_val, 0.0, 10.0) / 10.0
        f = float(chess.square_file(mv.to_square))
        r = float(chess.square_rank(mv.to_square))
        cheb = max(abs(f - 3.5), abs(r - 3.5))
        center_norm = clamp(1.0 - cheb / 3.5, 0.0, 1.0)
        return (
            1.0 if is_cap else 0.0,
            1.0 if is_chk else 0.0,
            1.0 if is_castle else 0.0,
            1.0 if is_promo else 0.0,
            1.0 if is_ep else 0.0,
            cap_val_norm,
            moved_val_norm,
            center_norm,
        )
    except Exception:
        return (0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)


def sf_top_and_second(cands: list[dict]) -> tuple[dict | None, dict | None]:
    sf_top = None
    sf_second = None
    second_rank = 10**9
    for c in cands:
        if not is_in_sf(c):
            continue
        r = int(c.get("sf_rank") or 1)
        if r == 1 and sf_top is None:
            sf_top = c
        elif r > 1 and r < second_rank:
            second_rank = r
            sf_second = c
    return sf_top, sf_second


def derive_position_class(board: chess.Board, cands: list[dict]) -> str:
    """Matches C++ fuseCandidates position classification (default thresholds 90/40/300)."""
    sf_top, sf_second = sf_top_and_second(cands)
    sf_best_exp = expected_from_sf_fields(sf_top) if sf_top is not None else 0.5
    sf_top_has_mate = (
        sf_top is not None and sf_top.get("sf_mate") is not None and int(sf_top["sf_mate"]) != 0
    )
    tactical = bool(sf_top_has_mate)
    if sf_top is not None and sf_second is not None:
        sf_second_exp = expected_from_sf_fields(sf_second)
        margin = cp_from_expected(sf_best_exp) - cp_from_expected(sf_second_exp)
        if margin >= 90.0:
            tactical = True
        cap, chk, _castle, promo, _ep, *rest = move_static(board, sf_top["move_uci"])
        top_forcing = (cap > 0.0) or (chk > 0.0) or (promo > 0.0)
        if top_forcing and margin >= 40.0:
            tactical = True
    if tactical:
        return "tactical"
    if board.fullmove_number <= 8:
        return "opening"
    if non_pawn_material(board) <= 13:
        return "endgame"
    return "middlegame"


def record_features_v1(rec: dict):
    import numpy as np

    board = chess.Board(rec["fen"])
    ply_norm = min(ply_of(board), 120) / 120.0
    phase = rec.get("phase", "middlegame")
    phase_opening = 1.0 if phase == "opening" else 0.0
    phase_mid = 1.0 if phase == "middlegame" else 0.0
    phase_end = 1.0 if phase == "endgame" else 0.0
    material_norm = non_pawn_material(board) / 62.0
    white_to_move = 1.0 if board.turn == chess.WHITE else 0.0
    in_check = 1.0 if board.is_check() else 0.0

    cands = rec["candidates"]
    top_sf_cp = None
    for c in cands:
        if is_in_sf(c) and int(c.get("sf_rank") or 0) == 1 and c.get("sf_cp") is not None:
            top_sf_cp = float(c["sf_cp"])
            break

    rows = []
    for c in cands:
        in_sf = is_in_sf(c)
        sf_rank = int(c.get("sf_rank") or 1) if in_sf else 6
        sf_rank = max(1, sf_rank)
        sf_cp = c.get("sf_cp") if in_sf else None
        sf_mate = c.get("sf_mate") if in_sf else None
        sf_wdl = c.get("sf_wdl") if in_sf else None
        if sf_wdl:
            w, d, l = float(sf_wdl[0]), float(sf_wdl[1]), float(sf_wdl[2])
        else:
            w = d = l = 0.5
        cap, chk, castle, promo, ep, *_ = move_static(board, c["move_uci"])
        syz_wdl = c.get("syzygy_wdl")
        syz_dtz = c.get("syzygy_dtz")
        cp_minus_top = 0.0
        if sf_cp is not None and top_sf_cp is not None:
            cp_minus_top = clamp(float(sf_cp) - top_sf_cp, -500.0, 500.0) / 500.0
        row = [
            ply_norm,
            phase_opening,
            phase_mid,
            phase_end,
            material_norm,
            white_to_move,
            in_check,
            1.0 / sf_rank,
            1.0 if (sf_rank == 1 and in_sf) else 0.0,
            clamp(float(sf_cp), -1000.0, 1000.0) / 1000.0 if sf_cp is not None else 0.0,
            1.0 if sf_cp is not None else 0.0,
            clamp(float(sf_mate), -10.0, 10.0) / 10.0 if sf_mate is not None else 0.0,
            1.0 if sf_mate is not None else 0.0,
            w,
            d,
            l,
            min(len(c.get("sf_pv") or []), 12) / 12.0 if in_sf else 0.0,
            min(int(c.get("sf_depth") or 0), 30) / 30.0 if in_sf else 0.0,
            cap,
            chk,
            castle,
            promo,
            ep,
            1.0 if syz_wdl is not None else 0.0,
            clamp(float(syz_wdl) / 2.0, -1.0, 1.0) if syz_wdl is not None else 0.0,
            clamp(float(syz_dtz or 0.0), -50.0, 50.0) / 50.0 if syz_wdl is not None else 0.0,
            min(sf_rank - 1, 4) / 4.0,
            cp_minus_top,
        ]
        rows.append(row)
    return np.array(rows, dtype=np.float64)


def record_features_v2(rec: dict):
    import numpy as np

    board = chess.Board(rec["fen"])
    cands = rec["candidates"]
    position_class = derive_position_class(board, cands)

    ply_norm = min(ply_of(board), 120) / 120.0
    phase_opening = 1.0 if position_class == "opening" else 0.0
    phase_mid = 1.0 if position_class == "middlegame" else 0.0
    phase_end = 1.0 if position_class == "endgame" else 0.0
    phase_tactical = 1.0 if position_class == "tactical" else 0.0
    material_norm = non_pawn_material(board) / 62.0
    white_to_move = 1.0 if board.turn == chess.WHITE else 0.0
    in_check = 1.0 if board.is_check() else 0.0
    total_pieces_norm = len(board.piece_map()) / 32.0

    have_top_sf_cp = False
    top_sf_cp = 0.0
    second_sf_rank = 10**9
    have_second_sf_cp = False
    second_sf_cp = 0.0
    sf_top_move = ""
    lc0_top_move = ""
    have_lc0 = False
    lc0_qs = []
    for c in cands:
        if is_in_sf(c):
            r = max(1, int(c.get("sf_rank") or 1))
            if r == 1:
                if not sf_top_move:
                    sf_top_move = c["move_uci"]
                if c.get("sf_cp") is not None and not have_top_sf_cp:
                    top_sf_cp = float(c["sf_cp"])
                    have_top_sf_cp = True
            elif r > 1 and r < second_sf_rank:
                second_sf_rank = r
                if c.get("sf_cp") is not None:
                    second_sf_cp = float(c["sf_cp"])
                    have_second_sf_cp = True
                else:
                    have_second_sf_cp = False
        if is_in_lc0(c):
            have_lc0 = True
            if int(c.get("lc0_rank") or 0) == 1 and not lc0_top_move:
                lc0_top_move = c["move_uci"]
            lc0_qs.append(expected_from_lc0_fields(c))

    best_lc0_q = max(lc0_qs) if lc0_qs else 0.5
    sf_top_gap_norm = (
        clamp(top_sf_cp - second_sf_cp, 0.0, 400.0) / 400.0
        if (have_top_sf_cp and have_second_sf_cp)
        else 0.0
    )
    engines_agree_top = 1.0 if (sf_top_move and lc0_top_move and sf_top_move == lc0_top_move) else 0.0
    lc0_available = 1.0 if have_lc0 else 0.0
    candidate_count_norm = min(len(cands), 8) / 8.0

    rows = []
    for c in cands:
        in_sf = is_in_sf(c)
        sf_rank = max(1, int(c.get("sf_rank") or 1)) if in_sf else 6
        sf_cp = c.get("sf_cp") if in_sf else None
        sf_mate = c.get("sf_mate") if in_sf else None
        sf_wdl = c.get("sf_wdl") if in_sf else None
        if sf_wdl:
            sf_w, sf_d, sf_l = float(sf_wdl[0]), float(sf_wdl[1]), float(sf_wdl[2])
        else:
            sf_w = sf_d = sf_l = 0.5
        sf_pv_len_norm = min(len(c.get("sf_pv") or []), 12) / 12.0 if in_sf else 0.0
        sf_depth_norm = min(int(c.get("sf_depth") or 0), 30) / 30.0 if in_sf else 0.0
        sf_cp_minus_top = (
            clamp(float(sf_cp) - top_sf_cp, -500.0, 500.0) / 500.0
            if (sf_cp is not None and have_top_sf_cp)
            else 0.0
        )

        in_lc0 = is_in_lc0(c)
        lc0_rank = max(1, int(c.get("lc0_rank") or 1)) if in_lc0 else 6
        lc0_cp = c.get("lc0_cp") if in_lc0 else None
        lc0_q = expected_from_lc0_fields(c) if in_lc0 else 0.5
        lc0_q_minus_best = clamp(lc0_q - best_lc0_q, -1.0, 1.0) if in_lc0 else 0.0
        lc0_wdl = c.get("lc0_wdl") if in_lc0 else None
        if lc0_wdl:
            lc0_w, lc0_d, lc0_l = float(lc0_wdl[0]), float(lc0_wdl[1]), float(lc0_wdl[2])
        else:
            lc0_w = lc0_d = lc0_l = 0.5
        lc0_visits = int(c.get("lc0_visits") or 0) if in_lc0 else 0
        lc0_visits_norm = (
            clamp(math.log10(1.0 + lc0_visits) / 3.5, 0.0, 1.0) if (in_lc0 and lc0_visits > 0) else 0.0
        )
        lc0_minus_sf_cp = (
            clamp(float(lc0_cp) - float(sf_cp), -800.0, 800.0) / 800.0
            if (in_lc0 and lc0_cp is not None and in_sf and sf_cp is not None)
            else 0.0
        )

        cap, chk, castle, promo, ep, cap_val, moved_val, center_norm = move_static(board, c["move_uci"])
        syz_wdl = c.get("syzygy_wdl")
        syz_dtz = c.get("syzygy_dtz")
        syz_has = 1.0 if syz_wdl is not None else 0.0
        syz_wdl_norm = clamp(float(syz_wdl) / 2.0, -1.0, 1.0) if syz_wdl is not None else 0.0
        syz_dtz_norm = clamp(float(syz_dtz or 0.0), -50.0, 50.0) / 50.0 if syz_wdl is not None else 0.0

        rows.append([
            ply_norm,
            phase_opening,
            phase_mid,
            phase_end,
            phase_tactical,
            material_norm,
            white_to_move,
            in_check,
            total_pieces_norm,
            1.0 if in_sf else 0.0,
            (1.0 / sf_rank) if in_sf else 0.0,
            1.0 if (in_sf and sf_rank == 1) else 0.0,
            clamp(float(sf_cp), -1000.0, 1000.0) / 1000.0 if sf_cp is not None else 0.0,
            1.0 if sf_cp is not None else 0.0,
            clamp(float(sf_mate), -10.0, 10.0) / 10.0 if sf_mate is not None else 0.0,
            1.0 if sf_mate is not None else 0.0,
            sf_w,
            sf_d,
            sf_l,
            sf_pv_len_norm,
            sf_depth_norm,
            sf_cp_minus_top,
            1.0 if in_lc0 else 0.0,
            (1.0 / lc0_rank) if in_lc0 else 0.0,
            1.0 if (in_lc0 and lc0_rank == 1) else 0.0,
            clamp(float(lc0_cp), -1000.0, 1000.0) / 1000.0 if lc0_cp is not None else 0.0,
            1.0 if lc0_cp is not None else 0.0,
            lc0_q,
            lc0_q_minus_best,
            lc0_w,
            lc0_d,
            lc0_l,
            lc0_visits_norm,
            lc0_minus_sf_cp,
            cap,
            chk,
            castle,
            promo,
            ep,
            cap_val,
            moved_val,
            center_norm,
            syz_has,
            syz_wdl_norm,
            syz_dtz_norm,
            sf_top_gap_norm,
            engines_agree_top,
            lc0_available,
            candidate_count_norm,
        ])
    return np.array(rows, dtype=np.float64)


def record_features(rec: dict, version: int = 2):
    if version == 1:
        return record_features_v1(rec)
    if version == 2:
        return record_features_v2(rec)
    raise ValueError(f"unsupported feature version {version}")


def level2_scores(rec: dict, board: chess.Board, position_class: str):
    """Reproduce C++ Level-2 base scores and gate penalties for each candidate.

    Returns (base_scores: np.ndarray, gate_penalties: np.ndarray).
    """
    import numpy as np

    cands = rec["candidates"]
    sf_top, _ = sf_top_and_second(cands)
    sf_avail = sf_top is not None
    lc0_avail = any(is_in_lc0(c) for c in cands)
    sf_best_exp = expected_from_sf_fields(sf_top) if sf_top is not None else 0.5

    lc0_top = None
    for c in cands:
        if is_in_lc0(c) and int(c.get("lc0_rank") or 0) == 1:
            lc0_top = c
            break
    if lc0_top is None:
        in_lc0_cands = [c for c in cands if is_in_lc0(c)]
        if in_lc0_cands:
            lc0_top = in_lc0_cands[0]
    lc0_best_exp = expected_from_lc0_fields(lc0_top) if lc0_top is not None else 0.5

    weights = {
        "opening": (0.50, 0.50),
        "middlegame": (0.40, 0.60),
        "tactical": (0.80, 0.20),
        "endgame": (0.70, 0.30),
    }
    w_sf, w_lc0 = weights.get(position_class, (0.40, 0.60))
    if not sf_avail and lc0_avail:
        w_sf, w_lc0 = 0.0, 1.0
    elif sf_avail and not lc0_avail:
        w_sf, w_lc0 = 1.0, 0.0

    sf_top_has_mate = (
        sf_top is not None and sf_top.get("sf_mate") is not None and int(sf_top["sf_mate"]) != 0
    )
    sf_top_mate = int(sf_top["sf_mate"]) if sf_top_has_mate else 0

    base = np.zeros(len(cands), dtype=np.float64)
    gate = np.zeros(len(cands), dtype=np.float64)
    for i, c in enumerate(cands):
        in_sf = is_in_sf(c)
        in_lc0 = is_in_lc0(c)
        sf_exp = expected_from_sf_fields(c) if in_sf else clamp(sf_best_exp - 0.08, 0.0, 1.0)
        lc0_exp = expected_from_lc0_fields(c) if in_lc0 else clamp(lc0_best_exp - 0.08, 0.0, 1.0)
        score = w_sf * sf_exp + w_lc0 * lc0_exp
        if in_sf and in_lc0:
            score += 0.01
        base[i] = score
        if sf_avail:
            drop = cp_from_expected(sf_best_exp) - cp_from_expected(sf_exp)
            if drop > 300.0:
                gate[i] += 0.35
            if sf_top_has_mate and sf_top_mate > 0:
                if not (c.get("sf_mate") is not None and int(c["sf_mate"]) > 0):
                    gate[i] += 0.50
            elif in_sf and c.get("sf_mate") is not None and int(c["sf_mate"]) < 0:
                gate[i] += 1.0

    root_in_tb = len(board.piece_map()) <= 5 and board.castling_rights == 0
    for i, c in enumerate(cands):
        syz_wdl = c.get("syzygy_wdl")
        if syz_wdl is None:
            continue
        w = int(syz_wdl)
        syz_score = {2: 1.0, 1: 0.75, 0: 0.5, -1: 0.25, -2: 0.0}.get(w, 0.5)
        if root_in_tb:
            dtz = int(c.get("syzygy_dtz") or 0)
            dtz_tie = 0.0
            if dtz != 0:
                mag = min(abs(dtz), 100) * 0.0002
                dtz_tie = -mag if w > 0 else (mag if w < 0 else 0.0)
            base[i] = syz_score + dtz_tie + 0.0001 * float(base[i])
        else:
            if w > 0:
                base[i] += 0.05
            elif w < 0:
                base[i] -= 0.05
    return base, gate


def is_syzygy_override(rec: dict, board: chess.Board) -> bool:
    if len(board.piece_map()) > 5 or board.castling_rights != 0:
        return False
    return any(c.get("syzygy_wdl") is not None for c in rec["candidates"])


def softmax(x):
    import numpy as np

    x = np.asarray(x, dtype=np.float64)
    if x.size == 0:
        return x
    z = x - np.max(x)
    e = np.exp(z)
    return e / np.sum(e)


def export_ranker(params: dict, path: Path, hidden_dim: int, version: int) -> None:
    names = FEATURE_NAMES_V1 if version == 1 else FEATURE_NAMES_V2
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        f"MAXXENRANKER {version}",
        f"input_dim {params['W1'].shape[0]}",
        f"hidden_dim {hidden_dim}",
        "features " + ",".join(names),
        "W1 " + " ".join(f"{v:.8g}" for v in params["W1"].reshape(-1)),
        "b1 " + " ".join(f"{v:.8g}" for v in params["b1"].reshape(-1)),
        "W2 " + " ".join(f"{v:.8g}" for v in params["W2"].reshape(-1)),
        "b2 " + " ".join(f"{v:.8g}" for v in params["b2"].reshape(-1)),
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def load_ranker(path: Path) -> dict:
    import numpy as np

    lines = [l.strip() for l in Path(path).read_text(encoding="utf-8").splitlines() if l.strip()]
    tag, ver = lines[0].split()
    if tag != "MAXXENRANKER":
        raise ValueError("invalid ranker header")
    version = int(ver)
    parts = {}
    for line in lines[1:]:
        key, _, rest = line.partition(" ")
        parts[key] = rest.strip()
    input_dim = int(parts["input_dim"])
    hidden_dim = int(parts["hidden_dim"])
    features = parts["features"].split(",")
    W1 = np.array([float(x) for x in parts["W1"].split()], dtype=np.float64).reshape(input_dim, hidden_dim)
    b1 = np.array([float(x) for x in parts["b1"].split()], dtype=np.float64)
    W2 = np.array([float(x) for x in parts["W2"].split()], dtype=np.float64)
    b2 = np.array([float(x) for x in parts["b2"].split()], dtype=np.float64)
    return {
        "version": version,
        "input_dim": input_dim,
        "hidden_dim": hidden_dim,
        "features": features,
        "W1": W1,
        "b1": b1,
        "W2": W2,
        "b2": b2,
    }


def ranker_predict(model: dict, X):
    import numpy as np

    z1 = X @ model["W1"] + model["b1"]
    a1 = np.maximum(z1, 0.0)
    logits = (a1 @ model["W2"] + model["b2"]).reshape(-1)
    probs = softmax(logits)
    return logits, probs
