import importlib.util
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("mc", Path(__file__).with_name("mc-discord.py"))
mc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mc)

P = "[12:00:00] [Server thread/INFO] [minecraft/DedicatedServer]: "
DONE = P + 'Done (95.123s)! For help, type "help"'


class HandleLine(unittest.TestCase):
    def run_lines(self, *lines):
        state = {"message_id": None, "players": []}
        with patch.object(mc, "save_server_state"), patch.object(mc, "send_or_edit_embed") as send:
            for line in lines:
                mc.handle_line(line, "s", state, "main", "crash")
        return state, [c.args[3] for c in send.call_args_list]

    def test_early_done_and_chat_ignored(self):
        _, sent = self.run_lines(
            P + "Done (12 ms)",
            P + "<Bob> hi",
            P + '<Bob> x]: Done (1s)! For help, type "help"',
        )
        self.assertEqual(sent, [])

    def test_normal_run(self):
        state, sent = self.run_lines(
            P + "Starting minecraft server version 1.20.1",
            DONE,
            P + "Bob joined the game",
            P + "java.lang.Exception: harmless mod noise",
            P + "Stopping server",
            "s.service: Failed with result 'exit-code'.",
        )
        self.assertEqual(sent, ["starting", "open", "open", "closing"])
        self.assertEqual(state["players"], [])

    def test_modernfix_waits_for_load_report(self):
        boot = [
            "[10:11:40] [Server thread/WARN] [mixin/]: previously written by org.embeddedt.modernfix.common.X",
            P + "Starting minecraft server version 1.20.1",
            DONE,
        ]
        self.assertEqual(self.run_lines(*boot)[1], ["starting"])
        report = "[10:13:30] [Server thread/WARN] [ModernFix/]: Dedicated server took 281.997 seconds to load"
        self.assertEqual(self.run_lines(*boot, report)[1], ["starting", "open"])

    def test_starting_as_soon_as_service_starts(self):
        _, sent = self.run_lines(
            P + "Stopping server",
            "Starting s.service - Minecraft...",
            "Started s.service - Minecraft.",
        )
        self.assertEqual(sent, ["closing", "starting"])

    def test_estimate_uses_last_load_time(self):
        with patch.object(mc.time, "time", side_effect=[1000, 1300]):
            state, _ = self.run_lines("Starting s.service - Minecraft...", DONE)
        self.assertEqual(state["load_seconds"], 300)
        state["started_at"] = 5000
        with patch.object(mc.urllib.request, "urlopen") as urlopen:
            urlopen.return_value.__enter__.return_value.read.return_value = b'{"id": "1"}'
            with patch.object(mc, "save_server_state"):
                mc.send_or_edit_embed("https://x", "s", state, "starting")
        self.assertIn(b"<t:5300:R>", urlopen.call_args.args[0].data)

    def test_modernfix_waits_for_load_report(self):
        boot = [
            "[10:11:40] [Server thread/WARN] [mixin/]: previously written by org.embeddedt.modernfix.common.X",
            P + "Starting minecraft server version 1.20.1",
            DONE,
        ]
        self.assertEqual(self.run_lines(*boot)[1], ["starting"])
        report = "[10:13:30] [Server thread/WARN] [ModernFix/]: Dedicated server took 281.997 seconds to load"
        self.assertEqual(self.run_lines(*boot, report)[1], ["starting", "open"])

    def test_starting_as_soon_as_service_starts(self):
        _, sent = self.run_lines(
            P + "Stopping server",
            "Starting s.service - Minecraft...",
            "Started s.service - Minecraft.",
        )
        self.assertEqual(sent, ["closing", "starting"])

    def test_estimate_uses_last_load_time(self):
        with patch.object(mc.time, "time", side_effect=[1000, 1300]):
            state, _ = self.run_lines("Starting s.service - Minecraft...", DONE)
        self.assertEqual(state["load_seconds"], 300)
        state["started_at"] = 5000
        with patch.object(mc.urllib.request, "urlopen") as urlopen:
            urlopen.return_value.__enter__.return_value.read.return_value = b'{"id": "1"}'
            with patch.object(mc, "save_server_state"):
                mc.send_or_edit_embed("https://x", "s", state, "starting")
        self.assertIn(b"<t:5300:R>", urlopen.call_args.args[0].data)

    def test_crash_alerts_once(self):
        _, sent = self.run_lines(
            DONE,
            P + "Encountered an unexpected exception",
            P + "Stopping server",
            "s.service: Failed with result 'exit-code'.",
        )
        self.assertEqual(sent, ["open", "crashed", "crashed"])

    def test_crash_while_loading_after_stop(self):
        _, sent = self.run_lines(
            P + "Stopping server",
            "Started s.service - Minecraft.",
            "s.service: Failed with result 'exit-code'.",
        )
        self.assertEqual(sent, ["closing", "starting", "crashed", "crashed"])


class Details(unittest.TestCase):
    def test_all_details(self):
        outputs = {
            "list-timers": '[{"next": 2000000000000000}]',
            "forge": "Dim x: Mean TPS: 1.0 Overall: Mean tick time: 31.500 ms. Mean TPS: 20.000",
            "chunky": "[Chunky] Task running for minecraft:overworld. Processed: 13894 chunks (2.46%), "
                      "ETA: 11:18:00, Rate: 13.5 cps, Current: 144, -100",
        }
        fake = lambda *cmd: next(v for k, v in outputs.items() if k in cmd)
        with patch.object(mc, "run", fake), patch.object(mc, "last_backup", return_value=(100, 3 * 1024 ** 3)):
            text = mc.server_details("s", "http://map")
        for part in ("<t:2000000000:R>", "<t:100:R> (3.0 GB)", "20.000 (31.500 ms",
                     "`minecraft:overworld`: 2.46%, 11:18:00", "http://map"):
            self.assertIn(part, text)

    def test_failures_are_left_out(self):
        with patch.object(mc, "run", return_value=None), patch.object(mc, "last_backup", return_value=None):
            text = mc.server_details("s")
        for part in ("restart", "backup", "TPS", "Pre-generating", "map"):
            self.assertNotIn(part, text)

    def test_newest_backup(self):
        with tempfile.TemporaryDirectory() as home, patch.object(mc.Path, "home", return_value=Path(home)):
            self.assertIsNone(mc.last_backup("s"))
            folder = Path(home, "s", "backups")
            folder.mkdir(parents=True)
            for name, size, mtime in (("old", 5, 100), ("new", 7, 200)):
                (folder / name).write_bytes(b"x" * size)
                os.utime(folder / name, (mtime, mtime))
            self.assertEqual(mc.last_backup("s"), (200, 7))


if __name__ == "__main__":
    unittest.main()

