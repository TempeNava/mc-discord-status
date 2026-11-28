import importlib.util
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


if __name__ == "__main__":
    unittest.main()
