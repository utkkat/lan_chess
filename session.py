from time import monotonic

from match import Match
from rules import Position


class Session:
    def __init__(self, link, host, seconds=0, increment=0):
        self.link = link
        self.white = host
        self.seconds = seconds
        self.increment = increment
        self.match = None
        self.state = None
        self.pos = None
        self.received = monotonic()
        self.pending = None  # (ход, SAN) для локального предпросмотра
        self.entry = ""
        self.note = ""
        self.waiting = False
        self.closed = False
        if not host:
            self.link.send({"type": "hello", "version": 1})

    def set_state(self, state, now):
        if self.state and (self.state["pos"] != state["pos"] or self.state["result"] != state["result"]):
            self.entry = ""
            self.pending = None
        self.pos = Position(**state["pos"])
        self.state = state
        self.received = now
        self.note = ""

    def publish(self, now):
        state = self.match.snapshot(now)
        self.set_state(state, now)
        self.link.send({"type": "state", "state": state})

    def displayed_times(self, now):
        if self.state is None or self.state["clocks"] is None:
            return None
        times = list(self.state["clocks"])
        if not self.state["result"] and not self.closed:
            side = int(not self.pos.white)
            times[side] = max(0, times[side] - (now - self.received))
        return times

    def disconnect(self, reason):
        if self.state:
            self.state["clocks"] = self.displayed_times(monotonic())
        self.closed = True
        self.pending = None
        self.note = "Связь завершена. " + str(reason)

    def tick(self, now):
        if self.match and self.match.expire(now):
            self.publish(now)

    def host_action(self, white, command, now):
        self.tick(now)
        try:
            self.match.act(white, command, now)
        except ValueError as exc:
            if white:
                self.note = str(exc)
            else:
                self.link.send({"type": "reply", "error": str(exc)})
            return
        self.publish(now)
        if not white:
            self.link.send({"type": "reply"})

    def poll(self):
        if self.closed:
            return
        self.tick(monotonic())
        for msg in self.link.receive():
            now = monotonic()
            kind = msg.get("type")
            if self.white and kind == "hello" and self.match is None and msg.get("version") == 1:
                self.match = Match(self.seconds, self.increment, now)
                self.publish(now)
            elif self.white and kind == "act" and self.match:
                self.host_action(False, msg, now)
            elif not self.white and kind == "state":
                self.set_state(msg["state"], now)
            elif not self.white and kind == "reply":
                self.waiting = False
                self.note = msg.get("error", "")
            else:
                raise ConnectionError("Несовместимая версия игры или ошибка протокола.")

    def action(self, op, **fields):
        if self.state is None or self.closed or self.waiting:
            return
        msg = dict(type="act", op=op, rev=self.state["rev"], **fields)
        if self.white:
            self.host_action(True, msg, monotonic())
        else:
            self.link.send(msg)
            self.waiting = True

    def enter(self):
        if not self.can_move():
            return
        if self.pending:
            self.action("move", move=self.pending[0].uci())
            return
        try:
            move, san = self.pos.parse(self.entry)
        except ValueError as exc:
            self.note = str(exc)
            return
        self.note = ""
        if self.state["clocks"] is None:
            self.pending = (move, san)
        else:
            self.action("move", move=move.uci())

    def can_move(self):
        return (self.state is not None and not self.closed and not self.waiting
                and not self.state["result"] and self.pos.white == self.white)
