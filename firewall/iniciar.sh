#!/bin/sh
# Carrega as regras com todos os conduítes fechados e mantém o contêiner ativo.
set -e
nft -f /firewall/regras.nft
exec sleep infinity
