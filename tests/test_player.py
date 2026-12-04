import sys
import time
import types
import unittest
from unittest import mock

from sty_core import Style
from sty_player import (MidiIn, Player, Schedule, build_schedule, match_input_port, parse_midi_in,
                        setup_messages, tempo_bpm, timbre_messages)
from tests import helpers as h

FAST = 138 * 200          # andamento acelerado: 1 compasso dura ~10 ms


def eventos(sched, tipo):
    return [m for _, m in sched.events if m[0] & 0xF0 == tipo]


class Saida:
    """Porta MIDI de mentira: guarda tudo que o Player envia."""

    def __init__(self):
        self.msgs = []

    def send(self, m):
        self.msgs.append(bytes(m))

    def ons(self):
        return [m for m in self.msgs if m[0] & 0xF0 == 0x90]

    def offs(self):
        return [m for m in self.msgs if m[0] & 0xF0 == 0x80]


def esperar(cond, tempo=5.0):
    fim = time.time() + tempo
    while time.time() < fim:
        if cond():
            return True
        time.sleep(0.005)
    return False


class TestSchedule(unittest.TestCase):
    def setUp(self):
        self.s = Style.from_bytes(h.build_style_bytes())

    def test_andamento_do_arquivo(self):
        self.assertAlmostEqual(tempo_bpm(self.s), h.BPM, places=1)

    def test_secao_inteira(self):
        sc = build_schedule(self.s, "Main A")
        self.assertEqual(len(eventos(sc, 0x90)), 7)            # 4 do baixo + 3 da bateria
        self.assertEqual(len(eventos(sc, 0x80)), 7)
        self.assertAlmostEqual(sc.length, 2 * 4 * 60 / h.BPM, places=3)
        tempos = [t for t, _ in sc.events]
        self.assertEqual(tempos, sorted(tempos))
        self.assertTrue(all(0 <= t <= sc.length + 1e-9 for t in tempos))
        self.assertEqual(sc.section, "Main A")

    def test_setup_so_mensagens_de_canal(self):
        msgs = setup_messages(self.s)
        self.assertEqual(len(msgs), 4)                         # 2 canais x (banco + timbre)
        self.assertTrue(all(m[0] & 0xF0 in (0xB0, 0xC0) for m in msgs))
        self.assertEqual(build_schedule(self.s, "Main A", send_setup=False).setup, [])

    def test_timbre_messages_isola_banco_e_programa_e_redireciona_canal(self):
        msgs = timbre_messages(self.s, 9)
        self.assertEqual(msgs, [bytes([0xB8, 0, 62]), bytes([0xC8, 0])])
        self.assertEqual(timbre_messages(self.s, 9, 1),
                         [bytes([0xB0, 0, 62]), bytes([0xC0, 0])])

    def test_so_um_canal_e_redirecionamento(self):
        sc = build_schedule(self.s, "Main A", channel=11)
        self.assertEqual({m[0] & 0x0F for _, m in sc.events}, {10})
        self.assertEqual(len(eventos(sc, 0x90)), 4)
        rd = build_schedule(self.s, "Main A", channel=11, out_channel=1)
        self.assertEqual({m[0] & 0x0F for _, m in rd.events}, {0})

    def test_lista_de_canais_filtra_notas_e_mensagens_de_setup(self):
        sc = build_schedule(self.s, "Main A", channels={9, 11})
        self.assertEqual({m[0] & 0x0F for _, m in sc.events}, {8, 10})
        self.assertEqual(len(eventos(sc, 0x90)), 7)
        self.assertEqual({m[0] & 0x0F for m in sc.setup}, {8})

        intersected = build_schedule(self.s, "Main A", channel=11, channels={9, 11})
        self.assertEqual({m[0] & 0x0F for _, m in intersected.events}, {10})
        self.assertEqual(intersected.setup, [])
        silent = build_schedule(self.s, "Main A", channels=set())
        self.assertEqual(silent.events, [])
        self.assertEqual(silent.setup, [])

    def test_trecho_em_loop(self):
        sc = build_schedule(self.s, "Main A", range_ticks=(h.BAR, 2 * h.BAR))   # só o 2º compasso
        self.assertEqual(len(eventos(sc, 0x90)), 2)             # notas 40 e 43
        self.assertAlmostEqual(sc.length, 4 * 60 / h.BPM, places=3)
        self.assertAlmostEqual(sc.offset, 4 * 60 / h.BPM, places=3)
        self.assertTrue(all(0 <= t <= sc.length + 1e-9 for t, _ in sc.events))

    def test_inicio_no_meio_e_ignorado_com_trecho(self):
        sc = build_schedule(self.s, "Main A", start_tick=h.BAR // 2)
        self.assertAlmostEqual(sc.start, 2 * 60 / h.BPM, places=3)
        both = build_schedule(self.s, "Main A", range_ticks=(h.BAR, 2 * h.BAR), start_tick=100)
        self.assertEqual(both.start, 0.0)


class TestPlayer(unittest.TestCase):
    def setUp(self):
        self.s = Style.from_bytes(h.build_style_bytes())
        self.out = Saida()
        self.p = Player(self.out)

    def tearDown(self):
        self.p.stop()

    def test_primeira_volta_no_meio_e_depois_inteira(self):
        sc = build_schedule(self.s, "Main A", bpm=FAST, start_tick=h.BAR // 2)
        todas = [m[:2] for t, m in sc.events if m[0] & 0xF0 == 0x90]
        depois = [m[:2] for t, m in sc.events if m[0] & 0xF0 == 0x90 and t >= sc.start]
        self.assertLess(len(depois), len(todas))
        self.p.play(sc)
        self.assertTrue(esperar(lambda: len(self.out.ons()) >= len(depois) + len(todas)))
        self.p.stop()
        tocadas = [m[:2] for m in self.out.ons()]
        self.assertEqual(tocadas[:len(depois)], depois)
        self.assertEqual(tocadas[len(depois):len(depois) + len(todas)], todas)

    def test_parar_silencia_os_canais_usados(self):
        self.p.play(build_schedule(self.s, "Main A", bpm=FAST))
        self.assertTrue(esperar(lambda: self.out.ons()))
        self.p.stop()
        self.assertFalse(self.p.playing)
        self.assertIsNone(self.p.position())
        usados = {m[0] & 0x0F for m in self.out.ons()}
        for ch in usados:
            self.assertIn(bytes([0xB0 | ch, 123, 0]), self.out.msgs)

    def test_trocar_a_sequencia_durante_o_play(self):
        self.p.play(build_schedule(self.s, "Main A", bpm=FAST))
        self.assertTrue(esperar(lambda: self.out.ons()))
        self.p.set_schedule(build_schedule(self.s, "Fill In AA", channel=12, bpm=FAST))
        marca = len(self.out.msgs)
        self.assertTrue(esperar(lambda: any(m[0] & 0x0F == 11 for m in self.out.ons()[-3:])))
        self.p.stop()
        self.assertTrue(len(self.out.msgs) > marca)

    def test_atualizar_filtro_imediatamente_preserva_posicao_e_notas_ativas(self):
        anterior = Schedule(events=[
            (0.0, bytes([0x90, 60, 100])),
            (0.4, bytes([0x80, 60, 0])),
        ], length=0.6)
        novo = Schedule(events=[
            (0.0, bytes([0x91, 62, 90])),
            (0.4, bytes([0x81, 62, 0])),
        ], length=0.6)
        self.p.play(anterior)
        self.assertTrue(esperar(lambda: self.out.ons()))
        time.sleep(0.04)
        pos_antes = self.p.position()[0]

        self.p.set_schedule(novo, immediate=True)

        self.assertTrue(esperar(lambda: any(m[:2] == bytes([0x91, 62])
                                            for m in self.out.ons())))
        self.assertTrue(esperar(lambda: self.p.position()[1] is novo))
        pos_depois, _ = self.p.position()
        self.assertGreaterEqual(pos_depois, pos_antes - 0.02)
        self.assertLess(pos_depois, 0.3)
        self.assertIn(bytes([0x80, 60, 0]), self.out.msgs)

    def test_posicao_durante_o_play(self):
        sc = build_schedule(self.s, "Main A", bpm=FAST)
        self.assertIsNone(self.p.position())
        self.p.play(sc)
        self.assertTrue(esperar(lambda: self.p.position() is not None))
        t, s = self.p.position()
        self.assertTrue(0 <= t <= sc.length)
        self.assertEqual(s.section, "Main A")

    def test_pausar_congela_posicao_e_retoma_notas_sustentadas(self):
        sched = Schedule(events=[
            (0.0, bytes([0x90, 60, 90])),
            (0.4, bytes([0x80, 60, 0])),
        ], length=0.5)
        self.p.play(sched)
        self.assertTrue(esperar(lambda: self.out.ons()))
        time.sleep(0.03)
        self.assertTrue(self.p.pause())
        pos = self.p.position()[0]
        self.assertTrue(self.p.paused)
        time.sleep(0.04)
        self.assertAlmostEqual(self.p.position()[0], pos, delta=0.01)
        self.assertTrue(self.p.resume())
        self.assertTrue(esperar(lambda: len(self.out.offs()) >= 2))
        self.assertFalse(self.p.paused)

    def test_parar_enquanto_pausado(self):
        sched = Schedule(events=[
            (0.0, bytes([0x90, 60, 90])),
            (0.4, bytes([0x80, 60, 0])),
        ], length=0.5)
        self.p.play(sched)
        self.assertTrue(esperar(lambda: self.out.ons()))
        self.assertTrue(self.p.pause())
        self.p.stop()
        self.assertFalse(self.p.playing)
        self.assertIsNone(self.p.position())
        self.assertIn(bytes([0xB0, 123, 0]), self.out.msgs)


class TestEntradaMidi(unittest.TestCase):
    NOMES = ["Midi Through:Midi Through Port-0 14:0", "PSR-SX600:PSR-SX600 MIDI 1 24:0",
             "PSR-SX600:PSR-SX600 MIDI 2 24:1"]

    def test_casar_porta_de_saida_com_a_de_entrada(self):
        self.assertEqual(match_input_port(self.NOMES[1], self.NOMES), 1)
        self.assertEqual(match_input_port("PSR-SX600:PSR-SX600 MIDI 1 28:0", self.NOMES[:2]), 1)
        self.assertEqual(match_input_port("PSR-SX600 1", ["Microsoft GS", "MIDIIN2 (PSR-SX600)"]), 1)
        self.assertIsNone(match_input_port("Outro", self.NOMES[:1]))

    def test_interpretar_mensagens(self):
        self.assertEqual(parse_midi_in(bytes([0x90, 60, 100])), ("on", 60, 100))
        self.assertEqual(parse_midi_in(bytes([0x90, 60, 0])), ("off", 60))
        self.assertEqual(parse_midi_in(bytes([0x83, 60, 64])), ("off", 60))
        self.assertEqual(parse_midi_in(bytes([0xB0, 123, 0])), ("clear",))
        self.assertEqual(parse_midi_in(bytes([0xBA, 7, 92])), ("cc", 11, 7, 92))
        self.assertEqual(parse_midi_in(bytes([0xB0, 64, 127])), ("cc", 1, 64, 127))
        self.assertIsNone(parse_midi_in(b""))

    def test_midiin_com_rtmidi_simulado(self):
        class RtIn:
            def __init__(self):
                self.cb = None

            def ignore_types(self, **k):
                self.ign = k

            def get_ports(self):
                return TestEntradaMidi.NOMES

            def open_port(self, i):
                self.opened = i

            def set_callback(self, f):
                self.cb = f

            def cancel_callback(self):
                self.cb = None

            def close_port(self):
                self.opened = None

        falso = types.ModuleType("rtmidi")
        falso.MidiIn = RtIn
        with mock.patch.dict(sys.modules, {"rtmidi": falso}):
            mi = MidiIn()
            self.assertEqual(mi._rt.ign, {"sysex": True, "timing": True, "active_sense": True})
            mi.open(1)
            mi._rt.cb(([0x90, 60, 100], 0.0), None)             # como o rtmidi chama
            mi._rt.cb(([0x80, 60, 0], 0.1), None)
            self.assertEqual(mi.drain(), [bytes([0x90, 60, 100]), bytes([0x80, 60, 0])])
            self.assertEqual(mi.drain(), [])
            mi.close()
            self.assertIsNone(mi.port)
            self.assertIsNone(mi._rt.cb)


if __name__ == "__main__":
    unittest.main()
