"""sty_core.py - leitor/gravador de ritmos Yamaha (.sty, SFF1/SFF2/SFF GE).

Preserva tudo o que ainda não é editado (CASM, OTSc, chunks desconhecidos),
para que um arquivo lido e regravado sem alterações fique idêntico ao original.

Uso:  python sty_core.py arquivo.sty
"""
import struct
import sys
from dataclasses import dataclass, field


CC_VOLUME, CC_PAN, CC_REVERB, CC_CHORUS = 7, 10, 91, 93


def read_vlq(b, i):
    v = 0
    while True:
        c = b[i]
        i += 1
        v = (v << 7) | (c & 0x7F)
        if not c & 0x80:
            return v, i


def write_vlq(v):
    out = [v & 0x7F]
    v >>= 7
    while v:
        out.append((v & 0x7F) | 0x80)
        v >>= 7
    return bytes(reversed(out))


@dataclass
class Event:
    tick: int            # posição absoluta em ticks
    kind: str            # 'meta', 'sysex' ou 'ch' (evento de canal)
    status: int          # 0xFF, 0xF0/0xF7 ou byte de status do canal
    data: bytes          # corpo do evento (para 'meta', sem o tipo)
    meta_type: int = -1  # só para 'meta'
    use_rs: bool = False  # True se o original usava running status

    @property
    def channel(self):   # 1 a 16
        return (self.status & 0x0F) + 1 if self.kind == "ch" else None

    @property
    def text(self):
        return self.data.decode("latin1").rstrip("\x00")


class Note:
    """Uma nota = par note-on/note-off. Editar a nota edita os eventos originais."""

    def __init__(self, on, off):
        self.on, self.off = on, off

    @property
    def channel(self):
        return self.on.channel

    @property
    def pitch(self):
        return self.on.data[0]

    @pitch.setter
    def pitch(self, p):
        self.on.data = bytes([p, self.on.data[1]])
        self.off.data = bytes([p, self.off.data[1]])

    @property
    def velocity(self):
        return self.on.data[1]

    @velocity.setter
    def velocity(self, v):
        self.on.data = bytes([self.on.data[0], max(1, v)])

    @property
    def start(self):
        return self.on.tick

    @start.setter
    def start(self, t):
        self.on.tick = t

    @property
    def end(self):
        return self.off.tick

    @end.setter
    def end(self, t):
        self.off.tick = t

    def __repr__(self):
        return f"Note(ch={self.channel}, pitch={self.pitch}, vel={self.velocity}, {self.start}-{self.end})"


@dataclass
class Style:
    header: bytes = b""                       # corpo do MThd
    events: list = field(default_factory=list)
    others: list = field(default_factory=list)  # (tag, corpo) de CASM, OTSc...
    order: list = field(default_factory=list)   # ordem original dos chunks

    # ---------- leitura ----------
    @classmethod
    def from_bytes(cls, d):
        s = cls()
        pos = 0
        while pos < len(d):
            tag = d[pos:pos + 4]
            ln = struct.unpack(">I", d[pos + 4:pos + 8])[0]
            body = d[pos + 8:pos + 8 + ln]
            pos += 8 + ln
            if tag == b"MThd":
                s.header = body
                s.order.append("H")
            elif tag == b"MTrk" and not s.events:
                s.events = cls._parse_track(body)
                s.order.append("T")
            else:
                s.others.append((tag, body))
                s.order.append("O")
        return s

    @staticmethod
    def _parse_track(trk):
        ev, i, tick, rs = [], 0, 0, None
        while i < len(trk):
            dt, i = read_vlq(trk, i)
            tick += dt
            st = trk[i]
            if st == 0xFF:
                mt = trk[i + 1]
                ln, i = read_vlq(trk, i + 2)
                ev.append(Event(tick, "meta", 0xFF, trk[i:i + ln], mt))
                i += ln
            elif st in (0xF0, 0xF7):
                ln, i = read_vlq(trk, i + 1)
                ev.append(Event(tick, "sysex", st, trk[i:i + ln]))
                i += ln
            else:
                used_rs = not (st & 0x80)
                if not used_rs:
                    rs = st
                    i += 1
                n = 1 if (rs & 0xF0) in (0xC0, 0xD0) else 2
                ev.append(Event(tick, "ch", rs, trk[i:i + n], use_rs=used_rs))
                i += n
        return ev

    @classmethod
    def load(cls, path):
        with open(path, "rb") as f:
            return cls.from_bytes(f.read())

    # ---------- gravação ----------
    def _track_bytes(self):
        out, last_tick, last_status = bytearray(), 0, None
        for e in self.events:
            out += write_vlq(e.tick - last_tick)
            last_tick = e.tick
            if e.kind == "meta":
                out += bytes([0xFF, e.meta_type]) + write_vlq(len(e.data)) + e.data
            elif e.kind == "sysex":
                out += bytes([e.status]) + write_vlq(len(e.data)) + e.data
            else:
                if not (e.use_rs and last_status == e.status):
                    out.append(e.status)
                last_status = e.status
                out += e.data
        return bytes(out)

    def to_bytes(self):
        out, others = bytearray(), iter(self.others)
        for kind in self.order:
            if kind == "H":
                out += b"MThd" + struct.pack(">I", len(self.header)) + self.header
            elif kind == "T":
                t = self._track_bytes()
                out += b"MTrk" + struct.pack(">I", len(t)) + t
            else:
                tag, body = next(others)
                out += tag + struct.pack(">I", len(body)) + body
        return bytes(out)

    def save(self, path):
        with open(path, "wb") as f:
            f.write(self.to_bytes())

    # ---------- consultas ----------
    @property
    def ppq(self):
        return struct.unpack(">H", self.header[4:6])[0]

    def format_version(self):
        for e in self.events:
            if e.kind == "meta" and e.meta_type == 0x06 and e.text.startswith("SFF"):
                return e.text
        return "desconhecido"

    def sections(self):
        """Lista de (nome, tick_inicial, tick_final), na ordem do arquivo."""
        skip = {"SFF1", "SFF2", "SInt"}
        marks = [(e.tick, e.text) for e in self.events
                 if e.kind == "meta" and e.meta_type == 0x06 and e.text not in skip]
        end = self.events[-1].tick
        ends = [t for t, _ in marks[1:]] + [end]
        return [(n, t, f) for (t, n), f in zip(marks, ends)]

    def notes_per_channel(self, t0, t1):
        cnt = {}
        for e in self.events:
            if t0 <= e.tick < t1 and e.kind == "ch" and (e.status & 0xF0) == 0x90 \
                    and e.data[1] > 0:
                cnt[e.channel] = cnt.get(e.channel, 0) + 1
        return dict(sorted(cnt.items()))

    def casm_sections(self):
        """Nomes das seções que têm bloco CSEG dentro do CASM."""
        names = []
        for tag, body in self.others:
            if tag != b"CASM":
                continue
            i = 0
            while i < len(body):
                t = body[i:i + 4]
                ln = struct.unpack(">I", body[i + 4:i + 8])[0]
                seg = body[i + 8:i + 8 + ln]
                i += 8 + ln
                if t == b"CSEG" and seg[:4] == b"Sdec":
                    sl = struct.unpack(">I", seg[4:8])[0]
                    names.append(seg[8:8 + sl].decode("latin1").rstrip("\x00"))
        return names

    # ---------- edição de notas ----------
    def _all_notes(self):
        """Pareia note-on com o note-off seguinte (mesmo canal e altura)."""
        open_, notes = {}, []
        for e in self.events:
            if e.kind != "ch":
                continue
            k = e.status & 0xF0
            if k == 0x90 and e.data[1] > 0:
                open_.setdefault((e.status, e.data[0]), []).append(e)
            elif k == 0x80 or (k == 0x90 and e.data[1] == 0):
                q = open_.get((e.status | 0x10 if k == 0x80 else e.status, e.data[0]))
                if q:
                    notes.append(Note(q.pop(0), e))
        return notes

    def get_notes(self, section, channel):
        """Notas de uma seção (pelo nome) e canal (1 a 16)."""
        t0, t1 = next((a, b) for n, a, b in self.sections() if n == section)
        return [n for n in self._all_notes()
                if n.channel == channel and t0 <= n.start < t1]

    def normalize(self):
        """Reordena os eventos por tempo (estável). Chamar depois de editar."""
        self.events.sort(key=lambda e: e.tick)

    def add_note(self, channel, pitch, start, duration, velocity=100):
        st = 0x90 | (channel - 1)
        on = Event(start, "ch", st, bytes([pitch, velocity]))
        off = Event(start + duration, "ch", st, bytes([pitch, 0]))
        # o fim do arquivo (End of Track) deve continuar sendo o último evento
        end = self.events.pop()
        self.events += [on, off, end]
        self.normalize()
        return Note(on, off)

    def delete_note(self, note):
        self.events = [e for e in self.events if e is not note.on and e is not note.off]

    def clear_notes(self):
        """Remove todas as notas; mantém seções, timbres, CASM e One Touch."""
        self.events = [e for e in self.events
                       if not (e.kind == "ch" and (e.status & 0xF0) in (0x80, 0x90))]

    def set_name(self, name):
        """Troca o nome da trilha (meta 0x03) gravado dentro do arquivo."""
        for e in self.events:
            if e.kind == "meta" and e.meta_type == 0x03:
                e.data = name.encode("latin1", "replace")
                return True
        return False

    # ---------- controladores por canal no início de cada seção (volume, pan, reverb...) ----------
    def _section_range(self, section):
        return next((a, b) for n, a, b in self.sections() if n == section)

    def _cc_events(self, section, channel, cc):
        t0, t1 = self._section_range(section)
        return [e for e in self.events
                if t0 <= e.tick < t1 and e.kind == "ch" and (e.status & 0xF0) == 0xB0
                and e.channel == channel and e.data[0] == cc]

    def get_cc(self, section, channel, cc):
        """Valor inicial (0-127) do controlador na seção, ou None se a seção não define."""
        ev = self._cc_events(section, channel, cc)
        return ev[0].data[1] if ev else None

    def cc_count(self, section, channel, cc):
        """Quantas mensagens desse controlador há na seção (mais de 1 = automação)."""
        return len(self._cc_events(section, channel, cc))

    def set_cc(self, section, channel, cc, value):
        """Define o controlador (0-127) no início da seção. Se já existe uma mensagem,
        só troca o valor; senão cria uma logo depois do marcador da seção (antes das
        notas). Só mexe na PRIMEIRA mensagem: automações no meio da seção não são
        alteradas. Devolve o valor gravado."""
        value = max(0, min(127, int(value)))
        ev = self._cc_events(section, channel, cc)
        if ev:
            ev[0].data = bytes([cc, value])
            return value
        t0, _ = self._section_range(section)
        i = next(i for i, x in enumerate(self.events)
                 if x.kind == "meta" and x.meta_type == 0x06 and x.tick == t0 and x.text == section)
        self.events.insert(i + 1, Event(t0, "ch", 0xB0 | (channel - 1), bytes([cc, value])))
        return value

    def get_volume(self, section, channel):
        return self.get_cc(section, channel, CC_VOLUME)

    def set_volume(self, section, channel, value):
        return self.set_cc(section, channel, CC_VOLUME, value)

    def uses_channel(self, section, channel):
        """True se o canal tem notas ou volume definido na seção."""
        t0, t1 = self._section_range(section)
        return self.get_volume(section, channel) is not None or \
            channel in self.notes_per_channel(t0, t1)


def main(path):
    original = open(path, "rb").read()
    sty = Style.from_bytes(original)
    print(f"Arquivo: {path}  ({len(original)} bytes)")
    print(f"Formato: {sty.format_version()}   resolução: {sty.ppq} ticks/semínima")
    print(f"Eventos na trilha: {len(sty.events)}")
    print("Chunks extras:", [(t.decode(), len(b)) for t, b in sty.others])
    print("\nSeções:")
    bar = sty.ppq * 4
    for nome, t0, t1 in sty.sections():
        print(f"  {nome:11s} {(t1 - t0) / bar:4.1f} compassos  notas/canal: "
              f"{sty.notes_per_channel(t0, t1)}")
    print("\nSeções no CASM:", sty.casm_sections())
    ok = sty.to_bytes() == original
    print("\nTeste de ida e volta:", "OK, idêntico ao original" if ok else "FALHOU")
    return 0 if ok else 1


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Uso: python sty_core.py arquivo.sty")
    sys.exit(main(sys.argv[1]))
