# PyDesk 🖥️🔗

**Acesso remoto simples para rede local (LAN)** — estilo AnyDesk, em Python.
Controle outro PC pela rede digitando apenas um **ID**, sem decorar endereços IP e
sem servidor na nuvem.

> ⚠️ Funciona apenas na **mesma rede local** (mesma sub-rede). Não atravessa a
> internet.

---

## ✨ Recursos

- 🔗 **Conexão por ID** (9 dígitos) — descoberta automática na rede via UDP broadcast
- 🔒 **Senha de acesso** com autenticação segura (challenge-response HMAC-SHA256 — a
  senha nunca trafega pela rede)
- 🖱️ **Controle total** de mouse e teclado
- 🖥️ **Tela em tempo real** (captura via `mss`, compressão JPEG)
- 🪟 **App único** com interface gráfica — escolhe ser controlado ou controlar
- 💻 **Cross-platform**: Windows, Linux e macOS

---

## ⬇️ Instalação (Windows)

Baixe o **`PyDesk.exe`** na página de
[**Releases**](../../releases) e execute — é só dar duplo-clique, não precisa
instalar Python.

## ▶️ Como usar

1. **No PC que será controlado:** abra o PyDesk → **"Compartilhar minha tela"**.
   Ele mostra o **ID** e a **senha**. Anote.
2. **No PC que vai controlar:** abra o PyDesk → **"Conectar a outro PC"** → digite
   o **ID** e a **senha** do outro PC → **Conectar**.

Uma janela abre com a tela do outro PC e o controle já funciona. 🎉

---

## 🐍 Rodando pelo código-fonte

```bash
pip install -r requirements.txt
python app.py
```

Também dá para usar via linha de comando (sem a interface):

```bash
# no PC controlado
python host.py --password minhasenha

# no PC que controla
python client.py --host 192.168.0.42 --password minhasenha
```

### Gerar o executável

```bash
pip install pyinstaller
python -m PyInstaller --onefile --windowed --name PyDesk \
    --collect-all pygame --collect-all pynput --collect-all mss app.py
```

---

## ⚙️ Como funciona

```
  CLIENTE                              HOST (controlado)
  ───────                              ─────────────────
  "quem tem o ID 123 456 789?"  ──▶    responde com seu IP   (descoberta UDP :5001)
  conecta por TCP + senha       ──▶    autentica (HMAC)
  janela (pygame)               ◀──    captura de tela (JPEG) (stream TCP :5000)
  mouse / teclado               ──▶    reproduz input (pynput)
```

| Arquivo | Papel |
|---------|-------|
| `app.py` | Interface gráfica unificada (tkinter) |
| `discovery.py` | Descoberta por ID na LAN (UDP broadcast) |
| `host.py` | Lado controlado: captura de tela + reprodução de input |
| `client.py` | Lado controlador: viewer + captura de input |
| `protocol.py` | Protocolo de rede (framing + autenticação) |

---

## 🔐 Segurança

- A **senha** é verificada por **challenge-response HMAC-SHA256** e nunca trafega em
  texto puro.
- Porém o **conteúdo** (tela e eventos de input) ainda trafega **sem criptografia**.
  Use apenas em redes locais confiáveis. (Cifrar via TLS é um próximo passo
  planejado.)

## 🛠️ Permissões por sistema

- **Windows:** pode aparecer aviso do Firewall na 1ª vez — permita na rede privada.
- **macOS:** autorize **Gravação de Tela** e **Acessibilidade** em
  *Ajustes → Privacidade e Segurança*.
- **Linux:** funciona bem em **X11**; no Wayland a captura/input é restrita.

## 🗺️ Roadmap

- [ ] Criptografia do tráfego (TLS)
- [ ] Codec de vídeo (H.264) no lugar de JPEG por frame
- [ ] Conexão pela internet (servidor de rendezvous + NAT traversal)
- [ ] Suporte a múltiplos monitores

## 📄 Licença

[MIT](LICENSE) © Luan (imLu4n)
