"""
HOST do app de acesso remoto.

A maquina onde este script roda sera CONTROLADA:
  - captura a tela e envia frames JPEG ao cliente;
  - recebe eventos de mouse/teclado do cliente e os reproduz localmente.

Uso:
    python host.py [--host 0.0.0.0] [--port 5000] [--fps 15]
                   [--quality 60] [--scale 1.0] [--password SENHA]
"""

import argparse
import hmac
import io
import secrets
import socket
import string
import struct
import threading

import mss
from PIL import Image
from pynput.mouse import Button, Controller as MouseController
from pynput.keyboard import Key, Controller as KeyboardController

import protocol as P

# Botoes vindos do cliente (0=esq, 1=meio, 2=dir) -> pynput
_BUTTONS = {0: Button.left, 1: Button.middle, 2: Button.right}

# Teclas especiais (nomes enviados pelo cliente) -> pynput Key
_SPECIAL_KEYS = {
    "enter": Key.enter, "esc": Key.esc, "backspace": Key.backspace,
    "tab": Key.tab, "space": Key.space, "delete": Key.delete,
    "up": Key.up, "down": Key.down, "left": Key.left, "right": Key.right,
    "home": Key.home, "end": Key.end, "page_up": Key.page_up,
    "page_down": Key.page_down, "insert": Key.insert,
    "shift": Key.shift, "ctrl": Key.ctrl, "alt": Key.alt, "cmd": Key.cmd,
    "caps_lock": Key.caps_lock,
    "f1": Key.f1, "f2": Key.f2, "f3": Key.f3, "f4": Key.f4, "f5": Key.f5,
    "f6": Key.f6, "f7": Key.f7, "f8": Key.f8, "f9": Key.f9, "f10": Key.f10,
    "f11": Key.f11, "f12": Key.f12,
}


def input_loop(conn, mouse, keyboard, screen_w, screen_h):
    """Recebe eventos do cliente e os reproduz no host."""
    try:
        while True:
            msg_type, payload = P.recv_msg(conn)

            if msg_type == P.MSG_MOUSE_MOVE:
                nx, ny = struct.unpack(">ff", payload)
                mouse.position = (int(nx * screen_w), int(ny * screen_h))

            elif msg_type == P.MSG_MOUSE_BUTTON:
                btn_code, pressed = struct.unpack(">BB", payload)
                btn = _BUTTONS.get(btn_code)
                if btn:
                    (mouse.press if pressed else mouse.release)(btn)

            elif msg_type == P.MSG_MOUSE_SCROLL:
                dx, dy = struct.unpack(">hh", payload)
                mouse.scroll(dx, dy)

            elif msg_type == P.MSG_KEY:
                pressed, name_len = struct.unpack(">BB", payload[:2])
                name = payload[2:2 + name_len].decode("utf-8")
                key = _SPECIAL_KEYS.get(name, name)  # char literal cai no `name`
                try:
                    (keyboard.press if pressed else keyboard.release)(key)
                except Exception:
                    pass  # tecla nao mapeavel, ignora
    except (ConnectionError, OSError):
        pass  # cliente desconectou; encerra a thread silenciosamente


def capture_loop(conn, send_lock, monitor, fps, quality, scale):
    """Captura a tela e envia frames JPEG. Pula frames identicos ao anterior."""
    frame_interval = 1.0 / fps
    last_hash = None
    import time

    with mss.MSS() as sct:
        while True:
            t0 = time.time()
            shot = sct.grab(monitor)
            img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")

            if scale != 1.0:
                img = img.resize(
                    (int(img.width * scale), int(img.height * scale)),
                    Image.BILINEAR,
                )

            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=quality)
            data = buf.getvalue()

            h = hash(data)
            if h != last_hash:  # so envia se a tela mudou
                last_hash = h
                P.send_msg(conn, send_lock, P.MSG_FRAME, data)

            dt = time.time() - t0
            if dt < frame_interval:
                time.sleep(frame_interval - dt)


def gen_password(length=10):
    """Gera uma senha aleatoria legivel (letras + digitos, sem ambiguos)."""
    alphabet = "".join(c for c in string.ascii_letters + string.digits
                       if c not in "0OoIl1")
    return "".join(secrets.choice(alphabet) for _ in range(length))


def authenticate(conn, send_lock, password):
    """Challenge-response HMAC. Retorna True se o cliente provou saber a senha."""
    nonce = secrets.token_bytes(16)
    P.send_msg(conn, send_lock, P.MSG_CHALLENGE, nonce)

    msg_type, payload = P.recv_msg(conn)
    if msg_type != P.MSG_AUTH:
        return False

    expected = P.auth_digest(password, nonce)
    ok = hmac.compare_digest(expected, payload)  # comparacao em tempo constante
    P.send_msg(conn, send_lock, P.MSG_AUTH_RESULT, b"\x01" if ok else b"\x00")
    return ok


def serve_one(conn, addr, password, fps, quality, scale, log=print):
    log(f"[host] cliente conectado: {addr}")
    send_lock = threading.Lock()

    if not authenticate(conn, send_lock, password):
        log(f"[host] autenticacao FALHOU para {addr} - conexao recusada")
        return
    log(f"[host] autenticacao OK para {addr}")

    with mss.MSS() as sct:
        monitor = sct.monitors[1]  # monitor primario
        screen_w, screen_h = monitor["width"], monitor["height"]

    # Handshake HELLO: envia dimensoes reais da tela do host
    P.send_msg(conn, send_lock, P.MSG_HELLO, struct.pack(">HH", screen_w, screen_h))

    mouse = MouseController()
    keyboard = KeyboardController()

    t_in = threading.Thread(
        target=input_loop,
        args=(conn, mouse, keyboard, screen_w, screen_h),
        daemon=True,
    )
    t_in.start()

    # captura roda na thread atual (bloqueia ate desconectar)
    capture_loop(conn, send_lock, monitor, fps, quality, scale)


def run_server(host="0.0.0.0", port=5000, fps=15, quality=60, scale=1.0,
               password=None, log=print, stop_event=None):
    """
    Sobe o servidor do host e atende conexoes ate stop_event (se houver).
    `password` ja deve vir definida. Reutilizado pela CLI e pela GUI.
    """
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind((host, port))
    srv.listen(1)
    log(f"[host] aguardando conexao em {host}:{port} ...")

    while stop_event is None or not stop_event.is_set():
        conn, addr = srv.accept()
        conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        try:
            serve_one(conn, addr, password, fps, quality, scale, log)
        except (ConnectionError, OSError) as e:
            log(f"[host] cliente desconectou: {e}")
        finally:
            conn.close()
            log("[host] aguardando nova conexao ...")


def main():
    ap = argparse.ArgumentParser(description="Host (maquina controlada)")
    ap.add_argument("--host", default="0.0.0.0", help="IP para escutar")
    ap.add_argument("--port", type=int, default=5000)
    ap.add_argument("--fps", type=int, default=15)
    ap.add_argument("--quality", type=int, default=60, help="qualidade JPEG 1-95")
    ap.add_argument("--scale", type=float, default=1.0, help="fator de escala da tela")
    ap.add_argument("--password", default=None,
                    help="senha de acesso (se omitida, uma aleatoria e' gerada)")
    args = ap.parse_args()

    # Senha: usa a fornecida ou gera uma aleatoria
    if not args.password:
        args.password = gen_password()
        origem = "gerada automaticamente"
    else:
        origem = "definida por voce"

    print("=" * 44)
    print(f"  SENHA DE ACESSO ({origem}):")
    print(f"      {args.password}")
    print("  Informe esta senha no cliente para conectar.")
    print("=" * 44)

    run_server(args.host, args.port, args.fps, args.quality, args.scale,
               args.password)


if __name__ == "__main__":
    main()
