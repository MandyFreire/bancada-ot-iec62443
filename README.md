# Bancada OT com IEC 62443: Modbus TCP e OPC UA lado a lado

**Primeira vez por aqui?** Comece pelo [COMECE_AQUI.md](COMECE_AQUI.md). Em 10 minutos, só com o Wireshark, você vê a diferença entre um comando legível na rede e um cifrado.

[![Verificar bancada](https://github.com/MandyFreire/bancada-ot-iec62443/actions/workflows/verificar.yml/badge.svg)](https://github.com/MandyFreire/bancada-ot-iec62443/actions/workflows/verificar.yml)

Bancada de segurança industrial toda em software. Um CLP virtual controla a temperatura e a pressão diferencial de uma sala, como em um data center ou em uma sala limpa. O mesmo processo é operado primeiro por Modbus TCP e depois por OPC UA com segurança ativada, e o tráfego dos dois casos fica gravado para abrir no Wireshark.

A pergunta que a bancada responde: **o que muda para quem protege a planta quando se troca o protocolo, e o que continua dependendo da rede?**

## Resultado

| O que foi verificado | A: Modbus TCP | B: OPC UA seguro |
| --- | --- | --- |
| Credencial exigida para ler e mudar o setpoint | Nenhuma | Certificado, usuário e senha |
| Setpoint na captura | Legível: registrador 0 = 230 (23,0 °C) | Cifrado |
| Conexão sem criptografia, acesso anônimo e senha errada | Não se aplica: o protocolo não tem login | Recusados |
| Permissão por usuário e por variável | Não existe | Visitante só lê; operador só muda setpoint |
| Rede corporativa tentando chegar ao CLP | Bloqueada pelo firewall | Bloqueada pelo firewall |
| Engenharia tentando programar fora da manutenção | Bloqueada pelo firewall | Bloqueada pelo firewall |

O firewall protegeu os dois cenários de quem está fora da zona. Dentro do conduíte, só o OPC UA exigiu identidade e escondeu os dados.

Passaram 10 de 10 verificações no cenário A e 16 de 16 no B. A saída completa está em [`resultados/`](resultados).

### Como aparece no Wireshark

Modbus TCP, com a escrita do setpoint inteira à vista:

```
Query: Trans: 2; Unit: 1, Func: 6: Write Single Register    registrador 0    valor 230
```

OPC UA, na mesma operação:

```
UA Secure Conversation Message (encrypted)
```

No OPC UA, a abertura da conexão ainda mostra o endereço do servidor, a política de segurança e os certificados. A captura B também contém uma tentativa sem criptografia, feita de propósito e recusada pelo CLP.

Para conferir, abra os arquivos de [`capturas/`](capturas). Use o filtro `modbus.func_code == 6` no primeiro e `opcua` no segundo.

## Zonas e conduítes

```mermaid
flowchart TB
  subgraph Z4["Z4 Corporativa · SL-T 1"]
    corp[Consulta de relatórios]
  end
  subgraph Z2["Z2 Supervisão · SL-T 2"]
    ihm[IHM e histórico]
  end
  subgraph Z3["Z3 Engenharia · SL-T 2"]
    eng[Programação do CLP]
  end
  fw{{"Firewall<br/>bloqueia por padrão"}}
  subgraph Z1["Z1 Controle · SL-T 2"]
    clp[CLP virtual e processo simulado]
  end
  corp -- "C3 · HTTPS 443" --> fw
  fw -- "C3" --> ihm
  ihm == "C1 · operação" ==> fw
  eng -- "C2 · HTTPS 8443, só na manutenção" --> fw
  fw == "A: Modbus 502<br/>B: OPC UA 4840" ==> clp
  fw -- "C2" --> clp
```

| Conduíte | Caminho | Regra |
| --- | --- | --- |
| C1 Operação | Z2 → Z1 | Só a IHM, só na porta do protocolo ativo |
| C2 Engenharia | Z3 → Z1 | Fechado; abre apenas durante a carga do programa |
| C3 Relatórios | Z4 → Z2 | Só consulta ao histórico; Z4 nunca chega a Z1 |

O firewall é o gateway padrão de todas as zonas. As regras estão em [`firewall/regras.nft`](firewall/regras.nft).

### Relação com a norma

| Requisito | Onde aparece na bancada |
| --- | --- |
| IEC 62443-3-2, ZCR 3.1, 3.2 e 3.4 | Zonas e conduítes; corporativo separado do industrial; engenharia conectada só quando necessário |
| IEC 62443-3-3, SR 1.1 e 1.2 | Usuário, senha e certificado no OPC UA |
| SR 2.1 | Permissão por papel em cada variável |
| SR 3.1 e 4.1 | Assinatura e criptografia do canal (Basic256Sha256, Sign and Encrypt) |
| SR 5.1 e 5.2 | Segmentação e bloqueio na fronteira das zonas |

Os níveis SL-T são hipóteses de trabalho, sem uma avaliação de risco completa. A bancada ilustra requisitos da norma e não comprova conformidade.

## Como rodar

Precisa de Docker com Compose e de Python 3.10 ou mais novo.

```bash
git clone https://github.com/MandyFreire/bancada-ot-iec62443
cd bancada-ot-iec62443
python bancada.py tudo
```

O comando cria as zonas, roda os dois cenários e refaz as capturas. Depois disso:

```bash
python bancada.py cenario A              # ativa o Modbus TCP
python bancada.py escrever SP_Temp 23.0  # muda o setpoint pela IHM
python bancada.py ler                    # mostra a sala reagindo
python bancada.py verificar              # repete as verificações
python bancada.py descer                 # remove tudo
```

Senhas, chave e certificado são gerados na primeira execução, em `segredos/`, que fica fora do Git. Nenhuma porta é publicada no computador. Se um contêiner for reiniciado à mão, rode `python bancada.py subir` para refazer as rotas.

## O que foi testado e o que ficou de fora

**Testado**
- Os dois cenários completos, a partir de uma cópia limpa, em Linux com Docker 29 e a imagem oficial do OpenPLC Runtime 4.4.1. O GitHub Actions repete essas verificações a cada mudança.
- As capturas e os resultados desta pasta vêm de uma execução anterior, com o OpenPLC construído do código-fonte, commit `fe0ccce`. Para usar outra imagem, defina a variável `CLP_IMAGE`.

**Fora do escopo**
- Scripts de ataque, falsificação de endereço e alteração de mensagens no caminho. As verificações usam apenas clientes comuns com credencial certa, errada ou ausente.
- Integridade contra adulteração. Ela é uma função da assinatura do OPC UA, mas não foi exercitada.
- Windows e macOS.
- Tela gráfica de supervisão. A IHM é de linha de comando.
- DMZ entre as redes corporativa e industrial, comum em uma planta real.

**Limites observados**
- Nesta versão do OpenPLC, a lista de certificados confiáveis não restringe o login por usuário e senha: a senha certa foi aceita com um certificado não cadastrado. Na bancada, o que limita a origem é o firewall.
- Quem controlar a própria IHM, com a senha e a chave dela, opera o CLP também por OPC UA.
- O certificado HTTPS do CLP é autoassinado e não é validado pela estação de engenharia.

## Organização

| Pasta | Conteúdo |
| --- | --- |
| [`clp/`](clp) | Lógica da sala em Texto Estruturado (`sala.st`) e o pacote já compilado |
| [`firewall/`](firewall) | Regras dos conduítes em nftables |
| [`ferramentas/`](ferramentas) | IHM, histórico, carga do programa e verificações, em Python |
| [`capturas/`](capturas) | Tráfego dos dois cenários |
| [`resultados/`](resultados) | Resultado de cada verificação |

Para mudar a lógica, edite `clp/sala.st` e gere o pacote com `node clp/gerar.mjs <pasta do STruC++>`.

## Referências

- [IEC 62443-3-2:2020, amostra com índice e definições](https://cdn.standards.iteh.ai/samples/19487/bea4b5b38c1f4f7a99733044ccf82500/IEC-62443-3-2-2020.pdf)
- [Requisitos da ISA/IEC 62443-3-3, resumo da Cisco](https://www.cisco.com/c/en/us/products/collateral/security/isaiec-62443-3-3-wp.html?ccid=cc002176)
- [OpenPLC: servidor Modbus](https://edge.autonomylogic.com/docs/openplc-editor/communication/modbus/server) e [servidor OPC UA](https://edge.autonomylogic.com/docs/openplc-editor/communication/opc-ua/example)
- [STruC++](https://github.com/Autonomy-Logic/STruCpp), compilador usado em `clp/programa/`. Os cabeçalhos em `strucpp_runtime/` são dele, sob GPL-3.0 com a exceção de biblioteca incluída na pasta.
