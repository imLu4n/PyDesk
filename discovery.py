"""
Descoberta por ID na rede local (estilo AnyDesk), sem servidor central.

Cada host tem um ID fixo de 9 digitos (persistido em ~/.acesso_remoto_id).
- O host roda um "responder" UDP: escuta perguntas "quem tem o ID X?" e responde
  com a porta do seu servidor TCP (o IP vem do remetente do pacote).
- O cliente faz `find_host(id)`: manda um broadcast UDP perguntando pelo ID e
  espera a resposta, obtendo (ip, porta) para entao conectar via TCP.

Funciona em LAN de subrede unica (broadcast 255.255.255.255). Nao atravessa
roteadores/internet.
"""

import os
import secrets
import socket
import time

DISCOVERY_PORT = 5001
_MAGIC = b"AR1"  # identifica nosso protocolo de descoberta
ID_FILE = os.path.join(os.path.expanduser("~"), ".acesso_remoto_id")


def get_or_create_id():
    """Le o ID salvo desta maquina ou cria um novo de 9 digitos e persiste."""
    try:
        with open(ID_FILE) as f:
            v = f.read().strip()
        if v.isdigit() and len(v) == 9:
            return v
    except OSError:
        pass

    digits = str(secrets.randbelow(9) + 1)  # primeiro digito 1-9
    digits += "".join(str(secrets.randbelow(10)) for _ in range(8))
    try:
        with open(ID_FILE, "w") as f:
            f.write(digits)
    except OSError:
        pass
    return digits


def format_id(s):
    """123456789 -> '123 456 789' (so para exibir)."""
    return f"{s[0:3]} {s[3:6]} {s[6:9]}" if len(s) == 9 else s


def normalize_id(s):
    """Mantem apenas digitos (remove espacos que o usuario possa digitar)."""
    return "".join(ch for ch in s if ch.isdigit())


def run_responder(my_id, tcp_port, stop_event=None, log=print):
    """Loop (host): responde quem perguntar pelo nosso ID. Rodar em thread."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    sock.bind(("", DISCOVERY_PORT))
    sock.settimeout(1.0)
    log(f"[descoberta] respondendo pelo ID {my_id} na porta {DISCOVERY_PORT}")

    while stop_event is None or not stop_event.is_set():
        try:
            data, addr = sock.recvfrom(1024)
        except socket.timeout:
            continue
        except OSError:
            break
        parts = data.split(b" ")
        if (len(parts) == 3 and parts[0] == _MAGIC and parts[1] == b"FIND"
                and parts[2].decode("ascii", "ignore") == my_id):
            sock.sendto(_MAGIC + b" HERE " + str(tcp_port).encode(), addr)
    sock.close()


def find_host(target_id, timeout=3.0):
    """
    (cliente) Pergunta na rede pelo ID e retorna (ip, porta_tcp) ou None.
    """
    target_id = normalize_id(target_id)
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    msg = _MAGIC + b" FIND " + target_id.encode()
    try:
        sock.sendto(msg, ("255.255.255.255", DISCOVERY_PORT))
    except OSError:
        sock.close()
        return None

    deadline = time.monotonic() + timeout
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            sock.close()
            return None
        sock.settimeout(remaining)
        try:
            data, addr = sock.recvfrom(1024)
        except socket.timeout:
            sock.close()
            return None
        parts = data.split(b" ")
        if len(parts) == 3 and parts[0] == _MAGIC and parts[1] == b"HERE":
            try:
                port = int(parts[2])
            except ValueError:
                continue
            sock.close()
            return addr[0], port
