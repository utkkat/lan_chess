"""Неблокирующий обмен небольшими JSON-сообщениями по TCP."""
import json

LIMIT = 16384


class Link:
    def __init__(self, sock):
        self.sock = sock
        sock.setblocking(False)
        self.rx = bytearray()
        self.tx = bytearray()

    def send(self, message):
        self.tx.extend(json.dumps(message, ensure_ascii=False).encode() + b"\n")
        if len(self.tx) > LIMIT * 4:
            raise ConnectionError("Соперник перестал принимать данные.")
        self.flush()

    def flush(self):
        if self.tx:
            try:
                count = self.sock.send(self.tx)
            except BlockingIOError:
                return
            if not count:
                raise ConnectionError("Соединение закрыто.")
            del self.tx[:count]

    def receive(self):
        self.flush()
        try:
            data = self.sock.recv(8192)
        except BlockingIOError:
            return []
        if not data:
            raise ConnectionError("Соперник отключился.")
        self.rx.extend(data)
        messages = []
        while b"\n" in self.rx:
            end = self.rx.index(10)
            if end > LIMIT:
                raise ConnectionError("Сообщение слишком велико.")
            try:
                msg = json.loads(self.rx[:end])
            except (ValueError, RecursionError) as exc:
                raise ConnectionError("Ошибка сетевого протокола.") from exc
            del self.rx[:end + 1]
            if not isinstance(msg, dict):
                raise ConnectionError("Некорректное сообщение.")
            messages.append(msg)
        if len(self.rx) > LIMIT:
            raise ConnectionError("Сообщение слишком велико.")
        return messages
