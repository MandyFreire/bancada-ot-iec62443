"""Gera senhas, certificado e chave da bancada. Roda na Z3 e grava em /segredos, que não vai para o Git."""

import datetime as dt
import ipaddress
import os
import secrets
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from planta import IHM, URI_IHM

RAIZ = Path("/segredos")


def gravar(caminho, dados):
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_bytes(dados)
    caminho.chmod(0o600)
    # No Linux, devolve os arquivos ao dono da pasta, que é quem roda o bancada.py.
    dono = RAIZ.stat()
    for p in (caminho.parent, caminho):
        os.chown(p, dono.st_uid, dono.st_gid)


def certificado_ihm():
    chave = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    nome = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "IHM da bancada")])
    agora = dt.datetime.now(dt.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(nome)
        .issuer_name(nome)
        .public_key(chave.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(agora - dt.timedelta(minutes=5))
        .not_valid_after(agora + dt.timedelta(days=365))
        .add_extension(
            x509.SubjectAlternativeName(
                [x509.UniformResourceIdentifier(URI_IHM), x509.IPAddress(ipaddress.ip_address(IHM))]
            ),
            critical=False,
        )
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(True, True, True, True, False, False, False, False, False),
            critical=True,
        )
        .add_extension(
            x509.ExtendedKeyUsage([ExtendedKeyUsageOID.CLIENT_AUTH, ExtendedKeyUsageOID.SERVER_AUTH]), critical=False
        )
        .sign(chave, hashes.SHA256())
    )
    gravar(
        RAIZ / "ihm/ihm_chave.pem",
        chave.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        ),
    )
    gravar(RAIZ / "ihm/ihm_cert.pem", cert.public_bytes(serialization.Encoding.PEM))


if not (RAIZ / "ihm/ihm_cert.pem").exists():
    certificado_ihm()
for destino in ("engenharia/senha_admin", "ihm/senha_operador", "ihm/senha_visitante"):
    if not (RAIZ / destino).exists():
        gravar(RAIZ / destino, secrets.token_urlsafe(18).encode())
print("Segredos prontos")
