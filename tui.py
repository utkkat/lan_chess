import curses
import math
from time import monotonic

from rules import FILES, name


HELP = [
    "e4      пешка на e4", "Nf3     конь на f3", "Bxe6    слон берёт на e6",
    "exd5    пешка берёт на d5", "O-O     короткая рокировка", "O-O-O   длинная рокировка",
    "e8=Q    превращение в ферзя", "Nbd2    уточнение линии коня", "+ / #   шах / мат",
    "e2e4    ход по координатам", "", "K король   Q ферзь   R ладья", "B слон     N конь    P пешка",
]


def setup_colors():
    if not curses.has_colors():
        return False
    curses.start_color()
    if curses.COLORS >= 256:
        light, dark, last, draft = 252, 108, 179, 80
        light_ink, dark_ink = 17, 232
    else:
        light, dark, last, draft = curses.COLOR_WHITE, curses.COLOR_GREEN, curses.COLOR_YELLOW, curses.COLOR_CYAN
        light_ink, dark_ink = curses.COLOR_BLUE, curses.COLOR_BLACK
    for n, bg in enumerate((light, dark, last, draft)):
        curses.init_pair(1 + n * 2, light_ink, bg)
        curses.init_pair(2 + n * 2, dark_ink, bg)
    return True


class Screen:
    def __init__(self, win, session):
        self.win = win
        self.game = session
        self.colors = setup_colors()
        self.buttons = []
        if hasattr(curses, "set_escdelay"):
            curses.set_escdelay(50)
        win.keypad(True)
        win.timeout(70)
        try:
            curses.curs_set(0)
            curses.mousemask(curses.BUTTON1_CLICKED | curses.BUTTON1_PRESSED)
        except curses.error:
            pass

    def put(self, y, x, text, attr=0):
        h, w = self.win.getmaxyx()
        if 0 <= y < h and x < w - 1:
            self.win.addnstr(y, x, text, w - x - 1, attr)

    def button(self, y, x, text, key, enabled=True):
        self.put(y, x, text, curses.A_REVERSE | curses.A_BOLD if enabled else curses.A_DIM)
        if enabled:
            self.buttons.append((y, x, x + len(text), key))
        return x + len(text) + 2

    def board(self):
        g = self.game
        position = g.pos.after(g.pending[0]) if g.pending else g.pos
        changed = (g.pending[0].src, g.pending[0].dst) if g.pending else g.state["last"]
        files = list(range(8)) if g.white else list(reversed(range(8)))
        ranks = reversed(range(8)) if g.white else range(8)
        for row, rank in enumerate(ranks):
            self.put(row + 4, 1, str(rank + 1), curses.A_BOLD)
            for col, file in enumerate(files):
                sq = rank * 8 + file
                p = position.board[sq]
                tone = (1 - (rank + file) % 2)
                if sq in changed:
                    tone = 3 if g.pending else 2
                if self.colors:
                    attr = curses.color_pair(1 + 2 * tone + int(p.islower()))
                else:
                    attr = curses.A_REVERSE if tone % 2 else 0
                    if sq in changed:
                        attr |= curses.A_UNDERLINE
                char = ("·" if not self.colors else " ") if p == "." else p
                self.put(row + 4, 3 + 3 * col, " " + char + " ", attr | curses.A_BOLD)
        self.put(12, 3, "".join(" " + FILES[f] + " " for f in files))

    def clocks(self):
        g = self.game
        s = g.state
        if s["clocks"] is None:
            return "Без таймера"
        times = g.displayed_times(monotonic())

        def fmt(value):
            minutes, secs = divmod(math.ceil(value), 60)
            return f"{minutes:02d}:{secs:02d}"
        return f"Белые {fmt(times[0])}     Чёрные {fmt(times[1])}     +{s['inc']} с/ход"

    def draw(self):
        g = self.game
        h, w = self.win.getmaxyx()
        self.buttons.clear()
        self.win.erase()
        self.put(0, 1, "ШАХМАТЫ  /  LAN", curses.A_BOLD)
        self.put(0, 32, "Вы играете " + ("белыми" if g.white else "чёрными"), curses.A_BOLD)
        if g.state is None or w < 66 or h < 23:
            message = "Ожидание соперника…" if g.state is None else "Увеличьте терминал до 66 × 23."
            self.put(2, 1, g.note or message)
            self.put(4, 1, "F10 — выйти")
            self.win.refresh()
            return
        self.put(1, 1, self.clocks())
        state = g.state
        status = state["result"] or ("Ход белых" if g.pos.white else "Ход чёрных")
        if state["check"] and not state["result"]:
            status += " • шах"
        self.put(3, 1, status if not state["result"] else "Партия завершена", curses.A_BOLD)
        self.board()
        self.put(3, 32, "ЗАПИСЬ ХОДОВ", curses.A_BOLD)
        for idx, line in enumerate(HELP):
            self.put(4 + idx, 32, line)
        self.put(14, 1, "Последние ходы", curses.A_BOLD)
        for idx, san in enumerate(state["recent"][-4:]):
            ply = state["ply"] - min(4, len(state["recent"])) + idx
            prefix = str(1 + ply // 2) + ("." if ply % 2 == 0 else "…")
            self.put(15 + idx // 2, 1 + idx % 2 * 15, prefix + " " + san)
        if g.closed:
            message = g.note
        elif state["offer"] is not None:
            message = ("Запрос отмены отправлен." if state["offer"] == g.white
                       else "Соперник просит отменить последний ход.")
        elif g.note:
            message = g.note
        elif state["result"]:
            message = state["result"]
        elif g.pending:
            m, san = g.pending
            message = f"Предпросмотр {san} ({name(m.src)} → {name(m.dst)}). Esc — исправить."
        elif g.waiting:
            message = "Ожидание ответа ведущего…"
        elif g.can_move():
            message = "Ваш ход. Введите ход и нажмите Enter."
        else:
            message = "Соперник обдумывает ход."
        self.put(17, 1, message, curses.A_BOLD)
        self.put(18, 1, "Ход > " + g.entry + ("_" if g.can_move() and not g.pending else ""))
        x = 1
        if state["clocks"] is None:
            x = self.button(19, x, "[F2 Подтвердить ход]", curses.KEY_F2, bool(g.pending) and g.can_move())
        self.button(19, x, "[F3 Отмена хода]", curses.KEY_F3,
                    bool(state["ply"]) and state["offer"] is None and not g.waiting and not g.closed)
        if state["offer"] is not None and state["offer"] != g.white and not g.closed:
            x = self.button(20, 1, "[F4 Согласиться]", curses.KEY_F4, not g.waiting)
            self.button(20, x, "[F5 Отклонить]", curses.KEY_F5, not g.waiting)
        else:
            hint = "Enter — подтвердить" if g.pending else ("Enter — предпросмотр" if state["clocks"] is None else "Enter — сделать ход")
            self.put(20, 1, hint + "    Esc — очистить ввод", curses.A_DIM)
        self.put(22, 1, "F10 — выйти    •    Белые фигуры: прописные, чёрные: строчные", curses.A_DIM)
        self.win.refresh()

    def handle(self, key):
        g = self.game
        if key == curses.KEY_MOUSE:
            try:
                _, x, y, _, _ = curses.getmouse()
            except curses.error:
                return
            key = next((k for row, left, right, k in self.buttons if row == y and left <= x < right), None)
        if key in (curses.KEY_F10, "\x03"):
            return "quit"
        if not g.state or g.closed:
            return
        if key == curses.KEY_F3:
            g.action("undo")
        elif key in (curses.KEY_F4, curses.KEY_F5):
            g.action("yes" if key == curses.KEY_F4 else "no")
        elif key == "\x1b":
            g.entry, g.pending, g.note = "", None, ""
        elif key in ("\n", "\r", curses.KEY_ENTER):
            g.enter()
        elif key == curses.KEY_F2 and g.pending:
            g.enter()
        elif g.can_move() and not g.pending:
            if key in (curses.KEY_BACKSPACE, "\x7f", "\b"):
                g.entry = g.entry[:-1]
                g.note = ""
            elif isinstance(key, str) and key.isprintable() and key.isascii() and len(g.entry) < 16:
                g.entry += key
                g.note = ""

    def run(self):
        while True:
            try:
                self.game.poll()
                self.draw()
                try:
                    key = self.win.get_wch()
                except curses.error:
                    continue
                if self.handle(key) == "quit":
                    return
            except OSError as exc:
                self.game.disconnect(exc)
