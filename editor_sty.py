#!/usr/bin/env python3
"""editor_sty.py - editor de ritmos Yamaha (.sty) com piano roll.

Requer sty_core.py na mesma pasta.
Linux: se faltar o Tkinter ->  sudo apt install python3-tk
Uso:   python3 editor_sty.py [arquivo.sty]

Mouse:  clique no vazio = cria nota (arraste para esticar)
        arraste a nota = move (tempo e altura); borda direita = redimensiona
        clique direito ou Delete = apaga
Teclas: Ctrl+Z desfaz, Ctrl+S salva, Ctrl+Shift+S salva como
Tema:   botão "Modo escuro / Modo claro" (a escolha fica salva em ~/.editor_sty.json)
Régua:  clique = tocar a partir dali · arraste = selecionar um trecho (toca só ele, em loop)
        · botão direito ou "Limpar trecho" = volta a tocar a seção inteira
Mixer:  faders de Volume, Pan e Reverb para cada parte (Rhythm, Bass, Chord, Pad, Phrase) da
        seção atual; "Todas as seções" aplica a todas as seções em que a parte é usada.
        Partes com automação (ex.: reverb que varia dentro da seção) aparecem como "auto".
Grade:  de 1/4 até 1/128, com tercinas e "Livre" (1 tick) para ajustes finos
Teclado: as teclas que você aperta no teclado Yamaha acendem no piano da tela
        (escolha a "Entrada MIDI"; ela é escolhida sozinha junto com a porta de saída).
Ouvir:  clicar no teclado (à esquerda) ou criar/mover uma nota toca o som no teclado Yamaha.
Tocar:  escolha a porta MIDI do teclado e clique em Tocar (pip install python-rtmidi).
        Edições feitas durante a reprodução valem a partir da próxima volta.
"""
import dataclasses
import json
import os
import shutil
import sys
import time

from sty_core import CC_PAN, CC_REVERB, CC_VOLUME, Style

try:
    from sty_player import (MidiIn, MidiOut, Player, build_schedule, match_input_port,
                            parse_midi_in, rtmidi_available, setup_messages, tempo_bpm)
except ImportError:
    Player = None

try:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
except ImportError:  # permite testar o Model sem interface
    tk = None

CANAIS = {9: "Rhythm 1", 10: "Rhythm 2", 11: "Bass", 12: "Chord 1",
          13: "Chord 2", 14: "Pad", 15: "Phrase 1", 16: "Phrase 2"}
NOMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
BLACK = {1, 3, 6, 8, 10}
ROW, KEYW, RULER_H, EDGE = 14, 56, 26, 6      # alturas/larguras em pixels
# grade = fração de uma semínima (None = livre, 1 tick)
GRADES = {"1/4": 1, "1/8": 1 / 2, "1/16": 1 / 4, "1/32": 1 / 8, "1/64": 1 / 16, "1/128": 1 / 32,
          "1/8 tercina": 1 / 3, "1/16 tercina": 1 / 6, "1/32 tercina": 1 / 12,
          "Livre (1 tick)": None}

# parâmetros do mixer: (controlador MIDI, valor mostrado quando o ritmo não define, rótulo)
MIX_PARAMS = {"volume": (CC_VOLUME, 100, "Volume"),
              "pan": (CC_PAN, 64, "Pan"),
              "reverb": (CC_REVERB, 40, "Reverb")}


def fmt_param(param, v):
    """Texto do valor no mixer: pan como C/L/R (estilo Yamaha), os demais como número."""
    if v is None:
        return "--"
    if param == "pan":
        return "C" if v == 64 else (f"L{64 - v}" if v < 64 else f"R{v - 64}")
    return str(v)


CONFIG = os.path.join(os.path.expanduser("~"), ".editor_sty.json")   # guarda o tema


def load_config():
    try:
        with open(CONFIG, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_config(cfg):
    try:
        with open(CONFIG, "w", encoding="utf-8") as f:
            json.dump(cfg, f)
    except OSError:
        pass


PALETTES = {
    "claro": dict(
        bg="#f3f4f6", panel="#ffffff", panel2="#e9ebef", fg="#1f2937", muted="#6b7280",
        border="#d1d5db", accent="#2563eb", accent_hover="#1d4ed8", accent_fg="#ffffff",
        danger="#dc2626", danger_hover="#b91c1c", input_bg="#ffffff",
        btn="#e5e7eb", btn_hover="#d7dbe2", btn_active="#c9ced8",
        roll_bg="#ffffff", roll_black="#f1f3f6", roll_octave="#b8bec9", roll_grid="#eceff3",
        roll_beat="#cdd3db", roll_bar="#7b8494", key_white="#ffffff", key_black="#2b2f36",
        key_border="#b9bfca", key_label="#374151", ruler_bg="#e9ebef", ruler_fg="#4b5563",
        note="#3b82f6", note_edge="#1e40af", note_sel="#f59e0b", note_sel_edge="#b45309",
        playhead="#e11d48", range_band="#bfdbfe", range_bar="#3b82f6", start_marker="#16a34a",
        section_end="#dc2626", kb_key="#22c55e", kb_edge="#15803d", kb_row="#86efac",
        kb_label="#052e16", hl="#f59e0b", hl_edge="#b45309"),
    "escuro": dict(
        bg="#17181c", panel="#1f2127", panel2="#262932", fg="#e5e7eb", muted="#9ca3af",
        border="#363a45", accent="#3b82f6", accent_hover="#2563eb", accent_fg="#ffffff",
        danger="#ef4444", danger_hover="#dc2626", input_bg="#2a2d37",
        btn="#2f333d", btn_hover="#3a3f4b", btn_active="#454b59",
        roll_bg="#1b1d23", roll_black="#16181e", roll_octave="#4b5262", roll_grid="#252932",
        roll_beat="#363b47", roll_bar="#667085", key_white="#d9dce3", key_black="#14151a",
        key_border="#3a3f4b", key_label="#2a2d37", ruler_bg="#22252d", ruler_fg="#c3c8d2",
        note="#60a5fa", note_edge="#bfdbfe", note_sel="#fbbf24", note_sel_edge="#fef3c7",
        playhead="#fb7185", range_band="#1e3a5f", range_bar="#3b82f6", start_marker="#4ade80",
        section_end="#f87171", kb_key="#22c55e", kb_edge="#86efac", kb_row="#14532d",
        kb_label="#052e16", hl="#fbbf24", hl_edge="#f59e0b"),
}


def nome_nota(p):                              # convenção Yamaha: C3 = 60
    return f"{NOMES[p % 12]}{p // 12 - 2}"


# =====================================================================
#  Model: toda a lógica de edição, sem nada de interface
#  (tempo em ticks, altura em número MIDI)
# =====================================================================
class Model:
    def __init__(self):
        self.style = None
        self.path = None
        self.dirty = False
        self.undo_stack = []
        self.sec = None            # (nome, t0, t1)
        self.ch = 1
        self.notes = []
        self.sel = None
        self.drag = None
        self.is_new = False        # ritmo novo, ainda sem arquivo
        self._vol_t = 0.0          # agrupa o arrastar de um fader em um só "desfazer"
        self.grade = "1/16"        # chave de GRADES
        self.range = None          # trecho selecionado (ticks desde o início da seção)
        self.start = None          # onde começar a tocar (ticks desde o início da seção)
        self.vel = 100

    @property
    def ppq(self):
        return self.style.ppq if self.style else 1920

    @property
    def snap(self):
        f = GRADES[self.grade]
        return 1 if f is None else max(1, round(self.ppq * f))

    @property
    def new_len(self):             # duração de uma nota recém-criada
        return max(self.snap, self.ppq // 4)

    def snap_rel(self, rel):
        n = self.sec[2] - self.sec[1]
        return max(0, min(n, round(rel / self.snap) * self.snap))

    def set_start(self, rel):
        v = self.snap_rel(rel)
        self.start, self.range = (v or None), None

    def set_range(self, a, b):
        a, b = sorted((self.snap_rel(a), self.snap_rel(b)))
        self.range, self.start = ((a, b) if b > a else None), None

    def clear_markers(self):
        self.range = self.start = None

    # ---- arquivo ----
    def load(self, path):
        self.style = Style.load(path)
        self.path, self.dirty, self.is_new = path, False, False
        self.undo_stack, self.sel, self.drag = [], None, None
        self.open_section(self.style.sections()[0][0])

    def new_blank(self, template=None):
        """Ritmo em branco: cópia do ritmo aberto (ou do 'template') sem nenhuma nota."""
        src = template if template is not None else self.style
        s = Style.from_bytes(src.to_bytes())
        s.clear_notes()
        self.style, self.path, self.is_new, self.dirty = s, None, True, True
        self.undo_stack, self.sel, self.drag = [], None, None
        self.open_section(s.sections()[0][0])

    def save(self, path):
        if self.is_new:
            self.style.set_name(os.path.basename(path))
        data = self.style.to_bytes()
        check = Style.from_bytes(data)             # confere antes de gravar
        if check.others != self.style.others or len(check.events) != len(self.style.events):
            raise RuntimeError("Verificação falhou: arquivo não foi gravado.")
        if os.path.exists(path) and not os.path.exists(path + ".bak"):
            shutil.copy2(path, path + ".bak")      # cópia de segurança, uma vez
        with open(path, "wb") as f:
            f.write(data)
        self.path, self.dirty, self.is_new = path, False, False

    # ---- seção / canal ----
    def open_section(self, name):
        self.sec = next(s for s in self.style.sections() if s[0] == name)
        self.range = self.start = None
        counts = self.style.notes_per_channel(self.sec[1], self.sec[2])
        if counts and self.ch not in counts:
            self.ch = next(iter(counts))
        self.load_notes()

    def set_channel(self, ch):
        self.ch = ch
        self.load_notes()

    def load_notes(self):
        self.sel, self.drag = None, None
        self.notes = self.style.get_notes(self.sec[0], self.ch)

    def counts(self):
        return self.style.notes_per_channel(self.sec[1], self.sec[2])

    # ---- desfazer ----
    def push_undo(self):
        self.undo_stack.append([dataclasses.replace(e) for e in self.style.events])
        del self.undo_stack[:-100]

    def undo(self):
        if not self.undo_stack:
            return False
        self.style.events = self.undo_stack.pop()
        self.dirty = True
        self.load_notes()
        return True

    # ---- mouse (em ticks/altura) ----
    def hit(self, tick, pitch):
        for n in reversed(self.notes):
            if n.pitch == pitch and n.start <= tick <= n.end:
                return n
        return None

    def press(self, tick, pitch, edge):
        n = self.hit(tick, pitch)
        if n:
            self.sel = n
            mode = "resize" if n.end - tick <= edge else "move"
            self.drag = dict(mode=mode, n=n, tick=tick, pitch=pitch, start=n.start,
                             end=n.end, p0=n.pitch, moved=False)
            return n
        t0, t1 = self.sec[1], self.sec[2]
        start = t0 + (tick - t0) // self.snap * self.snap
        start = max(t0, min(start, t1 - self.new_len))
        pitch = max(0, min(127, pitch))
        self.push_undo()
        n = self.style.add_note(self.ch, pitch, start, self.new_len, self.vel)
        self.notes.append(n)
        self.sel, self.dirty = n, True
        self.drag = dict(mode="resize", n=n, tick=tick, pitch=pitch, start=n.start,
                         end=n.end, p0=n.pitch, moved=True)
        return n

    def _begin_change(self, d):
        if not d["moved"]:
            self.push_undo()
            d["moved"] = True
            self.dirty = True

    def motion(self, tick, pitch):
        d = self.drag
        if not d:
            return False
        n, (t0, t1) = d["n"], (self.sec[1], self.sec[2])
        if d["mode"] == "move":
            dt = round((tick - d["tick"]) / self.snap) * self.snap
            length = d["end"] - d["start"]
            ns = max(t0, min(d["start"] + dt, t1 - length))
            np_ = max(0, min(127, d["p0"] + (pitch - d["pitch"])))
            if (ns, np_) == (n.start, n.pitch):
                return False
            self._begin_change(d)
            n.start, n.end, n.pitch = ns, ns + length, np_
        else:
            ne = t0 + round((tick - t0) / self.snap) * self.snap
            if ne <= n.start:
                ne = n.start + self.snap
            ne = min(ne, t1)
            if ne == n.end:
                return False
            self._begin_change(d)
            n.end = ne
        return True

    def release(self):
        if self.drag and self.drag["moved"]:
            self.style.normalize()
        self.drag = None

    def delete_selected(self):
        if not self.sel:
            return False
        self.push_undo()
        self.style.delete_note(self.sel)
        self.notes.remove(self.sel)
        self.sel, self.dirty = None, True
        return True

    def delete_at(self, tick, pitch):
        n = self.hit(tick, pitch)
        if not n:
            return False
        self.sel = n
        return self.delete_selected()

    def set_velocity(self, v):
        v = max(1, min(127, v))
        if self.sel and v != self.sel.velocity:
            self.push_undo()
            self.sel.velocity = v
            self.dirty = True
        self.vel = v

    # ---- mixer: volume, pan e reverb por canal (valores no início de cada seção) ----
    def mixer_channels(self):
        """Canais 9-16 (partes do ritmo) mais qualquer outro que tenha notas ou volume na seção."""
        usados = set(self.style.notes_per_channel(self.sec[1], self.sec[2]))
        usados |= {c for c in range(1, 17) if self.style.get_volume(self.sec[0], c) is not None}
        return sorted(set(range(9, 17)) | usados)

    def param_value(self, ch, param):
        return self.style.get_cc(self.sec[0], ch, MIX_PARAMS[param][0])

    def param_editable(self, ch, param):
        """False quando o ritmo automatiza o parâmetro dentro da seção (várias mensagens)."""
        return self.style.cc_count(self.sec[0], ch, MIX_PARAMS[param][0]) <= 1

    def set_param(self, ch, param, value, everywhere=False):
        """Muda o parâmetro do canal na seção atual (ou em todas as seções que usam o canal).
        Seções em que o ritmo automatiza o parâmetro não são tocadas. Devolve o valor
        gravado, ou None se nada pôde ser alterado."""
        cc = MIX_PARAMS[param][0]
        alvos = [nome for nome, _, _ in (self.style.sections() if everywhere else [self.sec])
                 if self.style.cc_count(nome, ch, cc) <= 1
                 and (nome == self.sec[0] or self.style.uses_channel(nome, ch))]
        if not alvos:
            return None
        now = time.monotonic()
        if now - self._vol_t > 0.6:            # um gesto novo = um passo de "desfazer"
            self.push_undo()
        self._vol_t = now
        for nome in alvos:
            self.style.set_cc(nome, ch, cc, value)
        self.dirty = True
        return max(0, min(127, int(value)))

    def volume(self, ch):
        return self.param_value(ch, "volume")

    def set_volume(self, ch, value, everywhere=False):
        return self.set_param(ch, "volume", value, everywhere)

    def pos_text(self, tick):
        rel = (tick - self.sec[1]) / self.ppq
        return f"compasso {int(rel // 4) + 1}, tempo {int(rel % 4) + 1}"


# =====================================================================
#  Interface Tkinter
# =====================================================================
if tk is not None:

    class App(tk.Tk):
        def __init__(self, path=None):
            super().__init__()
            self.title("Editor de ritmos Yamaha (.sty)")
            self.geometry("1300x780")
            self.minsize(1050, 600)
            self.theme = load_config().get("theme", "claro")
            if self.theme not in PALETTES:
                self.theme = "claro"
            self.pal = PALETTES[self.theme]
            self.m = Model()
            self.ppb = 60                       # pixels por semínima
            self.vel_var = tk.IntVar(value=100)
            self.snap_var = tk.StringVar(value="1/16")
            self.status = tk.StringVar(value="Abra um arquivo .sty")
            self.midi, self.player = None, None
            self._prev, self._held = {}, None     # notas de prévia / tecla segurada
            self._setup_sent, self._last_pitch = set(), None
            self._ph = self._ph_r = None          # linha que acompanha a reprodução
            self._rd = None                       # arrasto na régua
            self.midi_in, self._in_polling = None, False
            self._kb_down = {}                    # teclas apertadas no teclado -> velocity
            self.in_var = tk.StringVar()
            self.show_kb_var = tk.IntVar(value=1)
            self.show_mixer_var = tk.IntVar(value=1)
            self.mix_scope_var = tk.StringVar(value="secao")
            self.mix_param_var = tk.StringVar(value="volume")
            self._mix_ui = {}                     # canal -> {"shown": valor, "touched": bool}
            self.follow_var = tk.IntVar(value=1)
            self.port_var = tk.StringVar()
            self.scope_var = tk.StringVar(value="Só o canal")
            self.outch_var = tk.StringVar(value="original")
            self.bpm_var = tk.IntVar(value=120)
            self.setup_var = tk.IntVar(value=1)
            self._build()
            self.apply_theme()
            self.bind("<Control-z>", lambda e: self.do_undo())
            self.bind("<Control-s>", lambda e: self.do_save())
            self.bind("<Control-S>", lambda e: self.do_save_as())
            self.bind("<Delete>", self.on_delete_key)
            self.bind("<BackSpace>", self.on_delete_key)
            self.protocol("WM_DELETE_WINDOW", self.on_close)
            if path:
                self.after(100, lambda: self.open_path(path))

        # ---------- montagem ----------
        def _font(self, size=10, weight="normal"):
            try:
                import tkinter.font as tkfont
                fam = tkfont.nametofont("TkDefaultFont").actual("family")
            except Exception:
                fam = "Helvetica"
            return (fam, size, weight)

        def _combo(self, parent, **kw):
            cb = ttk.Combobox(parent, state="readonly", **kw)
            self._combos.append(cb)
            return cb

        def _group(self, parent, title, cap_style="Caption.TLabel"):
            g = ttk.Frame(parent)
            ttk.Label(g, text=title, style=cap_style).pack(anchor="w")
            row = ttk.Frame(g)
            row.pack(anchor="w", pady=(4, 0))
            return g, row

        def _build(self):
            self._combos = []
            # ---- cabeçalho: arquivo / edição / tema ----
            head = ttk.Frame(self, padding=(14, 12, 14, 6))
            head.pack(side="top", fill="x")
            g, row = self._group(head, "ARQUIVO")
            g.pack(side="left")
            for txt, cmd in (("Novo em branco", self.do_new), ("Abrir", self.do_open),
                             ("Salvar", self.do_save), ("Salvar como", self.do_save_as)):
                ttk.Button(row, text=txt, command=cmd).pack(side="left", padx=(0, 6))
            ttk.Separator(head, orient="vertical").pack(side="left", fill="y", padx=16)
            g, row = self._group(head, "EDIÇÃO")
            g.pack(side="left")
            ttk.Button(row, text="Desfazer", command=self.do_undo).pack(side="left", padx=(0, 14))
            ttk.Label(row, text="Grade").pack(side="left", padx=(0, 6))
            cb = self._combo(row, textvariable=self.snap_var, values=list(GRADES), width=13)
            cb.pack(side="left")
            cb.bind("<<ComboboxSelected>>", self.on_snap)
            ttk.Label(row, text="Velocity").pack(side="left", padx=(14, 6))
            self.vel_box = ttk.Spinbox(row, from_=1, to=127, width=4, textvariable=self.vel_var,
                                       command=self.on_vel)
            self.vel_box.pack(side="left")
            self.vel_box.bind("<Return>", lambda e: self.on_vel())
            ttk.Label(row, text="Zoom").pack(side="left", padx=(14, 6))
            ttk.Button(row, text="\u2212", width=3, style="Tool.TButton",
                       command=lambda: self.zoom(0.8)).pack(side="left")
            ttk.Button(row, text="+", width=3, style="Tool.TButton",
                       command=lambda: self.zoom(1.25)).pack(side="left", padx=(4, 0))
            self.theme_btn = ttk.Button(head, text="Modo escuro", command=self.toggle_theme)
            self.theme_btn.pack(side="right", anchor="s")

            # ---- reprodução ----
            tr = ttk.Frame(self, padding=(14, 4, 14, 12))
            tr.pack(side="top", fill="x")
            g, row = self._group(tr, "REPRODUÇÃO")
            g.pack(side="left")
            self.play_btn = ttk.Button(row, text="\u25b6  Tocar", style="Accent.TButton", width=10,
                                       command=self.toggle_play)
            self.play_btn.pack(side="left", padx=(0, 16))
            ttk.Label(row, text="BPM").pack(side="left", padx=(0, 6))
            bpm = ttk.Spinbox(row, from_=30, to=300, width=5, textvariable=self.bpm_var,
                              command=self.rebuild_schedule)
            bpm.pack(side="left")
            bpm.bind("<Return>", lambda e: self.rebuild_schedule())
            ttk.Label(row, text="Tocar").pack(side="left", padx=(16, 6))
            sc = self._combo(row, textvariable=self.scope_var, width=13,
                             values=["Só o canal", "Seção inteira"])
            sc.pack(side="left")
            sc.bind("<<ComboboxSelected>>", lambda e: self.rebuild_schedule())
            ttk.Label(row, text="Canal de saída").pack(side="left", padx=(16, 6))
            oc = self._combo(row, textvariable=self.outch_var, width=9,
                             values=["original"] + [str(i) for i in range(1, 17)])
            oc.pack(side="left")
            oc.bind("<<ComboboxSelected>>", lambda e: self.rebuild_schedule())
            ttk.Checkbutton(row, text="Seguir", variable=self.follow_var).pack(side="left", padx=(18, 0))
            ttk.Checkbutton(row, text="Enviar timbres do arquivo", variable=self.setup_var).pack(
                side="left", padx=(14, 0))
            ttk.Button(row, text="Limpar trecho", command=self.on_ruler_clear).pack(side="left", padx=(18, 0))
            ttk.Checkbutton(row, text="Mixer", variable=self.show_mixer_var,
                            command=self.toggle_mixer).pack(side="left", padx=(18, 0))

            ttk.Label(self, textvariable=self.status, style="Status.TLabel", anchor="w").pack(
                side="bottom", fill="x")

            # ---- corpo: barra lateral + piano roll ----
            body = ttk.Frame(self)
            body.pack(side="top", fill="both", expand=True)
            left = ttk.Frame(body, style="Side.TFrame", padding=14)
            left.pack(side="left", fill="y")
            ttk.Label(left, text="SEÇÕES", style="SideCaption.TLabel").pack(anchor="w")
            self.seclist = tk.Listbox(left, width=26, height=15, exportselection=False,
                                      relief="flat", highlightthickness=0, borderwidth=0,
                                      activestyle="none")
            self.seclist.pack(fill="x", pady=(5, 14))
            self.seclist.bind("<<ListboxSelect>>", self.on_section)
            ttk.Label(left, text="CANAL", style="SideCaption.TLabel").pack(anchor="w")
            self.chbox = self._combo(left, width=28)
            self.chbox.pack(fill="x", pady=(5, 14))
            self.chbox.bind("<<ComboboxSelected>>", self.on_channel)
            ttk.Label(left, text="MIDI \u2014 SAÍDA", style="SideCaption.TLabel").pack(anchor="w")
            self.port_cb = self._combo(left, textvariable=self.port_var, width=28)
            self.port_cb.pack(fill="x", pady=(5, 6))
            self.port_cb.bind("<<ComboboxSelected>>", self.on_port)
            ttk.Button(left, text="Atualizar portas", command=self.refresh_ports).pack(fill="x", pady=(0, 14))
            ttk.Label(left, text="MIDI \u2014 ENTRADA", style="SideCaption.TLabel").pack(anchor="w")
            self.in_cb = self._combo(left, textvariable=self.in_var, width=28)
            self.in_cb.pack(fill="x", pady=(5, 8))
            self.in_cb.bind("<<ComboboxSelected>>", self.on_in_port)
            ttk.Checkbutton(left, text="Mostrar teclas tocadas", variable=self.show_kb_var,
                            command=self._draw_kb, style="Side.TCheckbutton").pack(anchor="w")

            right = ttk.Frame(body, padding=(10, 0, 10, 10))
            right.pack(side="left", fill="both", expand=True)
            right.rowconfigure(1, weight=1)
            right.columnconfigure(1, weight=1)
            self.corner = tk.Canvas(right, width=KEYW, height=RULER_H, highlightthickness=0)
            self.corner.grid(row=0, column=0)
            self.ruler = tk.Canvas(right, height=RULER_H, highlightthickness=0, xscrollincrement=1)
            self.ruler.grid(row=0, column=1, sticky="ew")
            self.keys = tk.Canvas(right, width=KEYW, highlightthickness=0, yscrollincrement=ROW)
            self.keys.grid(row=1, column=0, sticky="ns")
            self.roll = tk.Canvas(right, highlightthickness=0, yscrollincrement=ROW,
                                  xscrollincrement=1)
            self.roll.grid(row=1, column=1, sticky="nsew")
            self.vbar = ttk.Scrollbar(right, orient="vertical", command=self._yview)
            self.vbar.grid(row=1, column=2, sticky="ns")
            self.hbar = ttk.Scrollbar(right, orient="horizontal", command=self._xview)
            self.hbar.grid(row=2, column=1, sticky="ew")
            self.roll.config(xscrollcommand=self._xset, yscrollcommand=self._yset)

            self.mixer = ttk.Frame(right, style="Mixer.TFrame", padding=(14, 10))
            self.mixer.grid(row=3, column=0, columnspan=3, sticky="ew", pady=(10, 0))
            top = ttk.Frame(self.mixer, style="Mixer.TFrame")
            top.pack(fill="x")
            self.mix_title = ttk.Label(top, text="MIXER", style="MixCaption.TLabel")
            self.mix_title.pack(side="left", padx=(0, 18))
            for chave, (_, _, rotulo) in MIX_PARAMS.items():
                ttk.Radiobutton(top, text=rotulo, value=chave, variable=self.mix_param_var,
                                style="Mix.TRadiobutton", command=self.rebuild_mixer).pack(
                    side="left", padx=(0, 14))
            ttk.Radiobutton(top, text="Todas as seções", value="todas", variable=self.mix_scope_var,
                            style="Mix.TRadiobutton").pack(side="right")
            ttk.Radiobutton(top, text="Só esta seção", value="secao", variable=self.mix_scope_var,
                            style="Mix.TRadiobutton").pack(side="right", padx=(0, 14))
            ttk.Label(top, text="Aplicar a:", style="MixCaption.TLabel").pack(side="right", padx=(0, 10))
            self.mix_body = ttk.Frame(self.mixer, style="Mixer.TFrame")
            self.mix_body.pack(fill="x", pady=(8, 0))

            r = self.roll
            r.bind("<ButtonPress-1>", self.on_press)
            r.bind("<B1-Motion>", self.on_drag)
            r.bind("<ButtonRelease-1>", self.on_release)
            r.bind("<ButtonPress-3>", self.on_right)
            r.bind("<Motion>", self.on_hover)
            rl = self.ruler
            rl.bind("<ButtonPress-1>", self.on_ruler_down)
            rl.bind("<B1-Motion>", self.on_ruler_drag)
            rl.bind("<ButtonRelease-1>", self.on_ruler_up)
            rl.bind("<ButtonPress-3>", self.on_ruler_clear)
            rl.bind("<Enter>", lambda e: self.status.set(
                "Régua: clique = tocar a partir dali  \u00b7  arraste = selecionar trecho  \u00b7  botão direito = limpar"))
            k = self.keys
            k.bind("<ButtonPress-1>", self.on_key_down)
            k.bind("<B1-Motion>", self.on_key_move)
            k.bind("<ButtonRelease-1>", lambda e: self.key_up())
            for w in (r, self.keys, self.ruler):
                w.bind("<MouseWheel>", self.on_wheel)
                w.bind("<Button-4>", self.on_wheel)
                w.bind("<Button-5>", self.on_wheel)

        # ---------- tema ----------
        def toggle_theme(self):
            self.apply_theme("escuro" if self.theme == "claro" else "claro")
            cfg = load_config()
            cfg["theme"] = self.theme
            save_config(cfg)

        def apply_theme(self, name=None):
            if name:
                self.theme = name
            p = self.pal = PALETTES[self.theme]
            st = ttk.Style(self)
            try:
                st.theme_use("clam")                    # base que aceita cores personalizadas
            except Exception:
                pass
            f, small = self._font(10), self._font(8, "bold")
            self.configure(bg=p["bg"])
            st.configure(".", background=p["bg"], foreground=p["fg"], fieldbackground=p["input_bg"],
                         bordercolor=p["border"], lightcolor=p["bg"], darkcolor=p["bg"],
                         troughcolor=p["panel2"], font=f)
            st.configure("TFrame", background=p["bg"])
            st.configure("Side.TFrame", background=p["panel"])
            st.configure("TLabel", background=p["bg"], foreground=p["fg"])
            st.configure("Caption.TLabel", background=p["bg"], foreground=p["muted"], font=small)
            st.configure("SideCaption.TLabel", background=p["panel"], foreground=p["muted"], font=small)
            st.configure("Status.TLabel", background=p["panel2"], foreground=p["muted"], padding=(14, 6))
            for nome, bg, hover, fg in (("TButton", p["btn"], p["btn_hover"], p["fg"]),
                                        ("Tool.TButton", p["btn"], p["btn_hover"], p["fg"]),
                                        ("Accent.TButton", p["accent"], p["accent_hover"], p["accent_fg"]),
                                        ("Stop.TButton", p["danger"], p["danger_hover"], p["accent_fg"])):
                st.configure(nome, background=bg, foreground=fg, bordercolor=bg, lightcolor=bg,
                             darkcolor=bg, focuscolor=bg, relief="flat", borderwidth=1,
                             padding=(8, 5) if nome == "Tool.TButton" else (14, 7))
                st.map(nome, background=[("pressed", hover), ("active", hover)],
                       bordercolor=[("pressed", hover), ("active", hover)],
                       lightcolor=[("pressed", hover), ("active", hover)],
                       darkcolor=[("pressed", hover), ("active", hover)])
            st.configure("Accent.TButton", font=self._font(10, "bold"))
            st.configure("Stop.TButton", font=self._font(10, "bold"))
            for nome, bg in (("TCheckbutton", p["bg"]), ("Side.TCheckbutton", p["panel"]),
                             ("Mix.TRadiobutton", p["panel"])):
                st.configure(nome, background=bg, foreground=p["fg"], focuscolor=bg,
                             indicatorbackground=p["input_bg"], indicatorforeground=p["accent_fg"],
                             upperbordercolor=p["border"], lowerbordercolor=p["border"])
                st.map(nome, background=[("active", bg)], foreground=[("disabled", p["muted"])],
                       indicatorbackground=[("selected", p["accent"]), ("pressed", p["accent"])],
                       upperbordercolor=[("selected", p["accent"])],
                       lowerbordercolor=[("selected", p["accent"])])
            st.configure("TCombobox", fieldbackground=p["input_bg"], background=p["btn"],
                         foreground=p["fg"], arrowcolor=p["fg"], bordercolor=p["border"],
                         lightcolor=p["input_bg"], darkcolor=p["input_bg"], padding=(6, 4),
                         selectbackground=p["input_bg"], selectforeground=p["fg"])
            st.map("TCombobox", fieldbackground=[("readonly", p["input_bg"])],
                   foreground=[("readonly", p["fg"])], background=[("active", p["btn_hover"])],
                   selectbackground=[("readonly", p["input_bg"])],
                   selectforeground=[("readonly", p["fg"])], bordercolor=[("focus", p["accent"])])
            st.configure("TSpinbox", fieldbackground=p["input_bg"], background=p["btn"],
                         foreground=p["fg"], arrowcolor=p["fg"], bordercolor=p["border"],
                         lightcolor=p["input_bg"], darkcolor=p["input_bg"], insertcolor=p["fg"],
                         padding=(6, 4))
            st.map("TSpinbox", bordercolor=[("focus", p["accent"])])
            st.configure("Mixer.TFrame", background=p["panel"])
            st.configure("MixCaption.TLabel", background=p["panel"], foreground=p["muted"], font=small)
            st.configure("MixName.TLabel", background=p["panel"], foreground=p["fg"], font=self._font(9, "bold"))
            st.configure("MixSel.TLabel", background=p["panel"], foreground=p["accent"], font=self._font(9, "bold"))
            st.configure("MixDim.TLabel", background=p["panel"], foreground=p["muted"], font=self._font(9, "bold"))
            st.configure("MixVal.TLabel", background=p["panel"], foreground=p["fg"], font=self._font(10, "bold"))
            st.configure("TScale", background=p["btn_hover"], troughcolor=p["panel2"],
                         bordercolor=p["border"], lightcolor=p["btn_hover"], darkcolor=p["btn_hover"])
            st.map("TScale", background=[("active", p["accent"])])
            st.configure("TSeparator", background=p["border"])
            st.configure("TScrollbar", background=p["btn"], troughcolor=p["panel2"],
                         bordercolor=p["panel2"], arrowcolor=p["fg"], lightcolor=p["btn"],
                         darkcolor=p["btn"], relief="flat")
            st.map("TScrollbar", background=[("active", p["btn_hover"])])
            self.seclist.config(bg=p["input_bg"], fg=p["fg"], selectbackground=p["accent"],
                                selectforeground=p["accent_fg"], font=f)
            self.roll.config(bg=p["roll_bg"])
            self.keys.config(bg=p["panel"])
            self.ruler.config(bg=p["ruler_bg"])
            self.corner.config(bg=p["ruler_bg"])
            self.theme_btn.config(text="Modo escuro" if self.theme == "claro" else "Modo claro")
            self._style_popdowns()
            self._set_play_button(bool(self.player and self.player.playing))
            self.draw_keys()
            self.redraw()

        def _style_popdowns(self):
            """Cor da lista que abre nos combobox (o ttk não muda isso sozinho)."""
            p = self.pal
            for cb in self._combos:
                try:
                    pop = self.tk.call("ttk::combobox::PopdownWindow", str(cb))
                    self.tk.call(f"{pop}.f.l", "configure", "-background", p["input_bg"],
                                 "-foreground", p["fg"], "-selectbackground", p["accent"],
                                 "-selectforeground", p["accent_fg"], "-borderwidth", 0,
                                 "-highlightthickness", 0)
                except Exception:
                    pass

        def _set_play_button(self, playing):
            self.play_btn.config(text="\u25a0  Parar" if playing else "\u25b6  Tocar",
                                 style="Stop.TButton" if playing else "Accent.TButton")

        # ---------- rolagem sincronizada ----------
        def _yview(self, *a):
            self.roll.yview(*a)
            self.keys.yview(*a)

        def _xview(self, *a):
            self.roll.xview(*a)
            self.ruler.xview(*a)

        def _yset(self, lo, hi):
            self.vbar.set(lo, hi)
            self.keys.yview_moveto(lo)

        def _xset(self, lo, hi):
            self.hbar.set(lo, hi)
            self.ruler.xview_moveto(lo)

        def on_wheel(self, e):
            up = e.num == 4 or e.delta > 0
            d = -1 if up else 1
            if e.state & 0x4:                    # Ctrl = zoom
                self.zoom(1.25 if up else 0.8)
            elif e.state & 0x1:                  # Shift = horizontal
                self._xview("scroll", d * 60, "units")
            else:
                self._yview("scroll", d * 3, "units")

        # ---------- conversões ----------
        def ppt(self):
            return self.ppb / self.m.ppq

        def ev_tp(self, e):
            x, y = self.roll.canvasx(e.x), self.roll.canvasy(e.y)
            tick = self.m.sec[1] + int(round(x / self.ppt()))
            return tick, 127 - int(y // ROW)

        # ---------- arquivo ----------
        def do_open(self):
            if not self.confirm_discard():
                return
            p = filedialog.askopenfilename(filetypes=[("Ritmos Yamaha", "*.sty *.STY"),
                                                      ("Todos", "*.*")])
            if p:
                self.open_path(p)

        def open_path(self, p):
            try:
                self.m.load(p)
            except Exception as ex:
                messagebox.showerror("Erro ao abrir", str(ex))
                return
            self._populate()

        def do_new(self):
            if not self.confirm_discard():
                return
            template = None
            if not self.m.style:                       # nada aberto: pedir um ritmo-base
                messagebox.showinfo("Novo em branco",
                                    "Escolha um ritmo para servir de base. Timbres, CASM e One Touch "
                                    "são copiados dele; as notas são removidas.")
                p = filedialog.askopenfilename(filetypes=[("Ritmos Yamaha", "*.sty *.STY"),
                                                          ("Todos", "*.*")])
                if not p:
                    return
                try:
                    template = Style.load(p)
                except Exception as ex:
                    messagebox.showerror("Erro ao abrir", str(ex))
                    return
            self.m.new_blank(template)
            self._populate()
            self.status.set("Ritmo em branco criado. Use Salvar como para gravar.")

        def _populate(self):
            if self.player:
                self.player.stop()
                self._set_play_button(False)
            self._setup_sent.clear()
            self.bpm_var.set(int(round(tempo_bpm(self.m.style))) if Player else 120)
            self.seclist.delete(0, "end")
            bar = self.m.ppq * 4
            for name, t0, t1 in self.m.style.sections():
                self.seclist.insert("end", f"{name}  ({(t1 - t0) / bar:g} comp.)")
            self.seclist.selection_set(0)
            self.refresh_all(scroll=True)

        def do_save(self):
            if not self.m.style:
                return
            if not self.m.path:
                return self.do_save_as()
            self._save_to(self.m.path)

        def do_save_as(self):
            if not self.m.style:
                return
            p = filedialog.asksaveasfilename(defaultextension=".sty",
                                             filetypes=[("Ritmos Yamaha", "*.sty")])
            if p:
                self._save_to(p)

        def _save_to(self, p):
            try:
                self.m.save(p)
            except Exception as ex:
                messagebox.showerror("Erro ao salvar", str(ex))
                return
            self.status.set(f"Salvo em {p}")
            self.after_change()

        def confirm_discard(self):
            if not self.m.dirty:
                return True
            r = messagebox.askyesnocancel("Alterações não salvas", "Salvar antes de continuar?")
            if r is None:                 # Cancelar: continua no editor
                return False
            if r:                         # Sim: salva e só segue se o salvamento deu certo
                self.do_save()
                return not self.m.dirty
            return True                   # Não: descarta as alterações e segue

        def on_close(self):
            if self.confirm_discard():
                self.key_up()
                if self.player:
                    self.player.stop()
                if self.midi:
                    self.midi.close()
                if self.midi_in:
                    self.midi_in.close()
                self.destroy()

        # ---------- mixer ----------
        def toggle_mixer(self):
            if self.show_mixer_var.get():
                self.mixer.grid()
                self.rebuild_mixer()
            else:
                self.mixer.grid_remove()

        def rebuild_mixer(self):
            for w in self.mix_body.winfo_children():
                w.destroy()
            self._mix_ui = {}
            if not self.m.sec or not self.show_mixer_var.get():
                return
            param = self.mix_param_var.get()
            _, padrao, _ = MIX_PARAMS[param]
            horiz = param == "pan"                              # pan: esquerda <-> direita
            self.mix_title.config(text=f"MIXER  \u2014  {self.m.sec[0]}")
            counts = self.m.counts()
            for ch in self.m.mixer_channels():
                v = self.m.param_value(ch, param)
                editavel = self.m.param_editable(ch, param)
                shown = padrao if v is None else v              # o padrão só aparece, não é gravado
                var = tk.StringVar(value=fmt_param(param, v) if editavel else "auto")
                self._mix_ui[ch] = {"shown": shown, "touched": v is not None, "var": var}
                col = ttk.Frame(self.mix_body, style="Mixer.TFrame")
                col.pack(side="left", padx=(0, 14))
                usado = counts.get(ch, 0) > 0 or self.m.volume(ch) is not None
                estilo = "MixSel.TLabel" if ch == self.m.ch else ("MixName.TLabel" if usado else "MixDim.TLabel")
                lbl = ttk.Label(col, text=CANAIS.get(ch, "Extra"), style=estilo, cursor="hand2")
                lbl.pack()
                lbl.bind("<Button-1>", lambda e, c=ch: self.select_channel(c))
                ttk.Label(col, text=f"canal {ch}", style="MixCaption.TLabel").pack()
                if horiz:
                    sc = ttk.Scale(col, from_=0, to=127, orient="horizontal", length=66, value=shown,
                                   command=lambda val, c=ch: self.on_fader(c, val))
                    sc.pack(pady=(34, 34))                      # mantém a altura do painel
                else:
                    sc = ttk.Scale(col, from_=127, to=0, orient="vertical", length=90, value=shown,
                                   command=lambda val, c=ch: self.on_fader(c, val))
                    sc.pack(pady=(4, 2))
                if not editavel:
                    sc.state(["disabled"])                      # automação: não dá para editar um valor só
                self._mix_ui[ch]["scale"] = sc
                vl = ttk.Label(col, textvariable=var, style="MixVal.TLabel", cursor="hand2")
                vl.pack()
                vl.bind("<Double-Button-1>", lambda e, c=ch: self.reset_fader(c))

        def select_channel(self, ch):
            self.m.set_channel(ch)
            self.refresh_all(scroll=True)

        def reset_fader(self, ch):
            """Duplo clique no número: volta ao padrão (no pan, centro)."""
            param = self.mix_param_var.get()
            ui = self._mix_ui.get(ch)
            if ui is None or not self.m.param_editable(ch, param):
                return
            padrao = MIX_PARAMS[param][1]
            ui["touched"] = True
            self.on_fader(ch, padrao)
            try:
                ui["scale"].set(padrao)
            except Exception:
                pass

        def on_fader(self, ch, val):
            ui = self._mix_ui.get(ch)
            if ui is None or not self.m.sec:
                return
            param = self.mix_param_var.get()
            v = int(round(float(val)))
            cur = self.m.param_value(ch, param)
            if cur == v:
                return                                    # nada mudou (o ttk avisa ao posicionar o fader)
            if cur is None and not ui["touched"] and v == ui["shown"]:
                return
            if not self.m.param_editable(ch, param):
                return
            ui["touched"], ui["shown"] = True, v
            if self.m.set_param(ch, param, v, everywhere=self.mix_scope_var.get() == "todas") is None:
                return
            ui["var"].set(fmt_param(param, v))
            self._send_live_cc(ch, MIX_PARAMS[param][0], v)
            self.after_change()

        def _send_live_cc(self, ch, cc, v):
            """Manda o valor para o teclado na hora, para você ouvir enquanto arrasta."""
            if Player is None or self.midi is None or self.midi.port is None:
                return
            solo = self.scope_var.get().startswith("Só")
            oc = self.outch_var.get()
            c = int(oc) if solo and oc.isdigit() and ch == self.m.ch else ch
            try:
                self.midi.send(bytes([0xB0 | (c - 1), cc, v]))
            except Exception:
                pass

        def after_change(self):
            self.update_title()
            self.rebuild_schedule()

        # ---------- reprodução MIDI ----------
        def refresh_ports(self):
            if self.midi is None and Player is not None and rtmidi_available():
                try:
                    self.midi = MidiOut()
                except Exception as ex:
                    self.status.set(f"MIDI indisponível: {ex}")
            if self.midi is None:
                self.port_cb.config(values=[])
                self.status.set("Para tocar, instale: pip install python-rtmidi")
                return
            ports = self.midi.ports()
            self.port_cb.config(values=ports)
            if ports and self.port_var.get() not in ports:
                pick = next((i for i, n in enumerate(ports)
                             if any(k in n.lower() for k in ("psr", "sx600", "yamaha"))), None)
                if pick is not None:
                    self.port_cb.current(pick)
                    self.on_port()
            self.status.set(f"{len(ports)} porta(s) MIDI encontrada(s)")
            self.refresh_inputs()

        def refresh_inputs(self, force=False):
            if self.midi_in is None and Player is not None and rtmidi_available():
                try:
                    self.midi_in = MidiIn()
                except Exception as ex:
                    self.status.set(f"Entrada MIDI indisponível: {ex}")
                    return
            if self.midi_in is None:
                return
            names = self.midi_in.ports()
            self.in_cb.config(values=names)
            if names and (force or self.in_var.get() not in names):
                pick = match_input_port(self.port_var.get(), names)
                if pick is not None:
                    self.in_cb.current(pick)
                    self.on_in_port()

        def on_in_port(self, _=None):
            idx = self.in_cb.current()
            if self.midi_in is None or idx < 0:
                return
            try:
                self.midi_in.open(idx)
            except Exception as ex:
                messagebox.showerror("Entrada MIDI", str(ex))
                return
            self._kb_down.clear()
            self._draw_kb()
            if not self._in_polling:
                self._in_polling = True
                self.after(15, self._poll_in)

        def _poll_in(self):
            if self.midi_in is None or self.midi_in.port is None:
                self._in_polling = False
                return
            for msg in self.midi_in.drain():
                self._on_midi_in(msg)
            self.after(15, self._poll_in)

        def _on_midi_in(self, msg):
            ev = parse_midi_in(msg)
            if not ev:
                return
            if ev[0] == "on":
                self._kb_down[ev[1]] = ev[2]
                self.status.set(f"Tecla do teclado: {nome_nota(ev[1])} ({ev[1]})  velocity {ev[2]}")
                if len(self._kb_down) == 1:
                    self._ensure_visible(ev[1])
            elif ev[0] == "off":
                self._kb_down.pop(ev[1], None)
            else:
                self._kb_down.clear()
            self._draw_kb()

        def _ensure_visible(self, p):
            """Rola o piano roll só se a tecla apertada estiver fora da parte visível."""
            if not self.show_kb_var.get():
                return
            try:
                lo, hi = self.roll.yview()
            except (TypeError, ValueError):
                return
            H, y = 128 * ROW, (127 - p) * ROW
            if y < lo * H or y + ROW > hi * H:
                self._yview("moveto", max(0.0, (y - 5 * ROW) / H))

        def _draw_kb(self):
            self.keys.delete("kb")
            self.roll.delete("kb")
            if not self.show_kb_var.get() or not self.m.sec:
                return
            W = (self.m.sec[2] - self.m.sec[1]) * self.ppt()
            for p in self._kb_down:
                y = (127 - p) * ROW
                self.roll.create_rectangle(0, y, W, y + ROW, fill=self.pal["kb_row"], outline="",
                                           stipple="gray25", tags="kb")
                self.keys.create_rectangle(0, y, KEYW, y + ROW, fill=self.pal["kb_key"],
                                           outline=self.pal["kb_edge"], tags="kb")
                self.keys.create_text(KEYW - 4, y + ROW / 2, text=nome_nota(p), anchor="e",
                                      font=self._font(8, "bold"), fill=self.pal["kb_label"], tags="kb")

        def on_port(self, _=None):
            idx = self.port_cb.current()
            if self.midi is not None and idx >= 0:
                self._setup_sent.clear()
                try:
                    self.midi.open(idx)
                except Exception as ex:
                    messagebox.showerror("Porta MIDI", str(ex))
                    return
                self.refresh_inputs(force=True)       # a entrada do mesmo teclado

        def make_schedule(self):
            solo = self.scope_var.get().startswith("Só")
            oc = self.outch_var.get()
            try:
                bpm = float(self.bpm_var.get())
            except (ValueError, tk.TclError):
                bpm = None
            return build_schedule(self.m.style, self.m.sec[0],
                                  channel=self.m.ch if solo else None, bpm=bpm,
                                  send_setup=bool(self.setup_var.get()),
                                  out_channel=int(oc) if solo and oc.isdigit() else None,
                                  range_ticks=self.m.range, start_tick=self.m.start)

        def restart_play(self):
            """Se estiver tocando, recomeça já com o novo trecho/ponto de início."""
            if self.player and self.player.playing and self.m.sec:
                self.player.play(self.make_schedule())

        # ---------- régua: início e trecho ----------
        def _ruler_tick(self, e):
            return self.ruler.canvasx(e.x) / self.ppt()

        def on_ruler_down(self, e):
            if self.m.sec:
                self._rd = dict(px=self.ruler.canvasx(e.x), tick=self._ruler_tick(e), moved=False)

        def on_ruler_drag(self, e):
            d = self._rd
            if not d:
                return
            if abs(self.ruler.canvasx(e.x) - d["px"]) > 4:
                d["moved"] = True
            if d["moved"]:
                self.m.set_range(d["tick"], self._ruler_tick(e))
                self.redraw()

        def on_ruler_up(self, e):
            d, self._rd = self._rd, None
            if not d or not self.m.sec:
                return
            if d["moved"]:
                self.m.set_range(d["tick"], self._ruler_tick(e))
            else:
                self.m.set_start(d["tick"])
            t0 = self.m.sec[1]
            if self.m.range:
                a, b = self.m.range
                self.status.set(f"Trecho: {self.m.pos_text(t0 + a)}  até  {self.m.pos_text(t0 + b)}")
            elif self.m.start is not None:
                self.status.set(f"Começa em {self.m.pos_text(t0 + self.m.start)}")
            else:
                self.status.set("Tocando a seção inteira")
            self.redraw()
            self.restart_play()

        def on_ruler_clear(self, _=None):
            if self.m.sec:
                self.m.clear_markers()
                self.status.set("Tocando a seção inteira")
                self.redraw()
                self.restart_play()

        def rebuild_schedule(self):
            if self.player and self.player.playing and self.m.sec:
                self.player.set_schedule(self.make_schedule())

        def toggle_play(self):
            if self.player and self.player.playing:
                self.player.stop()
                self._set_play_button(False)
                self._hide_playhead()
                return
            if not self.m.style:
                return
            if Player is None:
                messagebox.showerror("Tocar", "sty_player.py não encontrado na pasta.")
                return
            if self.midi is None:
                self.refresh_ports()
            if self.midi is None or self.midi.port is None:
                messagebox.showinfo("Tocar", "Escolha a porta MIDI do teclado na lista. Se ela estiver "
                                    "vazia, instale a biblioteca (pip install python-rtmidi) e clique em Atualizar.")
                return
            self.player = Player(self.midi)
            self.player.play(self.make_schedule())
            self._set_play_button(True)
            self.after(300, self._poll_player)
            self.after(30, self._tick_playhead)

        # ---------- ouvir notas (teclado e piano roll) ----------
        def _audition_channel(self):
            """Canal MIDI de saída para ouvir notas, ou None se não há porta aberta.
            Na 1ª vez em cada canal, envia o timbre definido no arquivo."""
            if Player is None or self.midi is None or self.midi.port is None or not self.m.sec:
                return None
            solo = self.scope_var.get().startswith("Só")
            oc = self.outch_var.get()
            out = int(oc) if solo and oc.isdigit() else None
            ch = out or self.m.ch
            key = (self.m.ch, out)
            if self.setup_var.get() and key not in self._setup_sent:
                self._setup_sent.add(key)
                for msg in setup_messages(self.m.style, self.m.ch, out):
                    self.midi.send(msg)
            return ch

        def preview(self, pitch, vel=None, ms=350):
            ch = self._audition_channel()
            if ch is None or not 0 <= pitch <= 127:
                return
            old = self._prev.pop((ch, pitch), None)
            if old is not None:                      # mesma nota de novo: reinicia
                self.after_cancel(old)
                self.midi.send(bytes([0x80 | (ch - 1), pitch, 0]))
            self.midi.send(bytes([0x90 | (ch - 1), pitch, vel or self.m.vel]))
            self._prev[(ch, pitch)] = self.after(ms, lambda: self._preview_off(ch, pitch))

        def _preview_off(self, ch, pitch):
            if self._prev.pop((ch, pitch), None) is not None:
                self.midi.send(bytes([0x80 | (ch - 1), pitch, 0]))

        def key_pitch(self, e):
            p = 127 - int(self.keys.canvasy(e.y) // ROW)
            return p if 0 <= p <= 127 else None

        def on_key_down(self, e):
            p = self.key_pitch(e)
            if p is None or not self.m.sec:
                return
            ch = self._audition_channel()
            if ch is None:
                self.status.set("Para ouvir as notas, escolha a porta MIDI do teclado (e clique em Atualizar).")
                return
            self.key_up()
            self.midi.send(bytes([0x90 | (ch - 1), p, self.m.vel]))
            self._held = (ch, p)
            y = (127 - p) * ROW
            self.keys.create_rectangle(0, y, KEYW, y + ROW, fill=self.pal["hl"], outline=self.pal["hl_edge"], tags="hl")
            self.status.set(f"nota {nome_nota(p)} ({p})")

        def on_key_move(self, e):
            p = self.key_pitch(e)
            if p is not None and (self._held is None or p != self._held[1]):
                self.on_key_down(e)

        def key_up(self):
            if self._held:
                ch, p = self._held
                self._held = None
                if self.midi is not None and self.midi.port is not None:
                    self.midi.send(bytes([0x80 | (ch - 1), p, 0]))
            self.keys.delete("hl")

        # ---------- linha de reprodução ----------
        def _tick_playhead(self):
            if self.player and self.player.playing:
                self._update_playhead()
                self.after(30, self._tick_playhead)
            else:
                self._hide_playhead()

        def _hide_playhead(self):
            if self._ph is not None:
                self.roll.delete(self._ph)
                self.ruler.delete(self._ph_r)
                self._ph = self._ph_r = None

        def _update_playhead(self):
            pos = self.player.position() if self.player else None
            if not pos or not self.m.sec or pos[1].section != self.m.sec[0]:
                self._hide_playhead()               # parado, ou tocando outra seção
                return
            t, sched = pos
            x = (sched.offset + t) * sched.bpm * self.m.ppq / 60.0 * self.ppt()
            if self._ph is None:
                self._ph = self.roll.create_line(x, 0, x, 128 * ROW, fill=self.pal["playhead"], width=2)
                self._ph_r = self.ruler.create_line(x, 0, x, RULER_H, fill=self.pal["playhead"], width=3)
            else:
                self.roll.coords(self._ph, x, 0, x, 128 * ROW)
                self.ruler.coords(self._ph_r, x, 0, x, RULER_H)
            if self.follow_var.get():
                self._follow(x)

        def _follow(self, x):
            """Rola a tela só quando a linha sai da parte visível."""
            try:
                lo, hi = self.roll.xview()
            except (TypeError, ValueError):
                return
            W = (self.m.sec[2] - self.m.sec[1]) * self.ppt()
            if W > 0 and (x < lo * W or x > hi * W - 20):
                self._xview("moveto", max(0.0, (x - 40) / W))

        def _poll_player(self):
            if self.player and not self.player.playing:
                self._set_play_button(False)
            elif self.player:
                self.after(300, self._poll_player)

        def update_title(self):
            nome = os.path.basename(self.m.path) if self.m.path else "sem nome"
            self.title(f"{nome}{' *' if self.m.dirty else ''} - Editor de ritmos Yamaha")

        # ---------- seção / canal / opções ----------
        def on_section(self, _=None):
            sel = self.seclist.curselection()
            if not sel or not self.m.style:
                return
            self.m.open_section(self.m.style.sections()[sel[0]][0])
            self.refresh_all(scroll=True)

        def on_channel(self, _=None):
            self.m.set_channel(self.chbox.current() + 1)
            self.refresh_all(scroll=True)

        def on_snap(self, _=None):
            self.m.grade = self.snap_var.get()
            self.redraw()

        def on_vel(self):
            try:
                self.m.set_velocity(int(self.vel_var.get()))
            except (ValueError, tk.TclError):
                return
            self.redraw()
            self.after_change()

        def zoom(self, f):
            self.ppb = max(15, min(400, self.ppb * f))
            self.redraw()

        def do_undo(self):
            if self.m.undo():
                self.refresh_all()

        def on_delete_key(self, _=None):
            if isinstance(self.focus_get(), (tk.Spinbox, ttk.Spinbox, ttk.Combobox, tk.Entry, ttk.Entry)):
                return
            if self.m.delete_selected():
                self.redraw()
                self.after_change()

        # ---------- mouse ----------
        def on_press(self, e):
            if not self.m.sec:
                return
            self.roll.focus_set()
            tick, pitch = self.ev_tp(e)
            n = self.m.press(tick, pitch, EDGE / self.ppt())
            self._last_pitch = n.pitch
            self.preview(n.pitch, n.velocity)
            self.sync_vel()
            self.redraw()
            self.after_change()

        def on_drag(self, e):
            if self.m.drag:
                tick, pitch = self.ev_tp(e)
                if self.m.motion(tick, pitch):
                    self.redraw()
                    d = self.m.drag
                    if d and d["mode"] == "move" and d["n"].pitch != self._last_pitch:
                        self._last_pitch = d["n"].pitch
                        self.preview(self._last_pitch, d["n"].velocity)

        def on_release(self, _):
            self.m.release()
            self.redraw()
            self.after_change()

        def on_right(self, e):
            if self.m.sec and self.m.delete_at(*self.ev_tp(e)):
                self.redraw()
                self.after_change()

        def on_hover(self, e):
            if not self.m.sec:
                return
            tick, pitch = self.ev_tp(e)
            n = self.m.hit(tick, pitch)
            edge = n is not None and n.end - tick <= EDGE / self.ppt()
            self.roll.config(cursor="sb_h_double_arrow" if edge else "")
            if 0 <= pitch <= 127:
                self.status.set(f"{self.m.pos_text(tick)}  |  nota {nome_nota(pitch)} ({pitch})"
                                f"  |  grade {self.m.grade}")

        def sync_vel(self):
            self.vel_var.set(self.m.sel.velocity if self.m.sel else self.m.vel)

        # ---------- desenho ----------
        def refresh_all(self, scroll=False):
            counts = self.m.counts()
            vals = [f"Canal {c} - {CANAIS.get(c, '')} [{counts.get(c, 0)}]".replace(" -  [", " [")
                    for c in range(1, 17)]
            self.chbox.config(values=vals)
            self.chbox.current(self.m.ch - 1)
            self.sync_vel()
            self.rebuild_mixer()
            self.draw_keys()
            self.redraw()
            self.after_change()
            if scroll:
                self.scroll_to_notes()

        def scroll_to_notes(self):
            self.update_idletasks()
            ps = [n.pitch for n in self.m.notes]
            mid = (max(ps) + min(ps)) / 2 if ps else 60
            h = max(self.roll.winfo_height(), 1)
            top = (127 - mid) * ROW - h / 2
            self._yview("moveto", max(0.0, top / (128 * ROW)))
            self._xview("moveto", 0)

        def draw_keys(self):
            k, pal = self.keys, self.pal
            k.delete("all")
            k.config(scrollregion=(0, 0, KEYW, 128 * ROW))
            for p in range(128):
                y = (127 - p) * ROW
                k.create_rectangle(0, y, KEYW, y + ROW, outline=pal["key_border"],
                                   fill=pal["key_black"] if p % 12 in BLACK else pal["key_white"])
                if p % 12 == 0:
                    k.create_text(KEYW - 4, y + ROW / 2, text=nome_nota(p), anchor="e",
                                  font=self._font(8), fill=pal["key_label"])
            self._draw_kb()

        def redraw(self):
            c, m, pal = self.roll, self.m, self.pal
            c.delete("all")
            self.ruler.delete("all")
            self._ph = self._ph_r = None
            if not m.sec:
                return
            _, t0, t1 = m.sec
            ppt, ppq = self.ppt(), m.ppq
            W, H = (t1 - t0) * ppt, 128 * ROW
            c.config(scrollregion=(0, 0, W, H))
            self.ruler.config(scrollregion=(0, 0, W, RULER_H))
            for p in range(128):                       # fundo das teclas pretas
                if p % 12 in BLACK:
                    y = (127 - p) * ROW
                    c.create_rectangle(0, y, W, y + ROW, fill=pal["roll_black"], outline="")
            if m.range:                                # trecho selecionado
                x0, x1 = m.range[0] * ppt, m.range[1] * ppt
                c.create_rectangle(x0, 0, x1, H, fill=pal["range_band"], outline="", stipple="gray50")
                self.ruler.create_rectangle(x0, RULER_H - 7, x1, RULER_H, fill=pal["range_bar"], outline="")
            for p in range(0, 128, 12):                # linha de cada Dó
                y = (127 - p + 1) * ROW
                c.create_line(0, y, W, y, fill=pal["roll_octave"])
            step = m.snap * ppt                        # linhas da grade
            if step >= 6:
                k = 0
                while k * m.snap <= t1 - t0:
                    x = k * step
                    c.create_line(x, 0, x, H, fill=pal["roll_grid"])
                    k += 1
            for k in range((t1 - t0) // ppq + 1):      # tempos e compassos
                x = k * ppq * ppt
                forte = k % 4 == 0
                c.create_line(x, 0, x, H, fill=pal["roll_bar"] if forte else pal["roll_beat"])
                self.ruler.create_line(x, 0 if forte else RULER_H - 8, x, RULER_H, fill=pal["ruler_fg"])
                if forte:
                    self.ruler.create_text(x + 4, 3, text=str(k // 4 + 1), anchor="nw", fill=pal["ruler_fg"],
                                           font=self._font(9, "bold"))
            x_end = (t1 - t0) * ppt
            c.create_line(x_end, 0, x_end, H, fill=pal["section_end"], width=2)
            for n in m.notes:                          # notas (a selecionada por último)
                if n is not m.sel:
                    self._draw_note(n, pal["note"], pal["note_edge"])
            if m.sel in m.notes:
                self._draw_note(m.sel, pal["note_sel"], pal["note_sel_edge"])
            if m.start is not None:                    # onde a reprodução começa
                x = m.start * ppt
                c.create_line(x, 0, x, H, fill=pal["start_marker"], width=2, dash=(5, 3))
                self.ruler.create_polygon(x, RULER_H, x - 6, RULER_H - 10, x + 6, RULER_H - 10,
                                          fill=pal["start_marker"], outline="")
            self._draw_kb()
            self._update_playhead()

        def _draw_note(self, n, fill, outline):
            t0, ppt = self.m.sec[1], self.ppt()
            x0, x1 = (n.start - t0) * ppt, (n.end - t0) * ppt
            y = (127 - n.pitch) * ROW
            self.roll.create_rectangle(x0, y + 1, max(x1, x0 + 2), y + ROW - 1,
                                       fill=fill, outline=outline)


def main():
    if tk is None:
        sys.exit("Tkinter não encontrado. No Linux: sudo apt install python3-tk")
    App(sys.argv[1] if len(sys.argv) > 1 else None).mainloop()


if __name__ == "__main__":
    main()
