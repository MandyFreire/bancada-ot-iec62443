# Comece aqui

Primeira vez por aqui? Calma, você não precisa entender o projeto inteiro para ver ele funcionando. São três níveis. Cada um funciona sozinho, e você para no que quiser.

| Nível | Tempo | Precisa de | O que você vê |
|---|---|---|---|
| 1. Espiar o tráfego | 10 min | Wireshark | O mesmo comando legível em Modbus e cifrado em OPC UA |
| 2. Subir a bancada | 20 min na primeira vez | Linux com Docker e Python | Quatro redes, um firewall e 26 verificações |
| 3. Mexer na sala | 5 min | O mesmo do nível 2 | A temperatura reagindo ao setpoint que você mandou |

**Uma palavra antes.** OT é a tecnologia que comanda a planta: CLPs, supervisórios e redes industriais. A IEC 62443 é a norma de segurança para esse mundo. Ela pede para separar a rede em **zonas** e controlar os caminhos entre elas, os **conduítes**.

## Nível 1. Espiar o tráfego

1. Instale o [Wireshark](https://www.wireshark.org/download.html).
2. Baixe o projeto. Quem usa Git faz `git clone https://github.com/MandyFreire/bancada-ot-iec62443.git`. Quem não usa clica em **Code** e depois em **Download ZIP** aqui no GitHub, e descompacta.
3. Abra `capturas/cenario-a-modbus.pcap` e digite no filtro:

   ```
   modbus.func_code == 6
   ```

   Clique em um pacote que escreve no registrador 0 com o valor 230. É alguém mudando a temperatura para 23,0 °C. Não há senha nem nome: quem está na rede lê tudo.

4. Agora abra `capturas/cenario-b-opcua.pcap` e filtre por `opcua`. Depois da abertura da conexão, as mensagens aparecem como `UA Secure Conversation Message (encrypted)`. A operação é a mesma, mas o valor não aparece.

Essa é a primeira metade da resposta do projeto. A segunda é o firewall: ele bloqueou quem estava fora da zona nos dois casos.

## Nível 2. Subir a bancada

Os testes foram feitos em Linux. Windows e macOS não foram testados.

1. Instale o [Docker Engine](https://docs.docker.com/engine/install/) com Compose e o Python 3.10 ou mais novo.
2. Na pasta do projeto, rode:

   ```
   python3 bancada.py tudo
   ```

Na primeira vez ele baixa as imagens e demora mais. No fim, o cenário A mostra `10 de 10 verificações passaram` e o B mostra `16 de 16`.

**O que acabou de acontecer.** Subiram um CLP virtual, uma IHM, uma estação de engenharia e um computador corporativo, cada um em sua rede, com um firewall no meio. O programa tentou entrar por onde não devia e conferiu se foi barrado. As capturas do nível 1 foram refeitas com o seu tráfego.

Nenhuma porta é aberta no seu computador, e as senhas são geradas na hora, na pasta `segredos/`.

## Nível 3. Mexer na sala

```
python3 bancada.py cenario A
python3 bancada.py ler
python3 bancada.py escrever SP_Temp 23.0
python3 bancada.py ler
```

Repita o último comando algumas vezes e veja a temperatura caminhar até o setpoint. Troque `cenario A` por `cenario B` para fazer o mesmo por OPC UA.

Para remover tudo: `python3 bancada.py descer`.

## Deu ruim?

| Sintoma | O que fazer |
|---|---|
| "permission denied" ao falar com o Docker | Seu usuário não está no grupo `docker`. Siga o [passo a passo do Docker](https://docs.docker.com/engine/install/linux-postinstall/) |
| "Nenhum cenário ativo" | Rode antes `python3 bancada.py cenario A` |
| Parou de responder depois de reiniciar um contêiner | Rode `python3 bancada.py subir` para refazer as rotas |
| O Git mostra arquivos alterados em `capturas/` e `resultados/` | É esperado: a bancada regravou os dois com a sua execução |

## Por onde seguir

- [README.md](README.md), com o desenho das zonas, a relação com a norma e os limites
- [`firewall/regras.nft`](firewall/regras.nft), as regras que separam as zonas
- [`clp/sala.st`](clp/sala.st), a lógica da sala em Texto Estruturado
