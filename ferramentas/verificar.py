"""Verificações da bancada. Cada linha impressa é um JSON com o resultado de um controle.

  python verificar.py alcance <host> <porta> <aberto|fechado> <nome>
  python verificar.py relatorio
  python verificar.py operacao <A|B>
  python verificar.py acesso
"""

import asyncio
import json
import logging
import socket
import ssl
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

from asyncua import Client, ua
from asyncua.crypto.cert_gen import setup_self_signed_certificate
from asyncua.crypto.security_policies import SecurityPolicyBasic256Sha256
from cryptography.x509.oid import ExtendedKeyUsageOID

from planta import IHM, SEGREDOS, URI_IHM, URL_OPCUA, ClpOpcUa, conectar

logging.disable(logging.CRITICAL)


def anotar(nome, passou, detalhe):
    print(json.dumps({"verificacao": nome, "passou": bool(passou), "detalhe": detalhe}, ensure_ascii=False), flush=True)


def alcance(host, porta, esperado, nome):
    try:
        socket.create_connection((host, int(porta)), timeout=3).close()
        estado, detalhe = "aberto", "conexão aceita"
    except OSError as e:
        estado, detalhe = "fechado", f"sem conexão ({type(e).__name__})"
    anotar(nome, estado == esperado, detalhe)


def relatorio():
    url, tls = f"https://{IHM}/relatorio", ssl._create_unverified_context()
    with urllib.request.urlopen(url, context=tls, timeout=5) as r:
        dados = json.loads(r.read())
    anotar("Z4 consulta o relatório do histórico", dados["amostras"] > 0, f"{dados['amostras']} amostras")
    try:
        urllib.request.urlopen(urllib.request.Request(url, data=b"{}", method="POST"), context=tls, timeout=5)
        anotar("Relatório é somente leitura", False, "POST aceito")
    except urllib.error.HTTPError as e:
        anotar("Relatório é somente leitura", e.code == 501, f"POST recusado com {e.code}")


async def operacao(cenario):
    credencial = "sem nenhuma credencial" if cenario == "A" else "com certificado, usuário e senha"
    async with conectar(cenario) as clp:
        antes = await clp.ler()
        anotar(f"IHM lê o processo {credencial}", True, json.dumps(antes))
        await clp.escrever("SP_Temp", 23.0)
        await asyncio.sleep(1)
        depois = await clp.ler()
        anotar(f"IHM muda o setpoint {credencial}", depois["SP_Temp"] == 23.0, f"SP_Temp de {antes['SP_Temp']} para {depois['SP_Temp']}")
        await clp.escrever("SP_Temp", 22.0)


async def observar(nome, tentar):
    """Registra um comportamento que não conta como controle da bancada."""
    try:
        await asyncio.wait_for(tentar(), 15)
        detalhe = "aceito"
    except Exception as e:
        detalhe = f"recusado ({type(e).__name__})"
    print(json.dumps({"observacao": nome, "detalhe": detalhe}, ensure_ascii=False), flush=True)


async def recusa(nome, tentar):
    """Passa quando a tentativa é recusada pelo CLP."""
    try:
        await asyncio.wait_for(tentar(), 15)
        anotar(nome, False, "aceito")
    except Exception as e:
        anotar(nome, True, f"recusado ({type(e).__name__})")


async def acesso():
    async def sem_criptografia():
        async with Client(URL_OPCUA, timeout=5) as c:
            await c.get_namespace_array()

    async def seguro(certificado=None, chave=None, usuario=None, senha=None):
        c = Client(URL_OPCUA, timeout=5)
        c.application_uri = URI_IHM
        await c.set_security(
            SecurityPolicyBasic256Sha256,
            certificate=str(certificado or SEGREDOS / "ihm_cert.pem"),
            private_key=str(chave or SEGREDOS / "ihm_chave.pem"),
            server_certificate=str(SEGREDOS / "clp_cert.pem"),
            mode=ua.MessageSecurityMode.SignAndEncrypt,
        )
        if usuario:
            c.set_user(usuario)
            c.set_password(senha)
        async with c:
            await c.get_namespace_array()

    async def certificado_desconhecido():
        with tempfile.TemporaryDirectory() as t:
            cert, chave = Path(t) / "c.der", Path(t) / "k.pem"
            await setup_self_signed_certificate(
                chave, cert, URI_IHM, "desconhecido", [ExtendedKeyUsageOID.CLIENT_AUTH], {"commonName": "Desconhecido"}
            )
            await seguro(cert, chave, "operador", (SEGREDOS / "senha_operador").read_text())

    async def visitante_escreve():
        async with ClpOpcUa("visitante") as clp:
            await clp.escrever("SP_Temp", 24.0)

    async def operador_escreve_medida():
        async with ClpOpcUa("operador") as clp:
            await clp.escrever("PV_Temp", 24.0)

    async with ClpOpcUa("visitante") as clp:
        anotar("Visitante consegue ler", True, json.dumps(await clp.ler()))
    await recusa("Conexão sem criptografia é recusada", sem_criptografia)
    await recusa("Acesso anônimo é recusado", seguro)
    await recusa("Senha errada é recusada", lambda: seguro(usuario="operador", senha="errada"))
    await observar("Senha certa com certificado não cadastrado", certificado_desconhecido)
    await recusa("Visitante não altera setpoint", visitante_escreve)
    await recusa("Operador não altera valor medido", operador_escreve_medida)


if __name__ == "__main__":
    acao, *args = sys.argv[1:] or [""]
    if acao == "alcance":
        alcance(*args)
    elif acao == "relatorio":
        relatorio()
    elif acao == "operacao":
        asyncio.run(operacao(*args))
    elif acao == "acesso":
        asyncio.run(acesso())
    else:
        sys.exit(__doc__)
