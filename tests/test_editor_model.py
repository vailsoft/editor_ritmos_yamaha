"""Testa a lógica de edição do editor (classe Model), sem abrir nenhuma janela."""
import os
import tempfile
import unittest

import editor_sty
from editor_sty import GM_PROGRAM_NAMES, GRADES, Model, gm_program_name
from sty_core import Style
from tests import helpers as h


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "base.sty")
        with open(self.path, "wb") as f:
            f.write(h.build_style_bytes())
        self.m = Model()
        self.m.load(self.path)
        self.m.open_section("Main A")
        self.m.set_channel(11)
        self.t0, self.t1 = self.m.sec[1], self.m.sec[2]


class TestGrade(Base):
    def test_valores_da_grade(self):
        esperado = {"1/4": 1920, "1/8": 960, "1/16": 480, "1/32": 240, "1/64": 120, "1/128": 60,
                    "1/8 tercina": 640, "1/16 tercina": 320, "1/32 tercina": 160, "Livre (1 tick)": 1}
        self.assertEqual(set(esperado), set(GRADES))
        for nome, ticks in esperado.items():
            self.m.grade = nome
            self.assertEqual(self.m.snap, ticks, nome)
        self.m.grade = "Livre (1 tick)"
        self.assertEqual(self.m.new_len, 480)          # nota nova nunca nasce com 1 tick

    def test_igualar_o_tamanho_de_uma_nota_curta(self):
        """Notas de 180 ticks só são alcançáveis com a grade fina ou livre."""
        self.m.set_channel(9)
        alvo = 180
        for grade, deve_chegar in (("1/16", False), ("1/64", False), ("1/128", True), ("Livre (1 tick)", True)):
            m = Model()
            m.load(self.path)
            m.open_section("Main A")
            m.set_channel(9)
            m.grade = grade
            n = next(x for x in m.notes if x.end - x.start == 224)
            m.press(n.end - 3, n.pitch, 20)
            m.motion(n.start + alvo, n.pitch)
            m.release()
            self.assertEqual(n.end - n.start == alvo, deve_chegar, grade)


class TestEdicao(Base):
    def test_criar_com_arrasto_mover_apagar_e_desfazer(self):
        original = self.m.style.to_bytes()
        n_antes = len(self.m.notes)
        self.m.press(self.t0 + 480 * 4 + 10, 50, 20)                     # clique no vazio cria
        self.assertEqual(len(self.m.notes), n_antes + 1)
        self.m.motion(self.t0 + 480 * 4 + 480 * 3, 50)                    # arrasta: estica
        self.m.release()
        nova = self.m.sel
        self.assertEqual((nova.start, nova.pitch), (self.t0 + 480 * 4, 50))
        self.assertGreater(nova.end - nova.start, 480)
        self.m.press(nova.start + 5, 50, 20)                              # arrasta: move
        self.m.motion(nova.start + 5 + 1920, 52)
        self.m.release()
        self.assertEqual(nova.pitch, 52)
        self.assertTrue(self.m.delete_at(nova.start + 5, 52))
        self.assertEqual(len(self.m.notes), n_antes)
        while self.m.undo():
            pass
        self.assertEqual(self.m.style.to_bytes(), original, "desfazer tudo volta ao original")

    def test_limites_da_secao(self):
        n = self.m.notes[0]
        self.m.press(n.start + 5, n.pitch, 20)
        self.m.motion(10 ** 7, 500)
        self.m.release()
        self.assertLessEqual(n.end, self.t1)
        self.assertLessEqual(n.pitch, 127)
        self.m.press(n.start + 5, n.pitch, 20)
        self.m.motion(-10 ** 7, -500)
        self.m.release()
        self.assertGreaterEqual(n.start, self.t0)
        self.assertGreaterEqual(n.pitch, 0)

    def test_velocity(self):
        n = self.m.notes[0]
        self.m.sel = n
        self.m.set_velocity(64)
        self.assertEqual(n.velocity, 64)
        self.m.set_velocity(999)
        self.assertEqual(n.velocity, 127)

    def test_controles_midi_atualizam_mixer_e_desfazem_juntos(self):
        original = self.m.style.to_bytes()
        self.m.set_param(11, "volume", 72)
        self.m.set_param(11, "pan", 38)
        self.m.set_param(11, "reverb", 91)
        self.assertEqual(self.m.style.get_cc("Main A", 11, 7), 72)
        self.assertEqual(self.m.style.get_cc("Main A", 11, 10), 38)
        self.assertEqual(self.m.style.get_cc("Main A", 11, 91), 91)
        self.assertIn(11, self.m.mixer_channels())
        self.assertTrue(self.m.undo())
        self.assertEqual(self.m.style.to_bytes(), original)

    def test_salvar_cria_backup_e_confere(self):
        self.m.press(self.t0 + 100, 60, 20)
        self.m.release()
        self.m.save(self.path)
        self.assertTrue(os.path.exists(self.path + ".bak"))
        self.assertEqual(h.ler(self.path + ".bak"), h.build_style_bytes())
        self.assertEqual(len(Style.load(self.path).get_notes("Main A", 11)), 5)
        self.assertFalse(self.m.dirty)

    def test_notas_gravadas_preservam_duracao_e_agrupam_desfazer(self):
        original = self.m.style.to_bytes()
        length = self.t1 - self.t0
        self.m.begin_recording()
        self.assertTrue(self.m.add_recorded_note(121, 600, 60, 83))
        self.assertTrue(self.m.add_recorded_note(length - 10, length + 50, 64, 70))
        self.assertFalse(self.m.add_recorded_note(length, length + 50, 67, 90))
        self.m.end_recording()

        gravadas = [n for n in self.m.notes if n.pitch in (60, 64)]
        self.assertEqual([(n.start - self.t0, n.end - self.t0, n.velocity)
                          for n in gravadas], [(121, 600, 83), (length - 10, length, 70)])
        self.assertTrue(self.m.undo())
        self.assertEqual(self.m.style.to_bytes(), original)

    def test_duplicar_notas_mescla_desloca_limita_e_desfaz(self):
        # A Fill In tem um compasso; esta nota começa antes do fim e precisa ser cortada.
        self.m.style.add_note(11, 45, self.t0 + self.m.ppq * 4 - 100, 300, 75)
        self.m.load_notes()
        original = self.m.style.to_bytes()
        source_before = [(n.pitch, n.start, n.end, n.velocity) for n in self.m.notes]

        copied, clipped, skipped = self.m.duplicate_notes_to("Fill In AA", 12)

        self.assertEqual((copied, clipped, skipped), (3, 1, 2))
        target_start = self.m.style.sections()[1][1]
        destination = self.m.style.get_notes("Fill In AA", 12)
        by_pitch = {n.pitch: n for n in destination}
        self.assertEqual(set(by_pitch), {36, 38, 45, 60, 64})
        self.assertEqual((by_pitch[36].start, by_pitch[36].end - by_pitch[36].start,
                          by_pitch[36].velocity), (target_start, 960, 100))
        self.assertEqual((by_pitch[38].start - target_start,
                          by_pitch[38].end - by_pitch[38].start), (1920, 960))
        self.assertEqual((by_pitch[45].start - target_start,
                          by_pitch[45].end - target_start), (self.m.ppq * 4 - 100,
                                                             self.m.ppq * 4))
        self.assertEqual([(n.pitch, n.start, n.end, n.velocity) for n in self.m.notes],
                         source_before)
        with self.assertRaises(ValueError):
            self.m.duplicate_notes_to("Main A", 11)

        self.assertTrue(self.m.undo())
        self.assertEqual(self.m.style.to_bytes(), original)

    def test_copiar_trecho_e_colar_no_ponto_com_cortes_e_desfazer(self):
        self.m.style.add_note(11, 45, self.t0 + 1800, 1000, 77)
        self.m.style.add_note(11, 46, self.t0 + 2600, 600, 88)
        self.m.load_notes()
        self.m.set_range(1920, 2880)
        clipboard = self.m.copy_range_notes()
        self.assertEqual({pitch: (offset, duration, velocity)
                          for pitch, offset, duration, velocity in clipboard},
                         {38: (0, 960, 90), 45: (0, 880, 77), 46: (680, 280, 88)})
        original = self.m.style.to_bytes()
        source_before = [(n.pitch, n.start, n.end, n.velocity)
                         for n in self.m.notes if n.start < self.t0 + 3000]

        copied, clipped, skipped = self.m.paste_notes_at(clipboard, self.t0 + 4800)
        self.assertEqual((copied, clipped, skipped), (3, 0, 0))
        pasted = [n for n in self.m.style.get_notes("Main A", 11)
                  if self.t0 + 4800 <= n.start < self.t0 + 6000]
        self.assertEqual({n.pitch: (n.start - self.t0 - 4800, n.end - n.start, n.velocity)
                          for n in pasted},
                         {38: (0, 960, 90), 45: (0, 880, 77), 46: (680, 280, 88)})
        self.assertEqual([(n.pitch, n.start, n.end, n.velocity)
                          for n in self.m.style.get_notes("Main A", 11)
                          if n.start < self.t0 + 3000], source_before)
        self.assertTrue(self.m.undo())
        self.assertEqual(self.m.style.to_bytes(), original)

        copied, clipped, skipped = self.m.paste_notes_at(
            clipboard, self.t1 - self.m.snap)
        self.assertEqual((copied, clipped, skipped), (2, 2, 1))
        self.assertTrue(self.m.undo())
        self.assertEqual(self.m.style.to_bytes(), original)


class TestTrecho(Base):
    def test_inicio_e_trecho_seguem_a_grade(self):
        self.m.grade = "1/8"
        self.m.set_start(3000)
        self.assertEqual(self.m.start, 2880)
        self.m.set_range(2000, 9000)
        self.assertEqual(self.m.range, (1920, 8640))
        self.assertIsNone(self.m.start)
        self.m.set_range(500, 500)
        self.assertIsNone(self.m.range)
        self.m.set_start(0)
        self.assertIsNone(self.m.start, "início em 0 equivale a tocar tudo")

    def test_trocar_de_secao_limpa(self):
        self.m.set_start(4000)
        self.m.open_section("Fill In AA")
        self.assertIsNone(self.m.start)
        self.assertIsNone(self.m.range)


class TestNovoEmBranco(Base):
    def test_novo_em_branco(self):
        self.m.new_blank()
        self.assertEqual(self.m.style.get_notes("Main A", 11), [])
        self.assertEqual(self.m.style.sections(), Style.load(self.path).sections())
        self.assertTrue(self.m.is_new and self.m.dirty and self.m.path is None)
        self.m.open_section("Main A")
        self.m.set_channel(11)
        self.m.press(self.m.sec[1] + 10, 36, 20)
        self.m.release()
        novo = os.path.join(self.tmp.name, "MEU_RITMO.sty")
        self.m.save(novo)
        r = Style.load(novo)
        self.assertEqual(len(r.get_notes("Main A", 11)), 1)
        self.assertEqual([e.data for e in r.events if e.kind == "meta" and e.meta_type == 3][0], b"MEU_RITMO.sty")
        self.assertEqual(r.others, Style.load(self.path).others)
        self.assertFalse(self.m.is_new)
        self.assertEqual(h.ler(self.path), h.build_style_bytes(), "o original não muda")


class TestImportSemTk(unittest.TestCase):
    def test_modulo_importa_e_expoe_helpers(self):
        self.assertEqual(editor_sty.nome_nota(60), "C3")        # convenção Yamaha: C3 = 60
        self.assertEqual(editor_sty.nome_nota(61), "C#3")
        self.assertEqual(set(editor_sty.PALETTES["claro"]), set(editor_sty.PALETTES["escuro"]))

    def test_nomes_gm_so_para_banco_padrao_e_canais_melodicos(self):
        self.assertEqual(len(GM_PROGRAM_NAMES), 128)
        self.assertEqual(gm_program_name(11, 0, 0, 0), "Acoustic Grand Piano")
        self.assertIsNone(gm_program_name(11, 0, 62, 0))
        self.assertIsNone(gm_program_name(9, 0, 0, 0))


if __name__ == "__main__":
    unittest.main()
