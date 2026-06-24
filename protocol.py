"""
Protocolo de rede do app de acesso remoto (LAN).

Framing de mensagem sobre TCP:
    [1 byte tipo][4 bytes length big-endian][payload de `length` bytes]

TCP e' full-duplex: cada lado pode ter uma thread lendo e outra escrevendo.
Para evitar entrelacar bytes de escritas concorrentes, todo `send_msg` usa um Lock.
"""

import hashlib
import hmac
import struct
import threading

# ---- Tipos de mensagem ----
# autenticacao (challenge-response HMAC, antes de qualquer outra coisa)
MSG_CHALLENGE = 0x03    # host->cliente: nonce(16 bytes) aleatorio
MSG_AUTH = 0x04         # cliente->host: HMAC-SHA256(senha, nonce) = 32 bytes
MSG_AUTH_RESULT = 0x05  # host->cliente: 1 byte (1=ok, 0=falha)

# host -> cliente
MSG_HELLO = 0x02   # payload: width(uint16), height(uint16) da tela do host
MSG_FRAME = 0x01   # payload: bytes JPEG do frame

# cliente -> host
MSG_MOUSE_MOVE = 0x10    # payload: x(float32 0..1), y(float32 0..1)
MSG_MOUSE_BUTTON = 0x11  # payload: button(uint8), pressed(uint8)
MSG_MOUSE_SCROLL = 0x12  # payload: dx(int16), dy(int16)
MSG_KEY = 0x13           # payload: pressed(uint8), keyname_len(uint8), keyname(utf-8)

_HEADER = struct.Struct(">BI")  # tipo (1) + length (4)


def send_msg(sock, lock: threading.Lock, msg_type: int, payload: bytes = b"") -> None:
    """Empacota e envia uma mensagem de forma atomica (protegida por lock)."""
    header = _HEADER.pack(msg_type, len(payload))
    with lock:
        sock.sendall(header + payload)


def recv_exact(sock, n: int) -> bytes:
    """Le exatamente n bytes do socket. Lanca ConnectionError se a conexao cair."""
    chunks = []
    remaining = n
    while remaining > 0:
        chunk = sock.recv(remaining)
        if not chunk:
            raise ConnectionError("conexao encerrada pelo outro lado")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def recv_msg(sock):
    """Le uma mensagem completa. Retorna (msg_type, payload)."""
    header = recv_exact(sock, _HEADER.size)
    msg_type, length = _HEADER.unpack(header)
    payload = recv_exact(sock, length) if length else b""
    return msg_type, payload


def auth_digest(password: str, nonce: bytes) -> bytes:
    """HMAC-SHA256 da senha sobre o nonce. Usado por host e cliente."""
    return hmac.new(password.encode("utf-8"), nonce, hashlib.sha256).digest()
