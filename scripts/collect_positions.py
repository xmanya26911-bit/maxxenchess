#!/usr/bin/env python3
"""Generate diverse chess positions for MAXXEN oracle-Q labeling (M3 pipeline).

Combines UHO opening positions + fast SF19 self-play games + random legal 5-piece
endgame seeds, writing deterministic JSONL position records.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
import time
from pathlib import Path

HOME = Path(r"D:\MAXXENCHESS")
sys.path.insert(0, str(HOME / "tools" / "pylibs"))

import chess  # noqa: E402
import chess.engine  # noqa: E402

SF_EXE = HOME / "engines" / "stockfish-19" / "stockfish.exe"
UHO_BOOK = HOME / "bench" / "books" / "UHO_Lichess_4852_v1.epd"
PIECE_VALUES = {chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9}


def non_pawn_material(board: chess.Board) -> int:
    total = 0
    for pt, val in PIECE_VALUES.items():
        total += (len(board.pieces(pt, chess.WHITE)) + len(board.pieces(pt, chess.BLACK))) * val
    return total


def phase_of(board: chess.Board) -> str:
    if non_pawn_material(board) <= 13:
        return "endgame"
    if board.fullmove_number <= 8:
        return "opening"
    return "middlegame"


def ply_of(board: chess.Board) -> int:
    return (board.fullmove_number - 1) * 2 + (0 if board.turn == chess.WHITE else 1)


def sample_uho_fens(n: int, seed: int) -> list[str]:
    rng = random.Random(seed)
    if not UHO_BOOK.is_file():
        return []
    samples: list[str] = []
    with UHO_BOOK.open("r", encoding="utf-8", errors="ignore") as f:
        for i, line in enumerate(f):
            line = line.strip()
            if not line:
                continue
            if len(samples) < n:
                samples.append(line)
            else:
                j = rng.randint(0, i)
                if j < n:
                    samples[j] = line
    fens = []
    for line in samples:
        parts = line.split()
        if len(parts) >= 4:
            try:
                board = chess.Board(" ".join(parts[:4]) + " 0 4")
                if board.is_valid():
                    fens.append(board.fen())
            except Exception:
                pass
    return fens


def random_endgame_fens(n: int, seed: int, max_pieces: int = 5) -> list[str]:
    rng = random.Random(seed + 777)
    piece_types = [chess.QUEEN, chess.ROOK, chess.BISHOP, chess.KNIGHT, chess.PAWN, None, None]
    out: list[str] = []
    attempts = 0
    while len(out) < n and attempts < n * 200:
        attempts += 1
        squares = rng.sample(range(64), max_pieces)
        board = chess.Board(None)
        board.set_piece_at(squares[0], chess.Piece(chess.KING, chess.WHITE))
        board.set_piece_at(squares[1], chess.Piece(chess.KING, chess.BLACK))
        for sq in squares[2:]:
            pt = rng.choice(piece_types)
            if pt is None:
                continue
            color = rng.choice([chess.WHITE, chess.BLACK])
            if pt == chess.PAWN and chess.square_rank(sq) in (0, 7):
                continue
            board.set_piece_at(sq, chess.Piece(pt, color))
        board.turn = rng.choice([chess.WHITE, chess.BLACK])
        board.castling_rights = 0
        board.ep_square = None
        if not board.is_valid():
            continue
        if board.is_checkmate() or board.is_stalemate() or board.is_insufficient_material():
            continue
        out.append(board.fen())
    return out


def make_opening_family(start_board: chess.Board, moves_uci: list[str]) -> str:
    key = start_board.fen() + "|" + " ".join(moves_uci[:4])
    return hashlib.md5(key.encode("utf-8")).hexdigest()[:10]


def generate(args) -> int:
    rng = random.Random(args.seed)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.time()

    uho_fens = sample_uho_fens(args.games, args.seed)
    endgame_fens = random_endgame_fens(args.endgame_seeds, args.seed)
    engine = chess.engine.SimpleEngine.popen_uci(str(SF_EXE))
    engine.configure({"Threads": 1, "Hash": 128, "UCI_ShowWDL": True})

    records: list[dict] = []
    run_id = args.run_id or time.strftime("run%Y%m%dT%H%M%SZ", time.gmtime())
    game_idx = 0
    phase_counts = {"opening": 0, "middlegame": 0, "endgame": 0}

    def add_record(board: chess.Board, game_id: str, opening_family: str, source: str, ply: int):
        rec = {
            "schema_version": 1,
            "position_id": f"{run_id}_g{game_idx:04d}_p{ply:03d}",
            "game_id": game_id,
            "opening_family": opening_family,
            "ply": ply,
            "fen": board.fen(),
            "phase": phase_of(board),
            "source": source,
        }
        records.append(rec)
        phase_counts[rec["phase"]] += 1

    # Endgame seeds (exact 5-piece positions for Syzygy oracle labeling).
    for ei, fen in enumerate(endgame_fens):
        if args.positions_target and len(records) >= args.positions_target:
            break
        board = chess.Board(fen)
        game_idx += 1
        family = "endgame_seed_" + hashlib.md5(fen.encode()).hexdigest()[:8]
        add_record(board, f"{run_id}_endgame_{ei:04d}", family, "endgame_seed_5piece", ply_of(board))

    try:
        for gi in range(args.games):
            if args.positions_target and len(records) >= args.positions_target:
                break
            game_idx += 1
            game_id = f"{run_id}_g{game_idx:04d}"
            moves_uci: list[str] = []
            if uho_fens and gi < len(uho_fens) and rng.random() < 0.8:
                start_fen = uho_fens[gi]
                board = chess.Board(start_fen)
                source = "uho_sf_selfplay"
            else:
                board = chess.Board()
                source = "startpos_sf_selfplay"
            start_board_fen = board.fen()
            opening_family = hashlib.md5(start_board_fen.encode()).hexdigest()[:10]
            plies_played = 0
            while plies_played < args.max_plies:
                if board.is_game_over(claim_draw=False) or board.is_insufficient_material():
                    break
                infos = engine.analyse(board, chess.engine.Limit(nodes=args.nodes), multipv=3)
                if isinstance(infos, dict):
                    infos = [infos]
                moves = [info["pv"][0] for info in infos if info.get("pv")]
                if not moves:
                    break
                if len(moves) > 1 and rng.random() < 0.25:
                    move = rng.choice(moves[: min(2, len(moves))])
                elif rng.random() < 0.03:
                    legal = list(board.legal_moves)
                    move = rng.choice(legal) if legal else moves[0]
                else:
                    move = moves[0]
                board.push(move)
                moves_uci.append(move.uci())
                plies_played += 1
                if plies_played == 1:
                    opening_family = make_opening_family(chess.Board(start_board_fen), moves_uci)

                if plies_played >= 4 and (plies_played % args.record_every == 0):
                    if args.positions_target and len(records) >= args.positions_target:
                        break
                    add_record(board, game_id, opening_family, source, ply_of(board))
            # Always capture final endgame-ish position if game ended / long enough.
            if not board.is_game_over(claim_draw=False) and plies_played >= 12:
                if not args.positions_target or len(records) < args.positions_target:
                    add_record(board, game_id, opening_family, source + "_final", ply_of(board))
    finally:
        engine.quit()

    with out_path.open("w", encoding="utf-8") as f:
        for rec in records:
            f.write(json.dumps(rec) + "\n")

    summary = {
        "run_id": run_id,
        "positions": len(records),
        "games": game_idx,
        "phase_counts": phase_counts,
        "out": str(out_path),
        "elapsed_sec": round(time.time() - t0, 2),
        "nodes": args.nodes,
        "max_plies": args.max_plies,
        "seed": args.seed,
    }
    print(json.dumps(summary, indent=2), flush=True)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--games", type=int, default=16)
    ap.add_argument("--endgame-seeds", type=int, default=12)
    ap.add_argument("--positions-target", type=int, default=200)
    ap.add_argument("--nodes", type=int, default=400)
    ap.add_argument("--max-plies", type=int, default=60)
    ap.add_argument("--record-every", type=int, default=3)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--run-id", default="")
    ap.add_argument("--out", default=str(HOME / "stage" / "positions" / "positions_seed.jsonl"))
    args = ap.parse_args()
    return generate(args)


if __name__ == "__main__":
    raise SystemExit(main())
