"""sty_player.py - reproduz seções de um ritmo (.sty) por MIDI, em loop.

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


def setup_messages(style, channel=None, out_channel=None, channels=None):
    """Timbre/volume/pan definidos no início do arquivo (antes da 1ª seção)."""
    first = style.sections()[0][1]
    allowed = set(channels) if channels is not None else None
    out = []
    for e in style.events:
        if e.tick >= first:
            break
        if e.kind == "ch" and (e.status & 0xF0) in CHANNEL_MSGS \
                and (channel is None or e.channel == channel) \
                and (allowed is None or e.channel in allowed):
            st = e.status
            if channel is not None and out_channel:
                st = (st & 0xF0) | (out_channel - 1)
            out.append(bytes([st]) + e.data)
    return out


def timbre_messages(style, channel, out_channel=None):
    """Mensagens de banco e programa do canal, antes da primeira seção."""
    return [msg for msg in setup_messages(style, channel, out_channel)
            if msg[0] & 0xF0 == 0xC0
            or (msg[0] & 0xF0 == 0xB0 and msg[1] in (0, 32))]


def build_schedule(style, section, channel=None, bpm=None, send_setup=True,
                   out_channel=None, range_ticks=None, start_tick=None, channels=None):
    """Monta a sequência da seção.

    channel     : 1 a 16 para tocar só esse canal (None = todos)
    bpm         : andamento (None = o do arquivo)
    send_setup  : envia timbre/volume/pan do início do arquivo (sem SysEx)
    out_channel : redireciona o canal tocado para outro (só com 'channel')
    range_ticks : (início, fim) em ticks desde o começo da seção: toca só esse trecho
    start_tick  : tick da seção em que a 1ª volta começa (as seguintes voltam ao início)
    channels    : conjunto de canais MIDI permitidos (None = todos)
    """
    secs = style.sections()
    name, t0, t1 = next(s for s in secs if s[0] == section)
    channels = set(channels) if channels is not None else None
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
        ch = (status & 0x0F) + 1
        return (channel is None or ch == channel) and (channels is None or ch in channels)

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

    setup = setup_messages(style, channel, out_channel, channels) if send_setup else []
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
    """Interpreta notas, controles MIDI e comandos de limpeza da entrada."""
    if not msg:
        return None
    k = msg[0] & 0xF0
    if k == 0x90 and len(msg) >= 3:
        return ("on", msg[1], msg[2]) if msg[2] > 0 else ("off", msg[1])
    if k == 0x80 and len(msg) >= 2:
        return ("off", msg[1])
    if k == 0xB0 and len(msg) >= 2:
        if msg[1] in (120, 123):                               # all sound/notes off
            return ("clear",)
        if len(msg) >= 3:
            return ("cc", (msg[0] & 0x0F) + 1, msg[1], msg[2])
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
    durante a reprodução (set_schedule); mudanças imediatas preservam a posição atual."""

    def __init__(self, out):
        self.out = out
        self._sched = None
        self._pos = None                     # (início da volta, Schedule da volta)
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._pause_requested = threading.Event()
        self._pause_ack = threading.Event()
        self._resume_ack = threading.Event()
        self._schedule_lock = threading.Lock()
        self._schedule_changed = threading.Event()
        self._change_position = None
        self._paused_total = 0.0
        self._paused_position = None
        self._thread = None

    @property
    def playing(self):
        return self._thread is not None and self._thread.is_alive()

    @property
    def paused(self):
        return self.playing and self._pause_ack.is_set()

    def set_schedule(self, sched, immediate=False):
        with self._schedule_lock:
            self._sched = sched
            if immediate and self.playing:
                self._schedule_changed.set()
        if immediate and self.playing:
            self._wake.set()

    def position(self):
        """(segundos desde o início da volta, Schedule da volta) ou None."""
        p = self._pos
        if not self.playing or p is None:
            return None
        if self.paused and self._paused_position is not None:
            return self._paused_position
        t0, s = p
        t = time.perf_counter() - self._paused_total - t0
        return max(0.0, min(t, s.length)), s                 # s.offset: início do trecho

    def play(self, sched):
        self.stop()
        with self._schedule_lock:
            self._sched = sched
            self._schedule_changed.clear()
            self._change_position = None
        self._pos = None
        self._paused_total = 0.0
        self._paused_position = None
        self._pause_requested.clear()
        self._pause_ack.clear()
        self._resume_ack.clear()
        self._stop.clear()
        self._wake.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def pause(self):
        if not self.playing:
            return False
        if self.paused:
            return True
        self._resume_ack.clear()
        self._pause_requested.set()
        self._wake.set()
        return self._pause_ack.wait(timeout=2)

    def resume(self):
        if not self.playing or not self.paused:
            return False
        self._resume_ack.clear()
        self._pause_requested.clear()
        self._wake.set()
        return self._resume_ack.wait(timeout=2)

    def stop(self):
        self._stop.set()
        self._pause_requested.clear()
        self._wake.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None
        self._pause_ack.clear()
        self._resume_ack.clear()
        self._paused_position = None

    def _run(self):
        used = set()
        active = {}

        def send(msg):
            self.out.send(msg)
            status, channel = msg[0], msg[0] & 0x0F
            used.add(channel)
            kind = status & 0xF0
            if kind == NOTE_ON and len(msg) >= 3:
                if msg[2] > 0:
                    active[(channel, msg[1])] = msg[2]
                else:
                    active.pop((channel, msg[1]), None)
            elif kind == NOTE_OFF and len(msg) >= 2:
                active.pop((channel, msg[1]), None)

        def wait_until(target, t0, sched):
            while True:
                if self._stop.is_set():
                    return False
                with self._schedule_lock:
                    if self._schedule_changed.is_set():
                        elapsed = time.perf_counter() - self._paused_total - t0
                        self._change_position = (max(0.0, min(elapsed, sched.length)), sched)
                        return "change"
                if self._pause_requested.is_set():
                    pause_started = time.perf_counter()
                    elapsed = pause_started - self._paused_total - t0
                    self._paused_position = (max(0.0, min(elapsed, sched.length)), sched)
                    for channel, pitch in list(active):
                        self.out.send(bytes([NOTE_OFF | channel, pitch, 0]))
                    self._pause_ack.set()
                    while self._pause_requested.is_set() and not self._stop.is_set():
                        self._wake.wait()
                        self._wake.clear()
                    if self._stop.is_set():
                        return False
                    self._paused_total += time.perf_counter() - pause_started
                    self._paused_position = None
                    for (channel, pitch), velocity in list(active.items()):
                        self.out.send(bytes([NOTE_ON | channel, pitch, velocity]))
                    self._pause_ack.clear()
                    self._resume_ack.set()
                    continue
                remaining = target - (time.perf_counter() - self._paused_total)
                if remaining <= 0:
                    return True
                self._wake.wait(remaining)
                self._wake.clear()

        try:
            first = True
            while not self._stop.is_set():
                changed_position = None
                with self._schedule_lock:
                    changed = self._schedule_changed.is_set()
                    if changed:
                        self._schedule_changed.clear()
                        changed_position = self._change_position
                        self._change_position = None
                    s = self._sched
                if changed:
                    if changed_position is None:
                        current = self.position()
                        if current is not None:
                            changed_position = current
                if first:
                    skip = s.start                   # só a 1ª volta começa no meio
                    for m in s.setup:
                        send(m)
                    first = False
                elif changed_position is None:
                    skip = 0.0
                else:
                    skip = max(0.0, min(changed_position[0], s.length))
                    for channel, pitch in list(active):
                        send(bytes([NOTE_OFF | channel, pitch, 0]))
                    for m in s.setup:
                        send(m)
                    restored = {}
                    for t, m in s.events:
                        if t >= skip:
                            break
                        kind, channel = m[0] & 0xF0, m[0] & 0x0F
                        key = (channel, m[1]) if len(m) > 1 else None
                        if kind == NOTE_ON and len(m) >= 3:
                            if m[2] > 0:
                                restored[key] = m[2]
                            else:
                                restored.pop(key, None)
                        elif kind == NOTE_OFF and key is not None:
                            restored.pop(key, None)
                        else:
                            send(m)
                    for (channel, pitch), velocity in restored.items():
                        send(bytes([NOTE_ON | channel, pitch, velocity]))
                t0 = time.perf_counter() - self._paused_total - skip
                self._pos = (t0, s)
                changed = False
                for t, m in s.events:
                    if t < skip:
                        if m[0] & 0xF0 not in (NOTE_ON, NOTE_OFF):
                            send(m)                   # timbre/volume que já valiam
                        continue
                    result = wait_until(t0 + t, t0, s)
                    if result == "change":
                        changed = True
                        break
                    if not result:
                        return
                    send(m)
                if changed:
                    continue
                result = wait_until(t0 + s.length, t0, s)
                if result == "change":
                    continue
                if not result:
                    return
        finally:
            self._pos = None
            self._pause_requested.clear()
            self._pause_ack.clear()
            self._resume_ack.set()
            self._paused_position = None
            for ch in used:                       # silencia tudo ao parar
                try:
                    self.out.send(bytes([0xB0 | ch, 123, 0]))
                    self.out.send(bytes([0xB0 | ch, 120, 0]))
                except Exception:
                    pass
