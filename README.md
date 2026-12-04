# Editor de ritmos Yamaha (.sty)

Editor gráfico, em Python, para criar e editar **ritmos (styles) de teclados Yamaha** no computador,
com piano roll, prévia por MIDI e suporte a tema claro e escuro. Feito para o **PSR-SX600**.

> Projeto independente, sem ligação com a Yamaha. "Yamaha" e "PSR-SX600" são marcas de seus donos.

## O que ele faz

- **Janela e controles:** a janela inicial se ajusta ao espaço disponível; os botões ficam agrupados por
  função em linhas compactas para reduzir a área ocupada no topo.
- **Abre, edita e salva** arquivos `.sty` (formato SFF2). Mostra as seções (Intro, Main, Fill In, Ending...)
  e os canais de cada uma, com um **piano roll**.
- **Edita notas com o mouse:** clique no vazio cria, arraste move (tempo e altura), a borda direita
  redimensiona, clique direito ou `Delete` apaga. `Ctrl+Z` desfaz.
- **Grade de 1/4 até 1/128**, com tercinas e modo **Livre (1 tick)**, para ajustar notas curtas de bateria.
- **Novo em branco:** cria um ritmo sem notas a partir de um ritmo-base (timbres, CASM e One Touch são
  copiados da base).
- **Prévia por MIDI:** toca a seção em loop no teclado, ou só um canal, ou só um **trecho** selecionado
  na régua, ou a partir de um ponto. Uma linha vermelha acompanha a reprodução.
- **Controles de reprodução:** os botões **▶**, **●**, **⏸** e **■** iniciam, gravam, pausam/retomam e param.
  Mudanças de canal, escopo, saída ou Solo/Mudo entram imediatamente e preservam a posição; edições de notas
  feitas durante a reprodução entram na volta seguinte. O andamento ajustável afeta a prévia, não o arquivo.
- **Ouvir enquanto edita:** clicar nas teclas do piano da tela, criar ou mover uma nota toca o som no teclado.
- **Visão dos canais:** miniaturas verticais mostram os canais com notas na seção selecionada; clique em uma miniatura
  para abrir esse canal no piano roll principal. Os botões **S** e **M** aplicam Solo e Mudo à reprodução;
  é possível usar Solo em vários canais, e Mudo sempre prevalece. Esses controles não afetam gravação,
  edição ou audição individual das notas, e suas alterações entram imediatamente sem esperar o fim do loop.
- **Duplicar notas:** **Duplicar notas...** copia o canal/seção atual para outra seção e canal, alinhando o início
  das notas ao começo do destino e mesclando-as com o que já existe. Notas que excederem a duração da seção
  são cortadas; notas cujo início ficar fora dela são ignoradas.
- **Copiar e colar trecho:** arraste na régua para selecionar um intervalo e use **Copiar trecho** (ou `Ctrl+C`).
  Use **Colar** (ou `Ctrl+V`) e clique no piano roll para posicionar o início. Copia apenas o canal selecionado,
  preserva alturas, velocidades e posições relativas, mescla com as notas existentes e limita notas ao fim da seção.
- **Teclas do teclado acendem:** o que você toca no teclado aparece destacado no piano da tela.
- **Timbres MIDI:** o envio automático de timbres fica desativado inicialmente. Ative **Enviar timbre do ritmo ao teclado**
  para enviá-los durante a reprodução/audição, ou use **Aplicar timbre ao teclado** para aplicar explicitamente o timbre
  do canal selecionado. A preferência de envio automático é salva. O editor mostra nomes GM no banco padrão e banco/
  programa numéricos para outros bancos.
- **Conexão MIDI:** os estados de entrada e saída são exibidos separadamente na barra lateral.
- **Mixer bidirecional:** controles recebidos pela entrada MIDI atualizam Volume (CC 7), Pan (CC 10) e Reverb
  (CC 91) do canal MIDI correspondente, na seção atual ou em todas conforme **Aplicar a**. Os valores aparecem
  no mixer sem reenviar o controle ao teclado, e as mudanças podem ser desfeitas.
- **Medidor de áudio estéreo:** duas barras verticais ampliadas ao lado da lista de canais mostram o nível RMS L/R
  capturado pela entrada de áudio padrão do sistema. Para medir o som do teclado, conecte a saída de áudio dele
  à entrada do computador ou configure um dispositivo de loopback como entrada padrão do sistema. No Linux,
  o medidor também pode usar `parec` (PipeWire/PulseAudio) quando PortAudio não está instalado.
- **Gravação MIDI:** o botão vermelho **●** registra as notas tocadas no teclado MIDI na seção e no canal selecionados,
  preservando duração e velocity (independentemente do canal MIDI de entrada); clique nele novamente para finalizar.
  Antes, há uma contagem visual de quatro tempos com metrônomo (primeiro clique acentuado, por MIDI ou aviso sonoro
  do sistema). O cursor acompanha a gravação e a reprodução do ritmo fica parada. A gravação começa no início da
  seção e notas que ultrapassarem seu final são limitadas ao tamanho da seção; `Ctrl+Z` desfaz a sessão de gravação
  como uma única ação.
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
- **sounddevice** (opcional): usado pelo medidor estéreo quando PortAudio está disponível.
  ```bash
  pip install -r requirements.txt
  ```
  Em Linux com PipeWire/PulseAudio, o medidor pode usar `parec` como alternativa; se necessário, instale
  `pulseaudio-utils` (`sudo apt install pulseaudio-utils`). Para capturar o som do teclado, selecione nas
  configurações do sistema a entrada de áudio ou o loopback correspondente.
  Sem `python-rtmidi`, o editor não toca nem recebe MIDI; sem um backend de captura ou entrada de áudio disponível,
  as barras do medidor ficam inativas.

## Como usar

```bash
python3 editor_sty.py                # abre vazio; use o botão Abrir
python3 editor_sty.py meu_ritmo.sty  # já abre um arquivo
```
(No Windows: `py editor_sty.py`.)

Para tocar pelo teclado, ligue-o ao computador pela porta **USB TO HOST** (de preferência **antes** de
ligar o teclado), clique em **Atualizar portas** e escolha a porta do teclado. A entrada MIDI do mesmo
teclado é escolhida junto.

Para gravar, selecione a seção e o canal, escolha a porta em **MIDI — ENTRADA** e clique no botão vermelho **●**.
Após a contagem, toque no teclado e clique novamente no círculo para parar; as notas gravadas podem ser desfeitas juntas
com `Ctrl+Z`.

### Atalhos

| Ação | Como |
|---|---|
| Criar nota | Clique no vazio (arraste para esticar) |
| Mover nota | Arraste a nota |
| Redimensionar | Arraste a borda direita da nota |
| Apagar nota | Clique direito ou `Delete` |
| Desfazer / Salvar / Salvar como | `Ctrl+Z` / `Ctrl+S` / `Ctrl+Shift+S` |
| Reproduzir / gravar / pausar / parar | **▶** / **●** / **⏸** / **■** |
| Tocar a partir de um ponto | Clique na régua |
| Tocar só um trecho | Arraste na régua |
| Voltar a tocar a seção inteira | Clique direito na régua ou **Limpar trecho** |
| Solo / Mudo de um canal | **S** / **M** na miniatura do canal |
| Mudar canal/escopo durante a reprodução | A mudança entra imediatamente |
| Alterar Volume/Pan/Reverb pelo teclado | Envie CC 7 / CC 10 / CC 91 pela entrada MIDI |
| Copiar notas para outra seção/canal | **Duplicar notas...** |
| Copiar intervalo do canal atual | Arraste na régua e use **Copiar trecho** / `Ctrl+C` |
| Colar o intervalo | Use **Colar** / `Ctrl+V` e clique no destino no piano roll (`Esc` cancela) |
| Zoom | Botões **−** e **+**, ou `Ctrl` + roda do mouse |

Ao salvar por cima de um arquivo, o editor guarda uma cópia `arquivo.sty.bak` na primeira vez.

## Estrutura do projeto

| Arquivo | O que é |
|---|---|
| `sty_core.py` | Lê e grava o `.sty` (MIDI + CASM + One Touch) e edita notas. Roda sozinho: `python3 sty_core.py ritmo.sty` mostra um resumo e confere a ida e volta. |
| `sty_player.py` | Implementa a reprodução, agendamento de mensagens e entrada/saída MIDI. |
| `audio_meter.py` | Captura e calcula os níveis RMS do medidor estéreo. |
| `editor_sty.py` | A janela do editor. |
| `tests/` | Testes automáticos. Usam um `.sty` sintético gerado por código. |

## Testes

```bash
python3 -m unittest -v
```

Não precisam de teclado, de Tkinter nem de nenhum arquivo `.sty`.

## Limitações

- Edita notas e controles de Volume, Pan e Reverb do mixer. O **CASM** (regras de acompanhamento de acordes)
  e o **One Touch Settings** são preservados, mas ainda não editáveis.
- A prévia por MIDI é só uma **prévia**: o teclado não aplica o CASM, então o acompanhamento não segue
  acordes, e os timbres dependem do que o teclado tem em cada canal.
- Não muda o tamanho das seções nem o andamento gravado no arquivo.
- Testado com ritmos SFF2 e com o PSR-SX600. Outros modelos e formatos podem funcionar, mas não foram testados.
- Sempre teste o ritmo editado carregando-o no teclado.

## Aviso sobre ritmos

Ritmos (`.sty`) são obras protegidas por direitos autorais. Este repositório **não inclui** nenhum ritmo
de terceiros, e o `.gitignore` bloqueia `.sty` para evitar envios por engano.

## Licença

[MIT](LICENSE).
