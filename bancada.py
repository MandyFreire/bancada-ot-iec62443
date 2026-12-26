#!/usr/bin/env python3
"""Comanda a bancada OT. Só precisa de Python 3.10+ e Docker com Compose.

  python bancada.py subir          cria as zonas, com todos os conduítes fechados
  python bancada.py cenario A      Modbus TCP (ou B, OPC UA seguro)
  python bancada.py verificar      testa os controles do cenário ativo e grava a captura
  python bancada.py tudo           faz tudo acima, nos dois cenários
  python bancada.py ler            mostra os valores da sala
  python bancada.py escrever SP_Temp 23.0
  python bancada.py descer         remove os contêineres e as redes
"""

import json
import subprocess
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
SEGREDOS_IHM = RAIZ / "segredos" / "ihm"
PORTA = {"A": 502, "B": 4840}
CAPTURA = {"A": "cenario-a-modbus.pcap", "B": "cenario-b-opcua.pcap"}
CERT_CLP = "/workdir/core/src/drivers/plugins/python/opcua/certs/server_cert.pem"


def compose(*args, ler=False, falhar=True):
    r = subprocess.run(["docker", "compose", *args], cwd=RAIZ, text=True, encoding="utf-8", stdout=subprocess.PIPE if ler else None)
    if falhar and r.returncode:
        sys.exit(f"Falhou: docker compose {' '.join(args)}")
    return r.stdout if ler else r.returncode


def executar(servico, *cmd, **kw):
    return compose("exec", "-T", servico, *cmd, **kw)


def conduite(conjunto, porta=None):
    """Abre um conduíte na porta dada, ou fecha se não houver porta."""
    executar("firewall", "nft", "flush", "set", "inet", "bancada", conjunto)
    if porta:
        executar("firewall", "nft", "add", "element", "inet", "bancada", conjunto, f"{{ {porta} }}")


def subir():
    SEGREDOS_IHM.mkdir(parents=True, exist_ok=True)
    (SEGREDOS_IHM / "cenario").write_text("parado")
    compose("up", "-d")
    executar("engenharia", "python", "segredos.py")


def ativo():
    arq = SEGREDOS_IHM / "cenario"
    c = arq.read_text().strip() if arq.exists() else ""
    if c not in PORTA:
        sys.exit("Nenhum cenário ativo. Rode: python bancada.py cenario A")
    return c


def cenario(c):
    (SEGREDOS_IHM / "cenario").write_text("parado")
    conduite("porta_operacao")
    conduite("porta_engenharia", 8443)
    try:
        executar("engenharia", "python", "carregar.py", c)
    finally:
        conduite("porta_engenharia")
    if c == "B":
        # A IHM passa a confiar neste certificado, copiado por fora da rede.
        for _ in range(30):
            if compose("cp", f"clp:{CERT_CLP}", str(SEGREDOS_IHM / "clp_cert.pem"), falhar=False) == 0:
                break
            time.sleep(1)
        else:
            sys.exit("O CLP não gerou o certificado OPC UA")
    conduite("porta_operacao", PORTA[c])
    (SEGREDOS_IHM / "cenario").write_text(c)
    time.sleep(5)


def linhas(texto):
    return [json.loads(x) for x in texto.splitlines() if x.startswith("{")]


def analisar(c):
    """Lê a captura com o tshark e responde o que um observador da rede enxerga."""
    arq = f"/capturas/{CAPTURA[c]}"

    def tshark(filtro, *campos):
        extra = [x for f in campos for x in ("-e", f)]
        saida = executar("firewall", "tshark", "-r", arq, "-Y", filtro, "-T", "fields", *extra, ler=True)
        return [x for x in saida.splitlines() if x.strip()]

    if c == "A":
        escritas = tshark("modbus.func_code == 6 && tcp.dstport == 502", "modbus.regnum16", "modbus.regval_uint16")
        leituras = tshark("modbus.func_code == 3 && tcp.srcport == 502", "modbus.regval_uint16")
        visivel = [x.split("\t") for x in escritas]
        return [
            {
                "verificacao": "Captura mostra as escritas de setpoint em claro",
                "passou": ["0", "230"] in visivel,
                "detalhe": "; ".join(f"registrador {r} = {v}" for r, v in visivel),
            },
            {
                "verificacao": "Captura mostra os valores lidos em claro",
                "passou": len(leituras) > 0,
                "detalhe": f"{len(leituras)} respostas legíveis; a primeira traz {leituras[0] if leituras else '-'}",
            },
        ]
    politicas = set(tshark("opcua.security.spu", "opcua.security.spu"))
    segura = "http://opcfoundation.org/UA/SecurityPolicy#Basic256Sha256"
    dados = (RAIZ / "capturas" / CAPTURA[c]).read_bytes()
    senha = (SEGREDOS_IHM / "senha_operador").read_bytes()
    procurados = {"nome da variável": b"Sala.SP_Temp", "usuário": b"operador", "senha": senha}
    achados = [n for n, b in procurados.items() if b in dados]
    return [
        {
            "verificacao": "Canal seguro usa Basic256Sha256",
            "passou": segura in politicas,
            "detalhe": "políticas vistas: " + ", ".join(sorted(p.split("#")[-1] for p in politicas)) + " (None é a tentativa sem criptografia, que foi recusada)",
        },
        {
            "verificacao": "Captura não revela variável, usuário nem senha",
            "passou": not achados and b"opc.tcp://" in dados,
            "detalhe": f"em claro: {', '.join(achados) or 'nada disso'}; aparecem o endereço do servidor e os certificados",
        },
    ]


def verificar(c):
    outro = "B" if c == "A" else "A"
    conduite("porta_engenharia")
    captura = subprocess.Popen(
        ["docker", "compose", "exec", "-T", "firewall", "timeout", "40", "sh", "-c",
         f"exec tcpdump -q -U -i $(ip -o -4 addr show | awk '/10.62.2.2/ {{print $2}}') -w /capturas/{CAPTURA[c]} "
         f"host 10.62.1.10 and tcp port {PORTA[c]}"],
        cwd=RAIZ, stderr=subprocess.DEVNULL,
    )  # fmt: skip
    time.sleep(2)

    def alcance(servico, porta, nome):
        return linhas(executar(servico, "python", "verificar.py", "alcance", "10.62.1.10", str(porta), "fechado", nome, ler=True))

    r = linhas(executar("ihm", "python", "verificar.py", "operacao", c, ler=True, falhar=False))
    if c == "B":
        r += linhas(executar("ihm", "python", "verificar.py", "acesso", ler=True, falhar=False))
    executar("firewall", "pkill", "tcpdump", falhar=False)
    captura.wait()
    r += alcance("corporativo", PORTA[c], "Z4 não alcança o protocolo do CLP")
    r += alcance("corporativo", 8443, "Z4 não alcança a programação do CLP")
    r += alcance("engenharia", 8443, "Z3 não alcança o CLP fora da manutenção")
    r += alcance("ihm", PORTA[outro], "Z2 não alcança a porta do outro protocolo")
    r += linhas(executar("corporativo", "python", "verificar.py", "relatorio", ler=True, falhar=False))
    r += analisar(c)

    esperadas = 10 if c == "A" else 16
    controles = [x for x in r if "passou" in x]
    (RAIZ / "resultados").mkdir(exist_ok=True)
    (RAIZ / "resultados" / f"cenario-{c.lower()}.json").write_text(json.dumps(r, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"\nCenário {c}")
    for x in r:
        if "observacao" in x:
            print(f"  NOTA  {x['observacao']}: {x['detalhe']}")
            continue
        print(f"  {'OK   ' if x['passou'] else 'FALHA'} {x['verificacao']}: {x['detalhe']}")
    bons = sum(x["passou"] for x in controles)
    print(f"  {bons} de {esperadas} verificações passaram")
    return bons == esperadas == len(controles)


def main():
    acao, *args = sys.argv[1:] or [""]
    if acao == "subir":
        subir()
    elif acao == "cenario" and args and args[0].upper() in PORTA:
        cenario(args[0].upper())
    elif acao == "verificar":
        sys.exit(0 if verificar(ativo()) else 1)
    elif acao == "tudo":
        subir()
        ok = []
        for c in PORTA:
            cenario(c)
            ok.append(verificar(c))
        sys.exit(0 if all(ok) else 1)
    elif acao in ("ler", "escrever"):
        ativo()
        executar("ihm", "python", "ihm.py", acao, *args)
    elif acao == "descer":
        compose("down")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
