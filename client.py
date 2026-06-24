"""
CLIENTE do app de acesso remoto.

A maquina onde este script roda CONTROLA o host:
  - recebe frames JPEG e os exibe numa janela;
  - captura mouse/teclado na janela e envia os eventos ao host.

Uso:
    python client.py --host <IP_DO_HOST> [--port 5000]
"""

import argparse
import getpass
import io
import os
import socket
import struct
import threading

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")  # nao escrever no stdout
import pygame

import protocol as P

# Botoes pygame (1=esq,2=meio,3=dir) -> codigo do protocolo (0=esq,1=meio,2=dir)
_BUTTON_MAP = {1: 0, 2: 1, 3: 2}

# Teclas especiais pygame -> nomes que o host entende
_KEY_NAMES = {
    pygame.K_RETURN: "enter", pygame.K_ESCAPE: "esc",
    pygame.K_BACKSPACE: "backspace", pygame.K_TAB: "tab",
    pygame.K_SPACE: "space", pygame.K_DELETE: "delete",
    pygame.K_UP: "up", pygame.K_DOWN: "down",
    pygame.K_LEFT: "left", pygame.K_RIGHT: "right",
    pygame.K_HOME: "home", pygame.K_END: "end",
    pygame.K_PAGEUP: "page_up", pygame.K_PAGEDOWN: "page_down",
    pygame.K_INSERT: "insert", pygame.K_CAPSLOCK: "caps_lock",
    pygame.K_LSHIFT: "shift", pygame.K_RSHIFT: "shift",
    pygame.K_LCTRL: "ctrl", pygame.K_RCTRL: "ctrl",
    pygame.K_LALT: "alt", pygame.K_RALT: "alt",
    pygame.K_LMETA: "cmd", pygame.K_RMETA: "cmd",
    pygame.K_LSUPER: "cmd", pygame.K_RSUPER: "cmd",
    pygame.K_F1: "f1", pygame.K_F2: "f2", pygame.K_F3: "f3",
    pygame.K_F4: "f4", pygame.K_F5: "f5", pygame.K_F6: "f6",
    pygame.K_F7: "f7", pygame.K_F8: "f8", pygame.K_F9: "f9",
    pygame.K_F10: "f10", pygame.K_F11: "f11", pygame.K_F12: "f12",
}


class FrameStore:
    """Guarda o frame mais recente recebido (thread-safe)."""

    def __init__(self):
        self.surface = None
        self.lock = threading.Lock()
        self.running = True

    def set(self, surface):
        with self.lock:
            self.surface = surface

    def get(self):
        with self.lock:
            return self.surface


def receiver(sock, store):
    """Thread: recebe HELLO + frames e atualiza o FrameStore."""
    try:
        while store.running:
            msg_type, payload = P.recv_msg(sock)
            if msg_type == P.MSG_FRAME:
                surface = pygame.image.load(io.BytesIO(payload), "frame.jpg")
                store.set(surface)
            # HELLO ja foi lido em main() antes de iniciar esta thread
    except (ConnectionError, OSError):
        pass
    finally:
        store.running = False


def key_name(event):
    """Traduz um evento de tecla pygame para um nome enviavel ao host."""
    if event.key in _KEY_NAMES:
        return _KEY_NAMES[event.key]
    if event.unicode and event.unicode.isprintable():
        return event.unicode
    name = pygame.key.name(event.key)
    return name if len(name) == 1 else None


def run_client(host, port=5000, password="", log=print):
    """
    Conecta ao host, autentica e abre a janela de controle (pygame).
    Lanca ConnectionError/PermissionError em caso de falha (a GUI trata).
    Reutilizado pela CLI e pela GUI.
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.connect((host, port))
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    send_lock = threading.Lock()
    log(f"[cliente] conectado a {host}:{port}")

    # Autenticacao: responde ao desafio do host com HMAC da senha
    msg_type, nonce = P.recv_msg(sock)
    if msg_type != P.MSG_CHALLENGE:
        sock.close()
        raise RuntimeError("handshake invalido: esperava CHALLENGE")
    P.send_msg(sock, send_lock, P.MSG_AUTH, P.auth_digest(password, nonce))
    msg_type, payload = P.recv_msg(sock)
    if msg_type != P.MSG_AUTH_RESULT or payload != b"\x01":
        sock.close()
        raise PermissionError("Senha incorreta - acesso negado.")
    log("[cliente] autenticado com sucesso.")

    # Handshake: primeiro msg deve ser HELLO com as dimensoes do host
    msg_type, payload = P.recv_msg(sock)
    if msg_type != P.MSG_HELLO:
        sock.close()
        raise RuntimeError("handshake invalido: esperava HELLO")
    host_w, host_h = struct.unpack(">HH", payload)
    log(f"[cliente] tela do host: {host_w}x{host_h}")

    pygame.init()
    win = pygame.display.set_mode((1280, 720), pygame.RESIZABLE)
    pygame.display.set_caption(f"Acesso Remoto - {host}")
    clock = pygame.time.Clock()

    store = FrameStore()
    threading.Thread(target=receiver, args=(sock, store), daemon=True).start()

    def send(msg_type, payload=b""):
        try:
            P.send_msg(sock, send_lock, msg_type, payload)
        except (ConnectionError, OSError):
            store.running = False

    # Area onde o frame e' desenhado (atualizada a cada draw) p/ mapear coords
    blit_rect = pygame.Rect(0, 0, *win.get_size())

    while store.running:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                store.running = False

            elif event.type == pygame.MOUSEMOTION:
                if blit_rect.w and blit_rect.h and blit_rect.collidepoint(event.pos):
                    nx = (event.pos[0] - blit_rect.x) / blit_rect.w
                    ny = (event.pos[1] - blit_rect.y) / blit_rect.h
                    send(P.MSG_MOUSE_MOVE, struct.pack(">ff", nx, ny))

            elif event.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
                if event.button in _BUTTON_MAP:
                    pressed = 1 if event.type == pygame.MOUSEBUTTONDOWN else 0
                    send(P.MSG_MOUSE_BUTTON,
                         struct.pack(">BB", _BUTTON_MAP[event.button], pressed))
                elif event.button in (4, 5):  # roda do mouse
                    dy = 1 if event.button == 4 else -1
                    send(P.MSG_MOUSE_SCROLL, struct.pack(">hh", 0, dy))

            elif event.type in (pygame.KEYDOWN, pygame.KEYUP):
                name = key_name(event)
                if name:
                    pressed = 1 if event.type == pygame.KEYDOWN else 0
                    nb = name.encode("utf-8")
                    send(P.MSG_KEY,
                         struct.pack(">BB", pressed, len(nb)) + nb)

        # --- desenha o frame mais recente, mantendo proporcao ---
        win.fill((0, 0, 0))
        surface = store.get()
        if surface:
            ww, wh = win.get_size()
            fw, fh = surface.get_size()
            scale = min(ww / fw, wh / fh)
            dw, dh = int(fw * scale), int(fh * scale)
            scaled = pygame.transform.smoothscale(surface, (dw, dh))
            blit_rect = pygame.Rect((ww - dw) // 2, (wh - dh) // 2, dw, dh)
            win.blit(scaled, blit_rect.topleft)
        pygame.display.flip()
        clock.tick(60)

    pygame.quit()
    sock.close()
    log("[cliente] encerrado.")


def main():
    ap = argparse.ArgumentParser(description="Cliente (controla o host)")
    ap.add_argument("--host", required=True, help="IP do host a controlar")
    ap.add_argument("--port", type=int, default=5000)
    ap.add_argument("--password", default=None,
                    help="senha de acesso (se omitida, sera solicitada)")
    args = ap.parse_args()

    password = args.password or getpass.getpass("Senha de acesso: ")
    try:
        run_client(args.host, args.port, password)
    except PermissionError as e:
        print(f"[cliente] {e}")
    except (ConnectionError, OSError) as e:
        print(f"[cliente] falha de conexao: {e}")


if __name__ == "__main__":
    main()
