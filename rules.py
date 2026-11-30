"""Правила шахмат и алгебраическая нотация. Клетка a1 имеет индекс 0."""
from dataclasses import dataclass

FILES = "abcdefgh"
KNIGHT = ((1, 2), (2, 1), (-1, 2), (-2, 1), (1, -2), (2, -1), (-1, -2), (-2, -1))
DIAGONAL = ((1, 1), (-1, 1), (1, -1), (-1, -1))
STRAIGHT = ((1, 0), (-1, 0), (0, 1), (0, -1))
RAYS = DIAGONAL + STRAIGHT
START = "RNBQKBNRPPPPPPPP" + "." * 32 + "pppppppprnbqkbnr"
# Король, ладья, право рокировки
CASTLES = ((4, 7, "K"), (4, 0, "Q"), (60, 63, "k"), (60, 56, "q"))


def name(sq):
    return FILES[sq % 8] + str(sq // 8 + 1)


def step(sq, dx, dy):
    x, y = sq % 8 + dx, sq // 8 + dy
    return y * 8 + x if 0 <= x < 8 and 0 <= y < 8 else -1


@dataclass(frozen=True)
class Move:
    src: int
    dst: int
    promo: str = ""

    def uci(self):
        return name(self.src) + name(self.dst) + self.promo.lower()


@dataclass(frozen=True)
class Position:
    board: str = START
    white: bool = True
    rights: str = "KQkq"
    ep: int = -1
    halfmoves: int = 0

    def attacked(self, sq, by_white):
        pawn, knight, king, queen, bishop, rook = "PNKQBR" if by_white else "pnkqbr"
        for dx in (-1, 1):
            i = step(sq, dx, -1 if by_white else 1)
            if i >= 0 and self.board[i] == pawn:
                return True
        for dx, dy in KNIGHT:
            i = step(sq, dx, dy)
            if i >= 0 and self.board[i] == knight:
                return True
        for dx, dy in RAYS:
            i = step(sq, dx, dy)
            if i >= 0 and self.board[i] == king:
                return True
            while i >= 0 and self.board[i] == ".":
                i = step(i, dx, dy)
            if i >= 0 and self.board[i] in (queen, bishop if dx and dy else rook):
                return True
        return False

    def check(self):
        return self.attacked(self.board.index("K" if self.white else "k"), not self.white)

    def pawn_moves(self, src):
        dy = 1 if self.white else -1
        for dx in (0, -1, 1):
            dst = step(src, dx, dy)
            if dst < 0:
                continue
            target = self.board[dst]
            if dx == 0:
                if target != ".":
                    continue
                if src // 8 == (1 if self.white else 6) and self.board[dst + 8 * dy] == ".":
                    yield Move(src, dst + 8 * dy)
            elif dst != self.ep and (target == "." or target.isupper() == self.white):
                continue
            for promo in ("QRBN" if dst // 8 in (0, 7) else ("",)):
                yield Move(src, dst, promo)

    def candidates(self):
        for src, piece in enumerate(self.board):
            if piece == "." or piece.isupper() != self.white:
                continue
            kind = piece.upper()
            if kind == "P":
                yield from self.pawn_moves(src)
                continue
            dirs = {"K": RAYS, "Q": RAYS, "B": DIAGONAL, "R": STRAIGHT, "N": KNIGHT}[kind]
            for dx, dy in dirs:
                dst = step(src, dx, dy)
                while dst >= 0:
                    target = self.board[dst]
                    if target != "." and target.isupper() == self.white:
                        break
                    yield Move(src, dst)
                    if target != "." or kind in "KN":
                        break
                    dst = step(dst, dx, dy)
            if kind == "K":
                for king, rook, right in CASTLES:
                    if src != king or right not in self.rights:
                        continue
                    direction = 1 if rook > king else -1
                    if any(self.board[i] != "." for i in range(king + direction, rook, direction)):
                        continue
                    if not self.attacked(king, not self.white) and not self.attacked(king + direction, not self.white):
                        yield Move(src, king + direction * 2)

    def after(self, move):
        src, dst = move.src, move.dst
        board = list(self.board)
        piece, target = board[src], board[dst]
        pawn = piece.upper() == "P"
        if pawn and dst == self.ep:
            board[dst - (8 if self.white else -8)] = "."
        if piece.upper() == "K" and abs(src - dst) == 2:
            rook = src + (3 if dst > src else -4)
            board[(src + dst) // 2], board[rook] = board[rook], "."
        board[src] = "."
        board[dst] = (move.promo if self.white else move.promo.lower()) if move.promo else piece
        rights = self.rights
        for king, rook, right in CASTLES:
            if src in (king, rook) or dst == rook:
                rights = rights.replace(right, "")
        ep = (src + dst) // 2 if pawn and abs(src - dst) == 16 else -1
        return Position("".join(board), not self.white, rights, ep,
                        0 if pawn or target != "." else self.halfmoves + 1)

    def legal(self):
        king = self.board.index("K" if self.white else "k")
        return [m for m in self.candidates()
                if not self.after(m).attacked(m.dst if m.src == king else king, not self.white)]

    def key(self, moves):
        ep = self.ep
        if ep >= 0 and not any(m.dst == ep and self.board[m.src].upper() == "P"
                               and m.src % 8 != ep % 8 for m in moves):
            ep = -1
        return self.board, self.white, self.rights, ep

    def san_base(self, m, moves):
        kind = self.board[m.src].upper()
        if kind == "K" and abs(m.src - m.dst) == 2:
            return "O-O" if m.dst > m.src else "O-O-O"
        capture = self.board[m.dst] != "." or (kind == "P" and m.dst == self.ep)
        head = "" if kind == "P" else kind
        if kind == "P" and capture:
            head = FILES[m.src % 8]
        if kind != "P":
            others = [x.src for x in moves if x.dst == m.dst and x.src != m.src
                      and self.board[x.src] == self.board[m.src]]
            if others:
                if all(x % 8 != m.src % 8 for x in others):
                    head += FILES[m.src % 8]
                elif all(x // 8 != m.src // 8 for x in others):
                    head += str(m.src // 8 + 1)
                else:
                    head += name(m.src)
        return head + ("x" if capture else "") + name(m.dst) + ("=" + m.promo if m.promo else "")

    def parse(self, notation):
        raw = notation.strip().replace("0", "O")
        base = raw.rstrip("+#")
        moves = self.legal()
        for m in moves:
            san = self.san_base(m, moves)
            if base != san and base.lower() != m.uci():
                continue
            after = self.after(m)
            suffix = ("+" if after.legal() else "#") if after.check() else ""
            if raw != base and raw[len(base):] != suffix:
                raise ValueError("Неверная отметка шаха или мата.")
            return m, san + suffix
        raise ValueError("Ход невозможен или неоднозначен. Примеры справа.")

    def insufficient(self, white):
        """Может ли материал этой стороны заведомо исключить мат?"""
        own = [p.upper() for p in self.board if p != "." and p.isupper() == white]
        if any(p in own for p in "PQR"):
            return False
        all_pieces = self.board.upper()
        if "N" in own:
            enemy = [p.upper() for p in self.board if p != "." and p.isupper() != white]
            return len(own) == 2 and all(p in "KQ" for p in enemy)
        if "B" in own:
            colors = {(i % 8 + i // 8) % 2 for i, p in enumerate(all_pieces) if p == "B"}
            return len(colors) == 1 and "P" not in all_pieces and "N" not in all_pieces
        return True
