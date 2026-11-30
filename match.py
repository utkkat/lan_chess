"""Состояние партии у ведущего. Время отсчитывается по монотонным часам."""
from dataclasses import asdict, dataclass
from rules import Position


@dataclass
class Turn:
    before: Position
    clocks: tuple
    san: str
    src: int
    dst: int
    key: tuple


class Match:
    def __init__(self, seconds, increment, now):
        self.pos = Position()
        self.clocks = (seconds, seconds) if seconds else None  # белые, чёрные
        self.increment = increment
        self.started = now
        self.turns = []
        self.offer = None
        self.result = ""
        self.rev = 0

    def times(self, now):
        if self.clocks is None or self.result:
            return self.clocks
        values = list(self.clocks)
        side = int(not self.pos.white)
        values[side] = max(0, values[side] - (now - self.started))
        return tuple(values)

    def expire(self, now):
        values = self.times(now)
        if self.result or values is None or min(values) > 0:
            return False
        self.clocks = values
        winner = "чёрных" if self.pos.white else "белых"
        self.result = ("Ничья по времени • недостаточно материала для мата"
                       if self.pos.insufficient(not self.pos.white) else "Победа " + winner + " по времени")
        self.offer = None
        self.rev += 1
        return True

    def adjudicate(self, key, moves):
        if not moves:
            if self.pos.check():
                return "Мат • победа " + ("чёрных" if self.pos.white else "белых")
            return "Ничья • пат"
        if self.pos.insufficient(True) and self.pos.insufficient(False):
            return "Ничья • недостаточно материала для мата"
        if self.pos.halfmoves >= 100:
            return "Ничья • правило 50 ходов"
        if sum(t.key == key for t in self.turns) >= 2:
            return "Ничья • троекратное повторение"
        return ""

    def act(self, white, command, now):
        # Вызывающий проверяет время перед обработкой каждого события.
        if command.get("rev") != self.rev:
            raise ValueError("Позиция изменилась. Проверьте доску.")
        op = command.get("op")
        if op == "move":
            if self.result or white != self.pos.white:
                raise ValueError("Сейчас нельзя сделать ход.")
            value = command.get("move")
            if not isinstance(value, str) or len(value) > 16:
                raise ValueError("Некорректная запись хода.")
            move, san = self.pos.parse(value)
            pos = self.pos
            values = self.times(now)
            self.turns.append(Turn(pos, self.clocks, san, move.src, move.dst, pos.key(pos.legal())))
            if values is not None:
                clocks = list(values)
                clocks[int(not white)] += self.increment
                self.clocks = tuple(clocks)
            self.pos = pos.after(move)
            moves = self.pos.legal()
            self.result = self.adjudicate(self.pos.key(moves), moves)
            self.offer = None
            self.started = now
        elif op == "undo":
            if not self.turns or self.offer is not None:
                raise ValueError("Сейчас нельзя запросить отмену.")
            self.offer = white
        elif op in ("yes", "no"):
            if self.offer is None or self.offer == white:
                raise ValueError("Нет запроса от соперника.")
            if op == "yes":
                turn = self.turns.pop()
                self.pos, self.clocks = turn.before, turn.clocks
                self.started = now
                self.result = ""
            self.offer = None
        else:
            raise ValueError("Неизвестное действие.")
        self.rev += 1

    def snapshot(self, now):
        last = self.turns[-1] if self.turns else None
        return dict(pos=asdict(self.pos), clocks=self.times(now), inc=self.increment,
                    rev=self.rev, result=self.result, offer=self.offer, ply=len(self.turns),
                    recent=[t.san for t in self.turns[-8:]], check=self.pos.check(),
                    last=[last.src, last.dst] if last else [])
