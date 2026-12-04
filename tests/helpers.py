"""Gera em memória um ritmo .sty mínimo (sintético) para os testes.

Não usa nenhum ritmo de terceiros: o arquivo é montado byte a byte aqui.
Estrutura: 2 seções ("Main A" com 2 compassos e "Fill In AA" com 1), notas nos
canais 9 (bateria), 11 (baixo) e 12 (acordes), um bloco CASM e um OTSc de mentira.
"""
import struct

PPQ = 1920
BAR = PPQ * 4
SETUP_END = PPQ                       # a 1ª seção começa depois da configuração
MAIN_A = ("Main A", SETUP_END, SETUP_END + 2 * BAR)
FILL_AA = ("Fill In AA", SETUP_END + 2 * BAR, SETUP_END + 3 * BAR)
END_TICK = FILL_AA[2]
BPM = 138


def vlq(v):
    out = [v & 0x7F]
    v >>= 7
    while v:
        out.append((v & 0x7F) | 0x80)
        v >>= 7
    return bytes(reversed(out))


def meta(tick, mtype, data):
    return tick, bytes([0xFF, mtype]) + vlq(len(data)) + data


def marker(tick, text):
    return meta(tick, 0x06, text.encode("latin1"))


def chan(tick, status, *data):
    return tick, bytes([status]) + bytes(data)


def _chunk(tag, body):
    return tag + struct.pack(">I", len(body)) + body


def _casm():
    segs = b""
    for nome in (MAIN_A[0], FILL_AA[0]):
        sdec = nome.encode("latin1")
        body = _chunk(b"Sdec", sdec) + _chunk(b"Ctb2", bytes(range(47)))
        segs += _chunk(b"CSEG", body)
    return _chunk(b"CASM", segs)


def build_style_bytes(running_status=True):
    """Bytes de um .sty válido. Com running_status=True, eventos seguidos com o
    mesmo status omitem o byte de status (como nos arquivos reais)."""
    m0, m1 = MAIN_A[1], FILL_AA[1]
    ev = [
        meta(0, 0x58, bytes([4, 2, 24, 8])),                      # compasso 4/4
        meta(0, 0x51, int(60_000_000 / BPM).to_bytes(3, "big")),  # andamento
        marker(0, "SFF2"),
        meta(0, 0x03, b"TESTE.sty"),
        marker(0, "SInt"),
        (0, bytes([0xF0, 0x06, 0x43, 0x76, 0x1A, 0x10, 0x01, 0xF7])),   # SysEx de mentira
        chan(10, 0xB8, 0, 62), chan(10, 0xC8, 0),                 # canal 9: banco/timbre
        chan(20, 0xB9, 0, 62), chan(20, 0xC9, 16),                # canal 10
        marker(m0, "Main A"),
        # baixo (canal 11): 4 notas; a última termina exatamente no fim da seção
        chan(m0, 0x9A, 36, 100), chan(m0 + 960, 0x8A, 36, 0),
        chan(m0 + 1920, 0x9A, 38, 90), chan(m0 + 2880, 0x9A, 38, 0),   # note-on vel 0 = off
        chan(m0 + BAR, 0x9A, 40, 110), chan(m0 + BAR + 1000, 0x8A, 40, 0),
        chan(m0 + 2 * BAR - 480, 0x9A, 43, 100), chan(MAIN_A[2], 0x8A, 43, 0),
        # bateria (canal 9): notas curtas com tamanhos "quebrados"
        chan(m0, 0x98, 36, 120), chan(m0 + 180, 0x88, 36, 0),
        chan(m0 + 480, 0x98, 38, 100), chan(m0 + 480 + 224, 0x88, 38, 0),
        chan(m0 + 960, 0x98, 42, 80), chan(m0 + 960 + 240, 0x88, 42, 0),
        marker(m1, "Fill In AA"),
        chan(m1, 0x9B, 60, 100), chan(m1 + 960, 0x8B, 60, 0),     # acorde (canal 12)
        chan(m1 + 960, 0x9B, 64, 100), chan(m1 + 1920, 0x8B, 64, 0),
        meta(END_TICK, 0x2F, b""),
    ]
    ev.sort(key=lambda e: e[0])                                   # estável
    trk, last, last_status = bytearray(), 0, None
    for tick, raw in ev:
        trk += vlq(tick - last)
        last = tick
        st = raw[0]
        if running_status and 0x80 <= st < 0xF0 and st == last_status:
            trk += raw[1:]
        else:
            trk += raw
        last_status = st if 0x80 <= st < 0xF0 else last_status
    header = _chunk(b"MThd", struct.pack(">HHH", 0, 1, PPQ))
    return header + _chunk(b"MTrk", bytes(trk)) + _casm() + _chunk(b"OTSc", b"\x00OTS-de-mentira" * 8)


def ler(caminho):
    with open(caminho, "rb") as f:
        return f.read()
