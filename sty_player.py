"""sty_player.py - toca uma seção de um ritmo (.sty) por MIDI, em loop.

É uma PRÉVIA: envia as notas da seção para a porta MIDI escolhida (por exemplo,
o teclado via USB). Não aplica o CASM, então o acompanhamento não segue acordes.
Só precisa de python-rtmidi para a saída real:  pip install python-rtmidi
"""
import queue
import re
import threading
import time
from dataclasses import dataclass, field

NOTE_ON, NOTE_OFF = 0x90, 0x80
CHANNEL_MSGS = (0xA0, 0xB0, 0xC0, 0xD0, 0xE0)   # tudo que não é nota


@dataclass
class Schedule:
    events: list = field(default_factory=list)   # (segundos, bytes), ordenado
    length: float = 0.0                          # duração da seção em segundos
    setup: list = field(default_factory=list)    # mensagens enviadas uma vez no início
    bpm: float = 120.0
    section: str = ""                            # nome da seção a que pertence
    offset: float = 0.0                          # segundo da seção em que o trecho começa
    start: float = 0.0                           # onde a 1ª volta começa (segundos no trecho)


def tempo_bpm(style, default=120.0):
    for e in style.events:
        if e.kind == "meta" and e.meta_type == 0x51 and len(e.data) == 3:
            return 60_000_000 / int.from_bytes(e.data, "big")
    return default


def setup_messages(style, channel=None, out_channel=None):
    """Timbre/volume/pan definidos no início do arquivo (antes da 1ª seção)."""
    first = style.sections()[0][1]
    out = []
    for e in style.events:
        if e.tick >= first:
            break
        if e.kind == "ch" and (e.status & 0xF0) in CHANNEL_MSGS \
                and (channel is None or (e.status & 0x0F) == channel - 1):
            st = e.status
            if channel is not None and out_channel:
                st = (st & 0xF0) | (out_channel - 1)
            out.append(bytes([st]) + e.data)
    return out


def build_schedule(style, section, channel=None, bpm=None, send_setup=True,
                   out_channel=None, range_ticks=None, start_tick=None):
    """Monta a sequência da seção.

    channel     : 1 a 16 para tocar só esse canal (None = todos)
    bpm         : andamento (None = o do arquivo)
    send_setup  : envia timbre/volume/pan do início do arquivo (sem SysEx)
    out_channel : redireciona o canal tocado para outro (só com 'channel')
    range_ticks : (início, fim) em ticks desde o começo da seção: toca só esse trecho
    start_tick  : tick da seção em que a 1ª volta começa (as seguintes voltam ao início)
    """
    secs = style.sections()
    name, t0, t1 = next(s for s in secs if s[0] == section)
    bpm = bpm or tempo_bpm(style)
    spt = 60.0 / (bpm * style.ppq)                # segundos por tick
    sec_len = t1 - t0
    r0, r1 = 0, sec_len                           # trecho tocado (ticks desde o início da seção)
    if range_ticks:
        a, b = max(0, min(range_ticks)), min(sec_len, max(range_ticks))
        if b > a:
            r0, r1 = a, b
    a0, a1 = t0 + r0, t0 + r1                     # o mesmo trecho em ticks absolutos

    def keep(status):
        return channel is None or (status & 0x0F) == channel - 1

    def remap(status):
        if channel is not None and out_channel:
            return (status & 0xF0) | (out_channel - 1)
        return status

    items = []                                    # (tempo, ordem, bytes)
    for n in style._all_notes():
        if not (a0 <= n.start < a1) or not keep(n.on.status):
            continue
        on, off = remap(n.on.status), remap(n.off.status) & 0x0F
        items.append(((n.start - a0) * spt, 2, bytes([NOTE_ON | (on & 0x0F), n.pitch, n.velocity])))
        items.append(((min(n.end, a1) - a0) * spt, 0, bytes([NOTE_OFF | off, n.pitch, 0])))
    for e in style.events:                        # CC, program change etc. na seção
        if e.kind == "ch" and (e.status & 0xF0) in CHANNEL_MSGS \
                and t0 <= e.tick < a1 and keep(e.status):       # antes do trecho: toca no tempo 0
            items.append(((max(e.tick, a0) - a0) * spt, 1, bytes([remap(e.status)]) + e.data))
    items.sort(key=lambda x: (x[0], x[1]))

    setup = setup_messages(style, channel, out_channel) if send_setup else []
    start = 0.0
    if start_tick and not range_ticks:
        start = max(0, min(start_tick, sec_len - 1)) * spt
    return Schedule([(t, m) for t, _, m in items], (a1 - a0) * spt, setup, bpm, name,
                    r0 * spt, start)


def match_input_port(out_name, in_names):
    """Índice da porta de ENTRADA que corresponde à porta de saída escolhida
    (o teclado costuma aparecer com o mesmo nome nas duas listas)."""
    if out_name in in_names:
        return in_names.index(out_name)

    def base(n):                                   # tira o sufixo "20:0" do ALSA
        return re.sub(r"\s*\d+:\d+$", "", n).strip().lower()
    for i, n in enumerate(in_names):
        if out_name and base(n) == base(out_name):
            return i
    for i, n in enumerate(in_names):               # último recurso: nome do teclado
        if any(k in n.lower() for k in ("psr", "sx600", "yamaha")):
            return i
    return None


def parse_midi_in(msg):
    """('on', altura, velocity) | ('off', altura) | ('clear',) | None."""
    if not msg:
        return None
    k = msg[0] & 0xF0
    if k == 0x90 and len(msg) >= 3:
        return ("on", msg[1], msg[2]) if msg[2] > 0 else ("off", msg[1])
    if k == 0x80 and len(msg) >= 2:
        return ("off", msg[1])
    if k == 0xB0 and len(msg) >= 2 and msg[1] in (120, 123):   # all sound/notes off
        return ("clear",)
    return None


class MidiIn:
    """Entrada MIDI (teclas do teclado). O rtmidi chama de outra thread, então
    as mensagens vão para uma fila e a janela as lê com drain()."""

    def __init__(self):
        import rtmidi
        self._rt = rtmidi.MidiIn()
        self._rt.ignore_types(sysex=True, timing=True, active_sense=True)
        self._q = queue.SimpleQueue()
        self.port = None

    def ports(self):
        return self._rt.get_ports()

    def open(self, index):
        self.close()
        self._rt.open_port(index)
        self._rt.set_callback(self._on_message)
        self.port = index

    def _on_message(self, event, data=None):
        self._q.put(bytes(event[0]))

    def close(self):
        if self.port is not None:
            self._rt.cancel_callback()
            self._rt.close_port()
            self.port = None

    def drain(self):
        out = []
        while True:
            try:
                out.append(self._q.get_nowait())
            except queue.Empty:
                return out


class MidiOut:
    """Saída MIDI real, via python-rtmidi (importado só quando usado)."""

    def __init__(self):
        import rtmidi
        self._rt = rtmidi.MidiOut()
        self._lock = threading.Lock()      # tocar e ouvir notas ao mesmo tempo
        self.port = None

    def ports(self):
        return self._rt.get_ports()

    def open(self, index):
        self.close()
        self._rt.open_port(index)
        self.port = index

    def close(self):
        if self.port is not None:
            self._rt.close_port()
            self.port = None

    def send(self, msg):
        with self._lock:
            self._rt.send_message(list(msg))


def rtmidi_available():
    try:
        import rtmidi  # noqa: F401
        return True
    except ImportError:
        return False


class Player:
    """Toca a Schedule em loop numa thread. A sequência pode ser trocada
    durante a reprodução (set_schedule): vale a partir da próxima volta."""

    def __init__(self, out):
        self.out = out
        self._sched = None
        self._pos = None                     # (início da volta, Schedule da volta)
        self._stop = threading.Event()
        self._thread = None

    @property
    def playing(self):
        return self._thread is not None and self._thread.is_alive()

    def set_schedule(self, sched):
        self._sched = sched

    def position(self):
        """(segundos desde o início da volta, Schedule da volta) ou None."""
        p = self._pos
        if not self.playing or p is None:
            return None
        t0, s = p
        return min(time.perf_counter() - t0, s.length), s   # s.offset: início do trecho

    def play(self, sched):
        self.stop()
        self._sched = sched
        self._pos = None
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None

    def _wait(self, target):
        while True:
            rem = target - time.perf_counter()
            if rem <= 0:
                return not self._stop.is_set()
            if self._stop.wait(rem):
                return False

    def _run(self):
        used = set()
        try:
            for m in self._sched.setup:
                self.out.send(m)
                used.add(m[0] & 0x0F)
            first = True
            while not self._stop.is_set():
                s = self._sched
                skip = s.start if first else 0.0    # só a 1ª volta começa no meio
                first = False
                t0 = time.perf_counter() - skip
                self._pos = (t0, s)
                for t, m in s.events:
                    if t < skip:
                        if m[0] & 0xF0 not in (NOTE_ON, NOTE_OFF):
                            self.out.send(m)         # timbre/volume que já valiam
                        continue
                    if not self._wait(t0 + t):
                        return
                    self.out.send(m)
                    used.add(m[0] & 0x0F)
                if not self._wait(t0 + s.length):
                    return
        finally:
            self._pos = None
            for ch in used:                       # silencia tudo ao parar
                try:
                    self.out.send(bytes([0xB0 | ch, 123, 0]))
                    self.out.send(bytes([0xB0 | ch, 120, 0]))
                except Exception:
                    pass
