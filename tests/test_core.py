import os
import tempfile
import unittest

from sty_core import Style
from tests import helpers as h


def sem_notas(style):
    return [e for e in style.events if e.kind == "ch" and (e.status & 0xF0) in (0x80, 0x90)]


class TestLeituraEGravacao(unittest.TestCase):
    def setUp(self):
        self.data = h.build_style_bytes()
        self.s = Style.from_bytes(self.data)

    def test_ida_e_volta_identica(self):
        self.assertEqual(self.s.to_bytes(), self.data)

    def test_ida_e_volta_sem_running_status(self):
        d = h.build_style_bytes(running_status=False)
        self.assertEqual(Style.from_bytes(d).to_bytes(), d)

    def test_cabecalho_e_secoes(self):
        self.assertEqual(self.s.ppq, h.PPQ)
        self.assertEqual(self.s.format_version(), "SFF2")
        self.assertEqual(self.s.sections(), [tuple(h.MAIN_A), tuple(h.FILL_AA)])

    def test_chunks_extras_preservados(self):
        self.assertEqual([t for t, _ in self.s.others], [b"CASM", b"OTSc"])
        self.assertEqual(self.s.casm_sections(), ["Main A", "Fill In AA"])

    def test_salvar_e_recarregar(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "x.sty")
            self.s.save(p)
            self.assertEqual(h.ler(p), self.data)
            self.assertEqual(Style.load(p).to_bytes(), self.data)


class TestNotas(unittest.TestCase):
    def setUp(self):
        self.s = Style.from_bytes(h.build_style_bytes())

    def test_contagem_por_secao_e_canal(self):
        self.assertEqual(len(self.s.get_notes("Main A", 11)), 4)
        self.assertEqual(len(self.s.get_notes("Main A", 9)), 3)
        self.assertEqual(len(self.s.get_notes("Fill In AA", 12)), 2)
        self.assertEqual(self.s.get_notes("Fill In AA", 11), [])

    def test_pareia_note_off_e_note_on_com_velocity_zero(self):
        n = {x.pitch: x for x in self.s.get_notes("Main A", 11)}
        self.assertEqual((n[36].start, n[36].end), (h.MAIN_A[1], h.MAIN_A[1] + 960))       # 0x80
        self.assertEqual(n[38].end - n[38].start, 960)                                     # 0x90 vel 0
        self.assertEqual(n[43].end, h.MAIN_A[2])                                           # no fim da seção

    def test_notas_por_canal(self):
        self.assertEqual(self.s.notes_per_channel(*h.MAIN_A[1:]), {9: 3, 11: 4})

    def test_transpor_muda_so_dois_eventos(self):
        antes = [(e.tick, e.status, e.data) for e in self.s.events]
        self.s.get_notes("Main A", 11)[0].pitch += 12
        self.s.normalize()
        depois = [(e.tick, e.status, e.data) for e in self.s.events]
        self.assertEqual(sum(a != b for a, b in zip(antes, depois)), 2)
        self.assertEqual(len(Style.from_bytes(self.s.to_bytes()).get_notes("Main A", 11)), 4)

    def test_adicionar_e_apagar(self):
        n = self.s.add_note(11, 50, h.MAIN_A[1] + 100, 240, 90)
        self.assertEqual(len(self.s.get_notes("Main A", 11)), 5)
        self.assertEqual(self.s.events[-1].meta_type, 0x2F, "End of Track deve continuar por último")
        ticks = [e.tick for e in self.s.events]
        self.assertEqual(ticks, sorted(ticks))
        s2 = Style.from_bytes(self.s.to_bytes())
        self.assertEqual(len(s2.get_notes("Main A", 11)), 5)
        self.s.delete_note(n)
        self.assertEqual(len(self.s.get_notes("Main A", 11)), 4)
        self.assertEqual(self.s.to_bytes(), h.build_style_bytes())

    def test_velocity_minima_e_1(self):
        n = self.s.get_notes("Main A", 11)[0]
        n.velocity = 0
        self.assertEqual(n.velocity, 1)


class TestEmBranco(unittest.TestCase):
    def test_clear_notes_mantem_o_resto(self):
        s = Style.from_bytes(h.build_style_bytes())
        s.clear_notes()
        self.assertEqual(sem_notas(s), [])
        self.assertEqual(s.sections(), [tuple(h.MAIN_A), tuple(h.FILL_AA)])
        self.assertEqual(s.others, Style.from_bytes(h.build_style_bytes()).others)
        self.assertEqual(s.events[-1].meta_type, 0x2F)
        again = Style.from_bytes(s.to_bytes())                 # continua um arquivo válido
        self.assertEqual(again.to_bytes(), s.to_bytes())

    def test_set_name(self):
        s = Style.from_bytes(h.build_style_bytes())
        self.assertTrue(s.set_name("NOVO.sty"))
        nome = [e.data for e in s.events if e.kind == "meta" and e.meta_type == 0x03][0]
        self.assertEqual(nome, b"NOVO.sty")


if __name__ == "__main__":
    unittest.main()
