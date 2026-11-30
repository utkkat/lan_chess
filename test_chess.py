"""Проверка шахматных правил, часов и двух независимых участников."""
import os
import socket
import unittest

from match import Match
from network import Link
from rules import Position
from session import Session


def position(fen, white=True, rights="", ep=-1, halfmoves=0):
    rows = ["".join("." * int(c) if c.isdigit() else c for c in row) for row in fen.split("/")]
    return Position("".join(reversed(rows)), white, rights, ep, halfmoves)


def perft(pos, depth):
    moves = pos.legal()
    if depth == 1:
        return len(moves)
    return sum(perft(pos.after(m), depth - 1) for m in moves)


def action(game, white, op, now, **args):
    game.expire(now)
    game.act(white, dict(op=op, rev=game.rev, **args), now)


class RulesTest(unittest.TestCase):
    def test_move_counts(self):
        self.assertEqual(perft(Position(), 3), 8902)
        kiwi = position("r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R", rights="KQkq")
        self.assertEqual(perft(kiwi, 3), 97862)
        end = position("8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8")
        self.assertEqual(perft(end, 3), 2812)

    def test_castle(self):
        p = position("r3k2r/8/8/8/8/8/8/R3K2R", rights="KQkq")
        m, san = p.parse("0-0-0")
        self.assertEqual(san, "O-O-O")
        self.assertEqual(p.after(m).board[:8], "..KR...R")
        self.assertEqual(p.after(m).rights, "kq")
        p = position("k4r2/8/8/8/8/8/8/4K2R", rights="K")
        with self.assertRaises(ValueError):
            p.parse("O-O")

    def test_en_passant(self):
        game = Match(0, 0, 0)
        for n, text in enumerate(("e4", "a6", "e5", "d5", "exd6")):
            action(game, game.pos.white, "move", n, move=text)
        self.assertEqual(game.pos.board[35], ".")
        self.assertEqual(game.pos.board[43], "P")
        # После такого взятия белый король оказался бы под шахом ладьи.
        p = position("7k/8/8/r4pPK/8/8/8/8", ep=45)
        with self.assertRaises(ValueError):
            p.parse("gxf6")
        self.assertEqual(p.key(p.legal())[-1], -1)

    def test_promotion_and_disambiguation(self):
        p = position("7k/P7/8/8/8/8/8/K7")
        for text, expected in (("a8=Q+", "Q"), ("a7a8n", "N"), ("a8=B", "B"), ("a8=R", "R")):
            m, _ = p.parse(text)
            self.assertEqual(p.after(m).board[56], expected)
        p = position("7k/8/8/8/8/8/8/1N2KN2")
        with self.assertRaises(ValueError):
            p.parse("Nd2")
        self.assertEqual(p.parse("Nbd2")[0].uci(), "b1d2")

    def test_mate_stalemate_and_dead_position(self):
        game = Match(0, 0, 0)
        for i, san in enumerate(("f3", "e5", "g4", "Qh4#")):
            action(game, game.pos.white, "move", i, move=san)
        self.assertIn("Мат", game.result)
        self.assertEqual(game.turns[-1].san, "Qh4#")
        game.pos = position("7k/5K2/6Q1/8/8/8/8/8", white=False)
        self.assertIn("пат", game.adjudicate(None, game.pos.legal()))
        bare = position("7k/8/8/4b3/8/8/8/K7")
        self.assertTrue(bare.insufficient(True) and bare.insufficient(False))

    def test_fifty_moves_and_pawn_reset(self):
        p = position("7k/8/8/8/8/8/P7/R3K3", halfmoves=99)
        self.assertEqual(p.after(p.parse("a4")[0]).halfmoves, 0)
        game = Match(0, 0, 0)
        game.pos = p
        action(game, True, "move", 1, move="Rb1")
        self.assertIn("50 ходов", game.result)

    def test_repetition_undo(self):
        game = Match(0, 0, 0)
        for i, san in enumerate(("Nf3", "Nf6", "Ng1", "Ng8") * 2):
            action(game, game.pos.white, "move", i, move=san)
        self.assertIn("повторение", game.result)
        action(game, True, "undo", 9)
        action(game, False, "yes", 10)
        self.assertFalse(game.result)
        action(game, False, "move", 11, move="Ng8")
        self.assertIn("повторение", game.result)


class ClockTest(unittest.TestCase):
    def test_increment_request_and_restore(self):
        game = Match(60, 2, 0)
        action(game, True, "move", 6, move="e4")
        self.assertEqual(game.times(10), (56, 56))
        action(game, False, "move", 11, move="c5")
        action(game, True, "undo", 13)
        with self.assertRaises(ValueError):
            action(game, True, "yes", 14)
        self.assertEqual(game.times(15), (52, 57))
        action(game, False, "yes", 16)
        self.assertEqual(game.times(18), (56, 58))
        self.assertEqual(game.pos.ep, 20)

    def test_expired_move_and_stale_request(self):
        game = Match(10, 0, 1)
        action(game, True, "move", 2, move="e4")
        with self.assertRaises(ValueError):
            game.act(False, dict(op="move", rev=0, move="e5"), 3)
        action(game, True, "undo", 5)
        self.assertTrue(game.expire(12))
        self.assertEqual(game.times(99), (9, 0))
        self.assertIsNone(game.offer)
        with self.assertRaises(ValueError):
            action(game, False, "move", 13, move="e5")
        self.assertIn("белых", game.result)

    def test_flag_draw_against_bare_king(self):
        game = Match(20, 0, 0)
        game.pos = position("7k/8/8/8/8/8/P7/R3K3")
        self.assertTrue(game.expire(20))
        self.assertIn("Ничья", game.result)

    def test_next_move_cancels_request(self):
        game = Match(60, 0, 0)
        action(game, True, "move", 2, move="Nf3")
        action(game, True, "undo", 3)
        action(game, False, "move", 4, move="e5")
        self.assertIsNone(game.offer)
        with self.assertRaises(ValueError):
            action(game, False, "yes", 5)


class PipeEnd:
    """Дуплексный поток через два локальных канала для изолированной проверки."""
    def __init__(self, reader, writer):
        self.reader = os.fdopen(reader, "rb", buffering=0)
        self.writer = os.fdopen(writer, "wb", buffering=0)

    def setblocking(self, enabled):
        for stream in (self.reader, self.writer):
            os.set_blocking(stream.fileno(), enabled)

    def recv(self, size):
        return os.read(self.reader.fileno(), size)

    def send(self, data):
        return os.write(self.writer.fileno(), data)

    def close(self):
        self.reader.close()
        self.writer.close()


def pipe_pair():
    ar, bw = os.pipe()
    br, aw = os.pipe()
    return PipeEnd(ar, aw), PipeEnd(br, bw)


class TwoPlayersTest(unittest.TestCase):
    def connect(self, seconds, pair=None):
        a, b = pair or pipe_pair()
        self.addCleanup(a.close)
        self.addCleanup(b.close)
        self.w = Session(Link(a), True, seconds, 0)
        self.b = Session(Link(b), False)
        self.exchange()

    def exchange(self):
        for _ in range(3):
            self.w.poll()
            self.b.poll()

    def test_private_preview_confirm_and_votes(self):
        self.connect(0)
        self.w.entry = "e4"
        self.w.enter()
        self.exchange()
        self.assertEqual(self.b.pos, Position())
        self.assertIsNone(self.b.pending)
        self.w.enter()
        self.exchange()
        self.assertEqual(self.b.state["recent"], ["e4"])
        self.b.entry = "c5"
        self.b.enter()
        self.exchange()
        self.assertEqual(self.w.state["recent"], ["e4"])
        self.b.enter()
        self.exchange()
        self.b.action("undo")
        self.exchange()
        self.w.action("no")
        self.exchange()
        self.assertEqual(self.b.state["recent"], ["e4", "c5"])
        self.w.action("undo")
        self.exchange()
        self.b.action("yes")
        self.exchange()
        self.assertEqual(self.b.state["recent"], ["e4"])
        self.assertEqual(self.w.state, self.b.state)
        self.assertTrue(self.b.can_move())

    def test_timed_single_enter_and_disconnect(self):
        self.connect(120)
        self.w.entry = "e4"
        self.w.enter()
        self.exchange()
        self.assertIsNone(self.w.pending)
        self.b.entry = "e5"
        self.b.enter()
        self.exchange()
        self.assertEqual(self.w.state["recent"], ["e4", "e5"])
        self.b.link.sock.close()
        with self.assertRaises(ConnectionError):
            self.w.poll()

    def test_wire_fragmentation(self):
        a, b = pipe_pair()
        self.addCleanup(a.close)
        self.addCleanup(b.close)
        wire = Link(a)
        b.send(b'{"type":')
        self.assertFalse(wire.receive())
        b.send(b'"hello"}\n{}\n')
        self.assertEqual(wire.receive(), [dict(type="hello"), {}])

    def test_tcp_loopback(self):
        try:
            listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        except PermissionError:
            self.skipTest("среда запрещает TCP-сокеты")
        with listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen(1)
            with socket.create_connection(listener.getsockname(), timeout=2) as client:
                server, _ = listener.accept()
                self.connect(0, (server, client))
                self.assertEqual(self.w.pos, self.b.pos)
                self.assertEqual(self.b.pos, Position())


if __name__ == "__main__":
    unittest.main()
