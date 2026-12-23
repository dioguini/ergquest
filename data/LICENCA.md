# Dados de mapa

Os ficheiros `data/*.json*` (incluindo `data/lisboa-vida.json.gz`), `data/lisboa-terreno.bin.gz`, `data/lisboa-cidade.bin.gz` e `data/lisboa-agua.bin.gz` (o rio e o mar) são derivados de:

- **OpenStreetMap** — © contribuidores do OpenStreetMap, disponibilizados sob a
  [Open Database License (ODbL) 1.0](https://opendatacommons.org/licenses/odbl/1-0/).
  Estes ficheiros são uma base de dados derivada e ficam sob a mesma licença ODbL.
  A atribuição tem de aparecer no jogo e em qualquer mapa publicado.
- **Overture Maps Foundation** — a rede viária do OpenStreetMap (ODbL) e os locais
  (CDLA Permissive 2.0) usados no mapa metropolitano; os edifícios (ODbL: OpenStreetMap
  e as outras fontes que o Overture junta) e o uso do solo, as árvores e a água do
  OpenStreetMap (ODbL) usados em `data/lisboa-cidade.bin.gz`; e os carris dos elétricos,
  ascensores e Metro Sul do Tejo e as carreiras dos cacilheiros do OpenStreetMap (ODbL)
  usados em `data/lisboa-vida.json.gz`.
- **Copernicus GLO-30** — produzido com o Copernicus WorldDEM-30 © DLR e.V. 2010–2014 e
  © Airbus Defence and Space GmbH 2014–2018, fornecido pelo programa Copernicus da
  União Europeia e da Agência Espacial Europeia.

Para os refazer: `python tools/build_metro.py`, `python tools/build_terrain.py`,
`python tools/build_city.py`, `python tools/build_water.py`, `python tools/regrade_city.py` (as cotas
das ruas de Lisboa a partir do Copernicus sem a altura dos edifícios do Overture) e,
por fim, `python tools/build_vida.py` (as linhas, com as cotas das ruas).

No jogo, a atribuição aparece por baixo da vista 3D.

## Texturas dos gráficos

Em `ergquest/play/static/tex/`, reduzidas e com as cores acertadas para Lisboa:

- **Poly Haven** ([CC0](https://polyhaven.com/license), domínio público): asfalto
  (`asphalt_04`), telha (`clay_roof_tiles_02`), reboco (`painted_plaster_wall`), relva
  (`leafy_grass`) e casca de árvore (`bark_brown_02`).
- **ez-tree**, de Daniel Greenheck (licença MIT, texto em `tex/ez-tree.LICENSE`): as
  folhas de freixo, carvalho e pinheiro.

## Tempo real

Com a opção **Tempo → tempo real em Lisboa**, o jogo lê o tempo atual do
[Open-Meteo](https://open-meteo.com/) (dados sob [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)).
Não guarda nada no repositório. A atribuição «Tempo: Open-Meteo.com (CC BY 4.0)» aparece
por baixo da vista 3D enquanto a opção está ligada. A API gratuita do Open-Meteo é para
uso não comercial: uma versão comercial do jogo precisa do plano pago (ou de outro
serviço).
