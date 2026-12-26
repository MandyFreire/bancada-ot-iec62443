"""Endereços da bancada e acesso ao CLP pelos dois protocolos."""

from pathlib import Path

from asyncua import Client, ua
from asyncua.crypto.security_policies import SecurityPolicyBasic256Sha256
from pymodbus.client import AsyncModbusTcpClient

CLP = "10.62.1.10"
IHM = "10.62.2.10"
SEGREDOS = Path("/segredos")
URI_IHM = "urn:bancada-ot:ihm"
URL_OPCUA = f"opc.tcp://{CLP}:4840/openplc/opcua"
NAMESPACE = "urn:bancada-ot:sala"

# Ordem dos registradores %QW0 a %QW5 no CLP. A escala é o divisor do valor bruto.
VARIAVEIS = {
    "SP_Temp": 10,
    "SP_Pressao": 10,
    "PV_Temp": 10,
    "PV_Pressao": 10,
    "Ventilador": 1,
    "Resfriamento": 1,
}
SETPOINTS = ("SP_Temp", "SP_Pressao")


class ClpModbus:
    async def __aenter__(self):
        self.cliente = AsyncModbusTcpClient(CLP, port=502, timeout=4, retries=0)
        if not await self.cliente.connect():
            raise ConnectionError("Modbus TCP: sem conexão com o CLP")
        return self

    async def __aexit__(self, *_):
        self.cliente.close()

    async def ler(self):
        r = await self.cliente.read_holding_registers(0, count=len(VARIAVEIS))
        if r.isError():
            raise ConnectionError(f"Modbus TCP: {r}")
        return {n: v / e for (n, e), v in zip(VARIAVEIS.items(), r.registers)}

    async def escrever(self, nome, valor):
        r = await self.cliente.write_register(list(VARIAVEIS).index(nome), round(valor * VARIAVEIS[nome]))
        if r.isError():
            raise PermissionError(f"Modbus TCP: {r}")


async def cliente_seguro(usuario, senha):
    """Cliente OPC UA com o certificado da IHM e o certificado do CLP já conhecido."""
    c = Client(URL_OPCUA, timeout=6)
    c.application_uri = URI_IHM
    await c.set_security(
        SecurityPolicyBasic256Sha256,
        certificate=str(SEGREDOS / "ihm_cert.pem"),
        private_key=str(SEGREDOS / "ihm_chave.pem"),
        server_certificate=str(SEGREDOS / "clp_cert.pem"),
        mode=ua.MessageSecurityMode.SignAndEncrypt,
    )
    c.set_user(usuario)
    c.set_password(senha)
    return c


class ClpOpcUa:
    def __init__(self, usuario="operador", senha=None):
        self.usuario = usuario
        self.senha = senha or (SEGREDOS / f"senha_{usuario}").read_text().strip()

    async def __aenter__(self):
        self.cliente = await cliente_seguro(self.usuario, self.senha)
        await self.cliente.connect()
        ns = await self.cliente.get_namespace_index(NAMESPACE)
        self.nos = {n: self.cliente.get_node(f"ns={ns};s=Sala.{n}") for n in VARIAVEIS}
        return self

    async def __aexit__(self, *_):
        await self.cliente.disconnect()

    async def ler(self):
        brutos = await self.cliente.read_values(list(self.nos.values()))
        return {n: v / e for (n, e), v in zip(VARIAVEIS.items(), brutos)}

    async def escrever(self, nome, valor):
        await self.nos[nome].write_value(ua.DataValue(ua.Variant(round(valor * VARIAVEIS[nome]), ua.VariantType.Int16)))


def conectar(cenario):
    return ClpModbus() if cenario == "A" else ClpOpcUa()
