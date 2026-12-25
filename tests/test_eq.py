#!/usr/bin/env python3
# OpenSC8 Mixer - testes do núcleo do EQ (Fase 2). Sem hardware: não precisam
# da SC8 nem do PipeWire rodando, só conferem modelo, JSON e texto gerado.
# Rode com: python3 -m unittest tests.test_eq -v
# SPDX-License-Identifier: GPL-3.0-or-later
import copy
import json
import math
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from opensc8_mixer import config as C, eq, pwconf  # noqa: E402


class TestBandas(unittest.TestCase):
    def test_clamp_frequencia_ganho_q(self):
        baixa = eq.EqBand("peaking", freq=1, gain=-99, q=0)
        self.assertEqual(baixa.freq, eq.MIN_FREQ)
        self.assertEqual(baixa.gain, eq.MIN_GAIN)
        self.assertEqual(baixa.q, eq.MIN_Q)
        alta = eq.EqBand("peaking", freq=999999, gain=99, q=999)
        self.assertEqual(alta.freq, eq.MAX_FREQ)
        self.assertEqual(alta.gain, eq.MAX_GAIN)
        self.assertEqual(alta.q, eq.MAX_Q)

    def test_valores_dentro_da_faixa_ficam(self):
        banda = eq.EqBand("lowshelf", freq=100, gain=3.5, q=0.7)
        self.assertEqual((banda.freq, banda.gain, banda.q), (100.0, 3.5, 0.7))
        self.assertEqual(banda.label, "bq_lowshelf")

    def test_apelidos_de_tipo(self):
        self.assertEqual(eq.EqBand("bell").type, "peaking")
        self.assertEqual(eq.EqBand("low shelf").type, "lowshelf")
        self.assertEqual(eq.EqBand("High-Shelf").type, "highshelf")

    def test_tipo_desconhecido(self):
        with self.assertRaises(eq.EqError):
            eq.EqBand("notch")

    def test_numeros_invalidos(self):
        for kwargs in ({"freq": "1000"}, {"gain": True}, {"q": None},
                       {"freq": math.nan}, {"gain": math.inf}):
            with self.assertRaises(eq.EqError, msg=repr(kwargs)):
                eq.EqBand(**kwargs)

    def test_enabled_precisa_ser_bool(self):
        with self.assertRaises(eq.EqError):
            eq.EqBand(enabled="sim")


class TestPresets(unittest.TestCase):
    def test_presets_embutidos(self):
        self.assertEqual(set(eq.preset_names()), {"flat", "game", "music", "movie"})
        for nome in eq.preset_names():
            preset = eq.get_preset(nome)
            self.assertLessEqual(len(preset.bands), eq.MAX_BANDS)
            self.assertTrue(preset.bands)

    def test_flat_e_neutro(self):
        self.assertTrue(all(b.gain == 0.0 for b in eq.get_preset("flat").bands))

    def test_game_music_movie_tem_curva(self):
        for nome in ("game", "music", "movie"):
            ganhos = [b.gain for b in eq.get_preset(nome).bands]
            self.assertTrue(any(g != 0.0 for g in ganhos), nome)

    def test_apelido_em_portugues(self):
        self.assertIs(eq.get_preset("jogo"), eq.get_preset("game"))
        self.assertIs(eq.get_preset("Música"), eq.get_preset("music"))
        self.assertIs(eq.get_preset("filme"), eq.get_preset("movie"))

    def test_preset_desconhecido(self):
        with self.assertRaises(eq.EqError):
            eq.get_preset("rock")

    def test_limite_de_10_bandas(self):
        dez = tuple(eq.EqBand(freq=100 * (i + 1)) for i in range(10))
        preset = eq.EqPreset("Dez", dez)
        with self.assertRaises(eq.EqError):
            preset.with_band(eq.EqBand())
        with self.assertRaises(eq.EqError):
            eq.EqPreset("Onze", dez + (eq.EqBand(),))


class TestJson(unittest.TestCase):
    def test_roundtrip(self):
        preset = eq.EqPreset(
            "Meu preset",
            (eq.EqBand("lowshelf", 80, -2.0, 0.7),
             eq.EqBand("bell", 3000, 3.0, 1.2),
             eq.EqBand("highshelf", 10000, 1.0, 0.7, enabled=False)),
            target="fone", description="teste")
        voltou = eq.preset_from_json(eq.preset_to_json(preset))
        self.assertEqual(voltou, preset)

    def test_exportar_e_importar_arquivo(self):
        preset = eq.get_preset("game")
        with tempfile.TemporaryDirectory() as pasta:
            caminho = os.path.join(pasta, "sub", "game.json")
            eq.export_preset(preset, caminho)
            self.assertEqual(eq.import_preset(caminho), preset)

    def test_json_invalido(self):
        for texto in ("", "não é json", "[1, 2]", '"texto"'):
            with self.assertRaises(eq.EqError, msg=repr(texto)):
                eq.preset_from_json(texto)

    def test_campos_invalidos(self):
        base = eq.get_preset("flat").to_dict()
        casos = []
        for chave, valor in (("format", "outro"), ("version", 99),
                             ("target", "subwoofer"), ("bands", "não-lista")):
            caso = copy.deepcopy(base)
            caso[chave] = valor
            casos.append(caso)
        caso = copy.deepcopy(base)
        caso["surpresa"] = True
        casos.append(caso)
        caso = copy.deepcopy(base)
        del caso["name"]
        casos.append(caso)
        for caso in casos:
            with self.assertRaises(eq.EqError, msg=json.dumps(caso)):
                eq.preset_from_json(json.dumps(caso))

    def test_banda_fora_da_faixa_e_erro_na_importacao(self):
        # Importar é estrito: não faz clamp em silêncio num arquivo.
        dados = {"name": "X", "bands": [{"type": "peaking", "freq": 5}]}
        with self.assertRaises(eq.EqError):
            eq.preset_from_json(json.dumps(dados))

    def test_mais_de_10_bandas_no_json(self):
        dados = {"name": "X", "bands": [{"type": "peaking"}] * 11}
        with self.assertRaises(eq.EqError):
            eq.preset_from_json(json.dumps(dados))


class TestGeracao(unittest.TestCase):
    BANDAS = (eq.EqBand("lowshelf", 100, 2.0, 0.7),
              eq.EqBand("peaking", 1000, -1.5, 1.0),
              eq.EqBand("highshelf", 8000, 1.0, 0.7))

    def test_fone_estereo_sink(self):
        texto = eq.generate_filter_chain_module("fone", self.BANDAS)
        self.assertIn("name = libpipewire-module-filter-chain", texto)
        self.assertIn("label = bq_lowshelf", texto)
        self.assertIn("label = bq_peaking", texto)
        self.assertIn("label = bq_highshelf", texto)
        self.assertIn('control = { "Freq" = 100.0 "Q" = 0.7 "Gain" = 2.0 }', texto)
        self.assertIn("audio.channels = 2", texto)
        self.assertIn("audio.position = [ FL FR ]", texto)
        self.assertIn('node.name = "opensc8_eq_fone"', texto)
        self.assertIn('node.name = "opensc8_eq_fone_out"', texto)
        self.assertIn("media.class = Audio/Sink", texto)
        self.assertIn('inputs = [ "eq_fone_band_1:In" ]', texto)
        self.assertIn('outputs = [ "eq_fone_band_3:Out" ]', texto)
        self.assertIn('{ output = "eq_fone_band_1:Out" input = "eq_fone_band_2:In" }',
                      texto)
        self.assertIn('{ output = "eq_fone_band_2:Out" input = "eq_fone_band_3:In" }',
                      texto)

    def test_mic_mono_fonte(self):
        texto = eq.generate_filter_chain_module("mic", eq.get_preset("game"))
        self.assertIn("audio.channels = 1", texto)
        self.assertIn("audio.position = [ MONO ]", texto)
        self.assertIn('node.name = "opensc8_eq_mic_in"', texto)
        self.assertIn('node.name = "opensc8_eq_mic"', texto)
        self.assertIn("media.class = Audio/Source", texto)
        self.assertNotIn("Audio/Sink", texto)

    def test_live_estereo_sink(self):
        texto = eq.generate_filter_chain_module("live", self.BANDAS)
        self.assertIn('node.name = "opensc8_eq_live"', texto)
        self.assertIn('node.name = "opensc8_eq_live_out"', texto)
        self.assertIn("media.class = Audio/Sink", texto)

    def test_alvo_desconhecido(self):
        with self.assertRaises(eq.EqError):
            eq.generate_filter_chain_module("subwoofer", self.BANDAS)

    def test_sem_banda_ligada_nao_gera(self):
        self.assertEqual(eq.generate_filter_chain_module("fone", ()), "")
        desligada = (eq.EqBand(enabled=False),)
        self.assertEqual(eq.generate_filter_chain_module("fone", desligada), "")

    def test_banda_desligada_fica_fora_da_cadeia(self):
        bandas = (eq.EqBand("peaking", 500, 2.0),
                  eq.EqBand("peaking", 2000, 2.0, enabled=False))
        texto = eq.generate_filter_chain_module("fone", bandas)
        self.assertIn('outputs = [ "eq_fone_band_1:Out" ]', texto)
        self.assertNotIn("eq_fone_band_2", texto)

    def test_mais_de_10_bandas_nao_gera(self):
        with self.assertRaises(eq.EqError):
            eq.generate_filter_chain_module("fone", [eq.EqBand()] * 11)

    def test_config_completa_ordem_fixa(self):
        texto = eq.generate_filter_chain_config(
            {"live": self.BANDAS, "mic": self.BANDAS})
        self.assertTrue(texto.startswith("# OpenSC8 Mixer - EQ"))
        self.assertIn("context.modules = [", texto)
        self.assertLess(texto.index("opensc8_eq_mic"), texto.index("opensc8_eq_live"))

    def test_config_completa_vazia(self):
        self.assertEqual(eq.generate_filter_chain_config({}), "")


class TestIntegracaoConfig(unittest.TestCase):
    def cfg_base(self):
        return copy.deepcopy(C.DEFAULT_CONFIG)

    def test_padrao_desligado(self):
        padrao = eq.default_eq_config()
        self.assertFalse(padrao["enabled"])
        self.assertTrue(all(not t["enabled"] for t in padrao["targets"].values()))
        self.assertEqual(eq.generate_modules_from_config(padrao), [])
        self.assertEqual(eq.generate_modules_from_config(None), [])

    def test_pwconf_desligado_igual_ao_sem_eq(self):
        sem_eq = self.cfg_base()
        del sem_eq["eq"]
        com_padrao = self.cfg_base()
        self.assertEqual(pwconf.generate(sem_eq), pwconf.generate(com_padrao))
        self.assertNotIn("filter-chain", pwconf.generate(com_padrao))

    def test_pwconf_ligado_cria_so_os_nos_do_alvo(self):
        cfg = self.cfg_base()
        cfg["eq"]["enabled"] = True
        cfg["eq"]["targets"]["fone"] = {
            "enabled": True, "preset": "game", "bands": []}
        texto = pwconf.generate(cfg)
        self.assertIn("libpipewire-module-filter-chain", texto)
        self.assertIn('node.name = "opensc8_eq_fone"', texto)
        self.assertNotIn('node.name = "opensc8_eq_mic"', texto)
        # fases 0/1 continuam lá
        self.assertIn('node.name = "opensc8_game"', texto)
        self.assertIn('node.description = "SC8 Stream"', texto)

    def test_bandas_da_config_tem_prioridade_sobre_preset(self):
        raw = {"enabled": True, "targets": {"mic": {
            "enabled": True, "preset": "game",
            "bands": [{"type": "peaking", "freq": 999999, "gain": 2}]}}}
        bandas = eq.enabled_bands_by_target(raw)
        self.assertEqual(len(bandas["mic"]), 1)
        # na config do app o valor fora da faixa sofre clamp, não erro
        self.assertEqual(bandas["mic"][0].freq, eq.MAX_FREQ)

    def test_apelido_de_alvo_na_config(self):
        raw = {"enabled": True, "targets": {"microfone": {
            "enabled": True, "preset": "movie", "bands": []}}}
        self.assertIn("mic", eq.enabled_bands_by_target(raw))
        duplicado = {"enabled": True, "targets": {
            "mic": {"enabled": True}, "microfone": {"enabled": True}}}
        with self.assertRaises(eq.EqError):
            eq.enabled_bands_by_target(duplicado)

    def test_config_invalida_levanta_mas_pwconf_nao_quebra(self):
        raw = {"enabled": True, "targets": {"subwoofer": {"enabled": True}}}
        with self.assertRaises(eq.EqError):
            eq.enabled_bands_by_target(raw)
        cfg = self.cfg_base()
        cfg["eq"] = raw
        texto = pwconf.generate(cfg)  # não pode derrubar as fases 0/1
        self.assertNotIn("filter-chain", texto)
        self.assertIn('node.description = "SC8 Stream"', texto)

    def test_load_completa_secao_eq_em_config_antiga(self):
        with tempfile.TemporaryDirectory() as pasta:
            caminho = os.path.join(pasta, "config.json")
            antiga = self.cfg_base()
            del antiga["eq"]
            with open(caminho, "w", encoding="utf-8") as f:
                json.dump(antiga, f)
            dir_original, path_original = C.CONFIG_DIR, C.CONFIG_PATH
            C.CONFIG_DIR, C.CONFIG_PATH = pasta, caminho
            try:
                cfg = C.load()
            finally:
                C.CONFIG_DIR, C.CONFIG_PATH = dir_original, path_original
        self.assertFalse(cfg["eq"]["enabled"])
        self.assertEqual(set(cfg["eq"]["targets"]), {"mic", "fone", "live"})


if __name__ == "__main__":
    unittest.main()
