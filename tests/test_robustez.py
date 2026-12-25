#!/usr/bin/env python3
# Testes unitários sem hardware: config malformada, escape da config do
# PipeWire e CLI (--help / opção desconhecida sem importar GTK).
# SPDX-License-Identifier: GPL-3.0-or-later
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from opensc8_mixer import config as C, pwconf  # noqa: E402


class TestLoadMalformado(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.old = (C.CONFIG_DIR, C.CONFIG_PATH)
        C.CONFIG_DIR = self.td.name
        C.CONFIG_PATH = os.path.join(self.td.name, "config.json")

    def tearDown(self):
        C.CONFIG_DIR, C.CONFIG_PATH = self.old
        self.td.cleanup()

    def load_raw(self, raw):
        with open(C.CONFIG_PATH, "w", encoding="utf-8") as f:
            f.write(raw)
        return C.load()

    def test_raiz_nao_dict(self):
        self.assertEqual(len(self.load_raw("[1, 2]")["channels"]), 6)

    def test_channels_tipo_errado(self):
        self.assertEqual(len(self.load_raw('{"channels": "oops"}')["channels"]), 6)

    def test_canal_sem_id_descartado_e_embutidos_voltam(self):
        cfg = self.load_raw('{"channels": [{"name": "sem id"}]}')
        self.assertEqual({c["id"] for c in cfg["channels"]}, set(C.BUILTIN_IDS))


class TestEscapePwconf(unittest.TestCase):
    def test_quebra_de_linha_nao_injeta(self):
        cfg = C.copy.deepcopy(C.DEFAULT_CONFIG)
        cfg["channels"][0]["name"] = "Game\n} evil {"
        out = pwconf.generate(cfg)
        self.assertNotIn("\n} evil {", out)
        self.assertIn("Game\\n} evil {", out)


class TestCli(unittest.TestCase):
    def run_cli(self, *args):
        root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
        return subprocess.run([sys.executable, "-m", "opensc8_mixer", *args],
                              capture_output=True, text=True, cwd=root)

    def test_help(self):
        r = self.run_cli("--help")
        self.assertEqual(r.returncode, 0)
        self.assertIn("--play", r.stdout)

    def test_opcao_desconhecida(self):
        r = self.run_cli("--inexistente")
        self.assertEqual(r.returncode, 2)
        self.assertIn("desconhecida", r.stderr)


if __name__ == "__main__":
    unittest.main()


class TestRegrasPadrao(unittest.TestCase):
    def canal(self, binary):
        cfg = C.copy.deepcopy(C.DEFAULT_CONFIG)
        return C.channel_for_app(cfg, {"application.process.binary": binary})

    def test_discord_exe_e_chat(self):
        self.assertEqual(self.canal("discord.exe"), "chat")
        self.assertEqual(self.canal("Discord"), "chat")
        self.assertEqual(self.canal("vesktop.exe"), "chat")
        self.assertEqual(self.canal("webcord.exe"), "chat")

    def test_jogo_exe_continua_game(self):
        self.assertEqual(self.canal("jogo.exe"), "game")
        self.assertEqual(self.canal("steam"), "game")


class TestVariantesDiscord(unittest.TestCase):
    def canal(self, binary):
        cfg = C.copy.deepcopy(C.DEFAULT_CONFIG)
        return C.channel_for_app(cfg, {"application.process.binary": binary})

    def test_oficiais(self):
        for nome in ("Discord", "DiscordPTB.exe", "DiscordCanary.exe",
                     "DiscordDevelopment.exe", "discord-ptb"):
            self.assertEqual(self.canal(nome), "chat", nome)

    def test_phoenix_oficial(self):
        for nome in ("discord-phoenix", "discord-phoenix.exe",
                     "Discord Phoenix"):
            self.assertEqual(self.canal(nome), "chat", nome)
        # "phoenix" sozinho é genérico demais: não captura outros apps
        self.assertNotEqual(self.canal("phoenix-wright.exe"), "chat")

    def test_alternativos(self):
        for nome in ("vesktop", "webcord", "legcord", "armcord", "dorion",
                     "goofcord", "equibop", "abaddon", "dissent", "ripcord"):
            self.assertEqual(self.canal(nome), "chat", nome)
            self.assertEqual(self.canal(nome + ".exe"), "chat", nome)


class TestMigracaoConfig(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.old = (C.CONFIG_DIR, C.CONFIG_PATH)
        C.CONFIG_DIR = self.td.name
        C.CONFIG_PATH = os.path.join(self.td.name, "config.json")

    def tearDown(self):
        C.CONFIG_DIR, C.CONFIG_PATH = self.old
        self.td.cleanup()

    def load_obj(self, obj):
        with open(C.CONFIG_PATH, "w", encoding="utf-8") as f:
            C.json.dump(obj, f)
        return C.load()

    def test_config_antiga_ganha_regras_no_topo_com_backup(self):
        cfg = self.load_obj({"version": 1, "rules": [
            {"match": ".exe", "channel": "game"},
            {"match": "discord", "channel": "chat"},
            {"match": "meuapp", "channel": "musica"},
        ]})
        self.assertEqual(cfg["version"], C.CONFIG_VERSION)
        self.assertEqual(
            C.channel_for_app(cfg, {"application.process.binary": "discord.exe"}),
            "chat")
        self.assertEqual(
            C.channel_for_app(cfg, {"application.process.binary": "legcord"}),
            "chat")
        # regra personalizada preservada
        self.assertIn({"match": "meuapp", "channel": "musica"}, cfg["rules"])
        self.assertTrue(os.path.exists(C.CONFIG_PATH + ".bak-v1"))
        # salvo em disco e idempotente
        de_novo = C.load()
        self.assertEqual(de_novo["rules"], cfg["rules"])

    def test_config_sem_versao_migra(self):
        cfg = self.load_obj({"rules": [{"match": ".exe", "channel": "game"}]})
        self.assertEqual(cfg["version"], C.CONFIG_VERSION)
        self.assertEqual(cfg["rules"][0], {"match": "discord", "channel": "chat"})

    def test_regra_do_usuario_vence(self):
        cfg = self.load_obj({"version": 1, "rules": [
            {"match": "discord", "channel": "game"},
            {"match": ".exe", "channel": "game"},
        ]})
        self.assertEqual(
            C.channel_for_app(cfg, {"application.process.binary": "discord.exe"}),
            "game")
        # as demais variantes entram normalmente
        self.assertEqual(
            C.channel_for_app(cfg, {"application.process.binary": "vesktop"}),
            "chat")

    def test_config_v2_ganha_phoenix_com_backup_v2(self):
        cfg = self.load_obj({"version": 2, "rules": [
            {"match": "discord", "channel": "chat"},
            {"match": ".exe", "channel": "game"},
        ]})
        self.assertEqual(cfg["version"], 3)
        self.assertEqual(
            C.channel_for_app(cfg, {"application.name": "Discord Phoenix"}),
            "chat")
        self.assertTrue(os.path.exists(C.CONFIG_PATH + ".bak-v2"))

    def test_ja_migrada_nao_muda_nem_gera_backup(self):
        regras = [{"match": ".exe", "channel": "game"}]
        cfg = self.load_obj({"version": C.CONFIG_VERSION, "rules": regras})
        self.assertEqual(cfg["rules"], regras)
        self.assertFalse(os.path.exists(C.CONFIG_PATH + ".bak-v1"))
