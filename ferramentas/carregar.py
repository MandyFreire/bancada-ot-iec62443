"""Carrega a lógica da sala no CLP pela Z3, com um único protocolo ativo.

  python carregar.py A    Modbus TCP na porta 502
  python carregar.py B    OPC UA na porta 4840, só com assinatura e criptografia
"""

import io
import json
import ssl
import sys
import time
import urllib.error
import urllib.request
import uuid
import zipfile
from pathlib import Path

import bcrypt

from planta import CLP, NAMESPACE, SETPOINTS, VARIAVEIS

API = f"https://{CLP}:8443/api/"
PROGRAMA = Path("/programa")
SEGREDOS = Path("/segredos")
# O runtime usa um certificado autoassinado gerado na primeira partida.
TLS = ssl._create_unverified_context()


def chamar(rota, dados=None, token=None, tipo="application/json"):
    req = urllib.request.Request(API + rota, data=dados)
    if dados is not None:
        req.add_header("Content-Type", tipo)
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, context=TLS, timeout=30) as r:
        return json.loads(r.read())


def entrar():
    cred = {"username": "engenharia", "password": (SEGREDOS / "engenharia/senha_admin").read_text(), "role": "admin"}
    for _ in range(60):
        try:
            try:
                chamar("create-user", json.dumps(cred).encode())
            except urllib.error.HTTPError as e:
                if e.code not in (401, 409):
                    raise
            return chamar("login", json.dumps(cred).encode())["access_token"]
        except (urllib.error.URLError, ConnectionError, TimeoutError) as e:
            if isinstance(e, urllib.error.HTTPError) and e.code < 500:
                raise
            time.sleep(2)
    sys.exit("O CLP não respondeu na porta 8443")


def conf_modbus():
    return {
        "network_configuration": {"host": "0.0.0.0", "port": 502},
        "buffer_mapping": {
            "holding_registers": {"qw_count": 6, "mw_count": 0, "md_count": 0, "ml_count": 0},
            "coils": {"qx_bits": 1, "mx_bits": 0},
            "discrete_inputs": {"ix_bits": 0},
            "input_registers": {"iw_count": 0},
        },
    }


def conf_opcua():
    mapa = {f["path"].upper(): f for f in json.loads((PROGRAMA / "debug-map.json").read_text())["leaves"]}

    def variavel(nome):
        folha = mapa[f"INSTANCE0.{nome.upper()}"]
        operador = "rw" if nome in SETPOINTS else "r"
        return {
            "node_id": f"Sala.{nome}",
            "browse_name": nome,
            "display_name": nome,
            "datatype": folha["type"],
            "size": folha["size"],
            "description": "",
            "arr": folha["arrayIdx"],
            "elem": folha["elemIdx"],
            "permissions": {"viewer": "r", "operator": operador, "engineer": "rw"},
        }

    def usuario(nome, papel):
        senha = (SEGREDOS / f"ihm/senha_{nome}").read_bytes()
        return {
            "type": "password",
            "username": nome,
            "password_hash": bcrypt.hashpw(senha, bcrypt.gensalt()).decode(),
            "certificate_id": None,
            "role": papel,
        }

    return [
        {
            "name": "opcua_server",
            "protocol": "OPC-UA",
            "config": {
                "format_version": 2,
                "server": {
                    "name": "CLP da sala",
                    "application_uri": "urn:bancada-ot:clp",
                    "product_uri": "urn:bancada-ot:openplc",
                    "endpoint_url": f"opc.tcp://{CLP}:4840/openplc/opcua",
                    "security_profiles": [
                        {
                            "name": "seguro",
                            "enabled": True,
                            "security_policy": "Basic256Sha256",
                            "security_mode": "SignAndEncrypt",
                            "auth_methods": ["Username"],
                            "anonymous_role": "viewer",
                        }
                    ],
                },
                "security": {
                    "server_certificate_strategy": "auto_self_signed",
                    "server_certificate_custom": None,
                    "server_private_key_custom": None,
                    "trusted_client_certificates": [
                        {"id": "ihm", "pem": (SEGREDOS / "ihm/ihm_cert.pem").read_text()}
                    ],
                },
                "users": [usuario("operador", "operator"), usuario("visitante", "viewer")],
                "cycle_time_ms": 100,
                "address_space": {
                    "namespace_uri": NAMESPACE,
                    "variables": [variavel(n) for n in [*VARIAVEIS, "Alarme"]],
                    "structures": [],
                    "arrays": [],
                },
            },
        }
    ]


def pacote(cenario):
    memoria = io.BytesIO()
    with zipfile.ZipFile(memoria, "w", zipfile.ZIP_DEFLATED) as z:
        for arq in sorted(PROGRAMA.rglob("*")):
            if arq.is_file():
                z.write(arq, arq.relative_to(PROGRAMA).as_posix())
        # O runtime liga só os protocolos cujo arquivo de configuração vem no pacote.
        if cenario == "A":
            z.writestr("conf/modbus_slave.json", json.dumps(conf_modbus()))
        else:
            z.writestr("conf/opcua.json", json.dumps(conf_opcua()))
    return memoria.getvalue()


def enviar(token, dados):
    limite = uuid.uuid4().hex
    corpo = (
        f'--{limite}\r\nContent-Disposition: form-data; name="file"; filename="program.zip"\r\n'
        "Content-Type: application/zip\r\n\r\n"
    ).encode() + dados + f"\r\n--{limite}--\r\n".encode()
    r = chamar("upload-file", corpo, token, f"multipart/form-data; boundary={limite}")
    if r.get("UploadFileFail"):
        sys.exit(r["UploadFileFail"])
    for _ in range(120):
        r = chamar("compilation-status", token=token)
        if r["status"] == "SUCCESS":
            return
        if r["status"] == "FAILED":
            sys.exit("\n".join(r["logs"][-30:]))
        time.sleep(1)
    sys.exit("A compilação não terminou em 2 minutos")


def main(cenario):
    token = entrar()
    enviar(token, pacote(cenario))
    for _ in range(20):
        estado = chamar("status", token=token)["status"]
        if "RUNNING" in estado:
            print(f"CLP em execução no cenário {cenario}")
            return
        chamar("start-plc", token=token)
        time.sleep(1)
    sys.exit(f"O CLP não entrou em execução: {estado}")


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("A", "B"):
        sys.exit(__doc__)
    main(sys.argv[1])
