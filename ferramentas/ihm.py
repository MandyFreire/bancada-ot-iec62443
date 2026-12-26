"""IHM de linha de comando e histórico da Z2.

  python ihm.py servir                   lê o CLP a cada segundo e publica o relatório em HTTPS (somente leitura)
  python ihm.py ler                      mostra os valores atuais
  python ihm.py escrever SP_Temp 23.0    muda um setpoint
"""

import asyncio
import datetime as dt
import json
import ssl
import sys
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from planta import SEGREDOS, SETPOINTS, conectar

historico = deque(maxlen=3600)


def cenario_ativo():
    arquivo = SEGREDOS / "cenario"
    return arquivo.read_text().strip() if arquivo.exists() else ""


class Relatorio(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/relatorio":
            self.send_error(404)
            return
        corpo = json.dumps({"amostras": len(historico), "ultimas": list(historico)[-10:]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(corpo)

    def log_message(self, *_):
        pass


def publicar():
    while not (SEGREDOS / "ihm_cert.pem").exists():
        time.sleep(1)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(SEGREDOS / "ihm_cert.pem", SEGREDOS / "ihm_chave.pem")
    servidor = ThreadingHTTPServer(("0.0.0.0", 443), Relatorio)
    servidor.socket = ctx.wrap_socket(servidor.socket, server_side=True, do_handshake_on_connect=False)
    servidor.serve_forever()


async def coletar():
    while True:
        cenario = cenario_ativo()
        if cenario not in ("A", "B"):
            await asyncio.sleep(1)
            continue
        try:
            async with conectar(cenario) as clp:
                while cenario_ativo() == cenario:
                    agora = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
                    historico.append({"hora": agora, "cenario": cenario, **await clp.ler()})
                    await asyncio.sleep(1)
        except Exception as e:
            print(f"Sem leitura do CLP: {type(e).__name__}: {e}", flush=True)
            await asyncio.sleep(2)


async def uma_vez(acao, *args):
    async with conectar(cenario_ativo()) as clp:
        if acao == "escrever":
            nome, valor = args
            if nome not in SETPOINTS:
                sys.exit(f"Só é possível escrever em: {', '.join(SETPOINTS)}")
            await clp.escrever(nome, float(valor))
            await asyncio.sleep(0.5)
        print(json.dumps(await clp.ler()))


if __name__ == "__main__":
    acao = sys.argv[1] if len(sys.argv) > 1 else ""
    if acao == "servir":
        threading.Thread(target=publicar, daemon=True).start()
        asyncio.run(coletar())
    elif acao in ("ler", "escrever"):
        asyncio.run(uma_vez(*sys.argv[1:]))
    else:
        sys.exit(__doc__)
