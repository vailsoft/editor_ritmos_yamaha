# Editor de ritmos Yamaha (.sty)

Editor gráfico, em Python, para criar e editar **ritmos (styles) de teclados Yamaha** no computador,
com piano roll, prévia por MIDI e suporte a tema claro e escuro. Feito para o **PSR-SX600**.

> Projeto independente, sem ligação com a Yamaha. "Yamaha" e "PSR-SX600" são marcas de seus donos.

## O que ele faz

- **Abre, edita e salva** arquivos `.sty` (formato SFF2). Mostra as seções (Intro, Main, Fill In, Ending...)
  e os canais de cada uma, com um **piano roll**.
- **Edita notas com o mouse:** clique no vazio cria, arraste move (tempo e altura), a borda direita
  redimensiona, clique direito ou `Delete` apaga. `Ctrl+Z` desfaz.
- **Grade de 1/4 até 1/128**, com tercinas e modo **Livre (1 tick)**, para ajustar notas curtas de bateria.
- **Novo em branco:** cria um ritmo sem notas a partir de um ritmo-base (timbres, CASM e One Touch são
  copiados da base).
- **Mixer por parte:** faders de **Volume, Pan e Reverb** para cada parte do ritmo (Rhythm 1 e 2, Bass,
  Chord 1 e 2, Pad, Phrase 1 e 2) na seção aberta. Pode aplicar a mudança só à seção atual ou a todas as
  seções em que a parte é usada. Enquanto você arrasta, o valor vai para o teclado ao vivo. Duplo clique no
  número volta ao padrão (no pan, ao centro).
- **Prévia por MIDI:** toca a seção em loop no teclado, ou só um canal, ou só um **trecho** selecionado
  na régua, ou a partir de um ponto. Uma linha vermelha acompanha a reprodução.
- **Ouvir enquanto edita:** clicar nas teclas do piano da tela, criar ou mover uma nota toca o som no teclado.
- **Teclas do teclado acendem:** o que você toca no teclado aparece destacado no piano da tela.
- **Tema claro e escuro** (a escolha fica salva).
- **Preserva o que ainda não edita:** o CASM, o One Touch Settings e qualquer outro bloco do arquivo são
  gravados exatamente como estavam. Um arquivo aberto e salvo sem alterações sai **idêntico ao original**.

## Requisitos

- **Python 3.9 ou mais novo.**
- **Tkinter** (a janela). No Windows e no macOS ele já vem com o Python. No Linux:
  ```bash
  sudo apt install python3-tk
  ```
- **python-rtmidi** (opcional): só é preciso para tocar no teclado e para receber as teclas dele.
  ```bash
  pip install -r requirements.txt
  ```
  Sem ele, o editor funciona normalmente, só não toca nem ouve o teclado.

## Como usar

```bash
python3 editor_sty.py                # abre vazio; use o botão Abrir
python3 editor_sty.py meu_ritmo.sty  # já abre um arquivo
```
(No Windows: `py editor_sty.py`.)

Para tocar pelo teclado, ligue-o ao computador pela porta **USB TO HOST** (de preferência **antes** de
ligar o teclado), clique em **Atualizar portas** e escolha a porta do teclado. A entrada MIDI do mesmo
teclado é escolhida junto.

### Atalhos

| Ação | Como |
|---|---|
| Criar nota | Clique no vazio (arraste para esticar) |
| Mover nota | Arraste a nota |
| Redimensionar | Arraste a borda direita da nota |
| Apagar nota | Clique direito ou `Delete` |
| Desfazer / Salvar / Salvar como | `Ctrl+Z` / `Ctrl+S` / `Ctrl+Shift+S` |
| Tocar a partir de um ponto | Clique na régua |
| Tocar só um trecho | Arraste na régua |
| Voltar a tocar a seção inteira | Clique direito na régua ou **Limpar trecho** |
| Zoom | Botões **−** e **+**, ou `Ctrl` + roda do mouse |

Ao salvar por cima de um arquivo, o editor guarda uma cópia `arquivo.sty.bak` na primeira vez.

## Estrutura do projeto

| Arquivo | O que é |
|---|---|
| `sty_core.py` | Lê e grava o `.sty` (MIDI + CASM + One Touch) e edita notas. Roda sozinho: `python3 sty_core.py ritmo.sty` mostra um resumo e confere a ida e volta. |
| `sty_player.py` | Monta e toca a sequência por MIDI, e recebe as teclas do teclado. |
| `editor_sty.py` | A janela do editor. |
| `tests/` | Testes automáticos. Usam um `.sty` sintético gerado por código. |

## Testes

```bash
python3 -m unittest -v
```

Não precisam de teclado, de Tkinter nem de nenhum arquivo `.sty`.

## Limitações

- Só lê e edita as **notas**. O **CASM** (regras de acompanhamento de acordes) e o **One Touch Settings**
  são preservados, mas ainda não editáveis.
- A prévia por MIDI é só uma **prévia**: o teclado não aplica o CASM, então o acompanhamento não segue
  acordes, e os timbres dependem do que o teclado tem em cada canal.
- O mixer edita o **valor inicial** de Volume, Pan e Reverb de cada parte em cada seção (as mensagens que o
  ritmo grava no começo da seção). Quando o ritmo **automatiza** o valor dentro da seção (por exemplo, um
  reverb que sobe e desce), a parte aparece como "auto" e não é editada. Chorus e as demais mudanças no meio
  da seção também não.
- Não muda o tamanho das seções nem o andamento gravado no arquivo.
- Testado com ritmos SFF2 e com o PSR-SX600. Outros modelos e formatos podem funcionar, mas não foram testados.
- Sempre teste o ritmo editado carregando-o no teclado.

## Aviso sobre ritmos

Ritmos (`.sty`) são obras protegidas por direitos autorais. Este repositório **não inclui** nenhum ritmo
de terceiros, e o `.gitignore` bloqueia `.sty` para evitar envios por engano.

## Licença

[MIT](LICENSE).
