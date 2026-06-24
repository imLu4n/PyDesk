"""
APP unificado de acesso remoto (LAN).

Um unico programa com tela inicial onde se escolhe o modo:
  - "Compartilhar minha tela"  -> vira HOST (mostra a senha; reusa host.run_server)
  - "Conectar a outro PC"      -> vira CLIENTE (reusa client.run_client)

Construido com tkinter (ja incluso no Python). A janela de controle em si
(quando voce conecta) usa pygame, herdada do modulo client.
"""

import socket
import threading
import tkinter as tk
from tkinter import messagebox, ttk

import host as H
import client as C
import discovery as D

PORT = 5000


def primary_ip():
    """Descobre o IP local (LAN) desta maquina, sem enviar pacotes de fato."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


class App:
    def __init__(self, root):
        self.root = root
        self.pending_client = None  # (ip, porta, senha) p/ rodar apos fechar a GUI
        root.title("Acesso Remoto")
        root.geometry("440x360")
        root.resizable(False, False)

        self.container = tk.Frame(root, padx=20, pady=20)
        self.container.pack(fill="both", expand=True)
        self.show_home()

    # ---------- util ----------
    def _clear(self):
        for w in self.container.winfo_children():
            w.destroy()

    # ---------- tela inicial ----------
    def show_home(self):
        self._clear()
        tk.Label(self.container, text="Acesso Remoto",
                 font=("Segoe UI", 18, "bold")).pack(pady=(10, 4))
        tk.Label(self.container, text="O que voce quer fazer?",
                 font=("Segoe UI", 10)).pack(pady=(0, 20))

        ttk.Button(self.container, text="🖥  Compartilhar minha tela\n(deixar esta maquina ser controlada)",
                   command=self.show_host).pack(fill="x", ipady=10, pady=6)
        ttk.Button(self.container, text="🔗  Conectar a outro PC\n(controlar outra maquina)",
                   command=self.show_client).pack(fill="x", ipady=10, pady=6)

        tk.Label(self.container, text="As duas maquinas devem estar na mesma rede local.",
                 font=("Segoe UI", 8), fg="gray").pack(side="bottom", pady=(20, 0))

    # ---------- modo HOST ----------
    def show_host(self):
        self._clear()
        tk.Label(self.container, text="Compartilhar minha tela",
                 font=("Segoe UI", 14, "bold")).pack(pady=(0, 10))

        tk.Label(self.container, text="Senha (deixe em branco para gerar automaticamente):",
                 font=("Segoe UI", 9)).pack(anchor="w")
        self.host_pwd = tk.Entry(self.container)
        self.host_pwd.pack(fill="x", pady=(0, 10))

        self.host_start_btn = ttk.Button(self.container, text="Iniciar compartilhamento",
                                          command=self.start_host)
        self.host_start_btn.pack(fill="x", ipady=6)

        ttk.Button(self.container, text="‹ Voltar",
                   command=self.show_home).pack(anchor="w", pady=(8, 0))

        self.host_info = tk.Label(self.container, text="", font=("Segoe UI", 10),
                                  justify="left")
        self.host_info.pack(anchor="w", pady=(12, 0))

    def start_host(self):
        password = self.host_pwd.get().strip() or H.gen_password()
        my_id = D.get_or_create_id()
        ip = primary_ip()

        # bind rapido para detectar porta ocupada antes de prosseguir
        try:
            test = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            test.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            test.bind(("0.0.0.0", PORT))
            test.close()
        except OSError as e:
            messagebox.showerror("Erro", f"Nao foi possivel abrir a porta {PORT}.\n"
                                          f"Ja existe um compartilhamento rodando?\n\n{e}")
            return

        self.host_start_btn.config(state="disabled")
        self.host_pwd.config(state="disabled")
        self.host_info.config(
            text=f"✅ Compartilhando!\n\n"
                 f"No outro PC, escolha 'Conectar a outro PC' e informe:\n\n"
                 f"    ID:    {D.format_id(my_id)}\n"
                 f"    Senha: {password}\n\n"
                 f"(IP {ip} — caso o ID nao funcione)\n\n"
                 f"Aguardando conexao...",
            fg="#1565c0")

        # servidor de tela (TCP) + responder de descoberta (UDP) em threads
        threading.Thread(
            target=H.run_server,
            kwargs=dict(host="0.0.0.0", port=PORT, password=password,
                        log=lambda m: None),
            daemon=True).start()
        threading.Thread(
            target=D.run_responder,
            kwargs=dict(my_id=my_id, tcp_port=PORT, log=lambda m: None),
            daemon=True).start()

    # ---------- modo CLIENTE ----------
    def show_client(self):
        self._clear()
        tk.Label(self.container, text="Conectar a outro PC",
                 font=("Segoe UI", 14, "bold")).pack(pady=(0, 10))

        tk.Label(self.container, text="ID do PC a controlar (ou IP):",
                 font=("Segoe UI", 9)).pack(anchor="w")
        self.cli_ip = tk.Entry(self.container)
        self.cli_ip.pack(fill="x", pady=(0, 10))

        tk.Label(self.container, text="Senha de acesso:",
                 font=("Segoe UI", 9)).pack(anchor="w")
        self.cli_pwd = tk.Entry(self.container, show="•")
        self.cli_pwd.pack(fill="x", pady=(0, 14))

        ttk.Button(self.container, text="Conectar",
                   command=self.start_client).pack(fill="x", ipady=6)
        ttk.Button(self.container, text="‹ Voltar",
                   command=self.show_home).pack(anchor="w", pady=(8, 0))

        self.cli_ip.focus_set()

    def start_client(self):
        alvo = self.cli_ip.get().strip()
        pwd = self.cli_pwd.get()
        if not alvo:
            messagebox.showwarning("Atencao", "Informe o ID (ou IP) do PC a controlar.")
            return

        if "." in alvo:
            # parece um IP: conecta direto
            ip, port = alvo, PORT
        else:
            # trata como ID: procura na rede local
            so_digitos = D.normalize_id(alvo)
            if len(so_digitos) != 9:
                messagebox.showwarning("Atencao",
                                       "O ID deve ter 9 digitos (ex.: 123 456 789).")
                return
            res = D.find_host(so_digitos, timeout=3.0)
            if res is None:
                messagebox.showerror(
                    "ID nao encontrado",
                    f"Nenhum PC com o ID {D.format_id(so_digitos)} respondeu na rede.\n\n"
                    "Verifique se o outro PC esta com 'Compartilhar minha tela' "
                    "ativo e se ambos estao na mesma rede local.")
                return
            ip, port = res

        # Fecha a GUI e roda o cliente (pygame) na thread principal logo apos.
        self.pending_client = (ip, port, pwd)
        self.root.destroy()


def main():
    root = tk.Tk()
    app = App(root)
    root.mainloop()

    # Apos fechar a janela: se o usuario pediu para conectar, roda o cliente aqui
    # (pygame precisa rodar na thread principal).
    if app.pending_client:
        ip, port, pwd = app.pending_client
        try:
            C.run_client(ip, port, pwd, log=lambda m: None)
        except PermissionError:
            _popup_error("Senha incorreta. Acesso negado.")
        except (ConnectionError, OSError):
            _popup_error(f"Nao foi possivel conectar a {ip}:{port}.\n"
                         "Verifique o IP, se o outro PC esta compartilhando "
                         "e se estao na mesma rede.")


def _popup_error(msg):
    r = tk.Tk()
    r.withdraw()
    messagebox.showerror("Falha na conexao", msg)
    r.destroy()


if __name__ == "__main__":
    main()
