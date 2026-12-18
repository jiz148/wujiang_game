"""Exercise the Windows launchers without opening a browser or a real tunnel."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(sys.platform == "win32", "requires Windows PowerShell")
class WindowsLauncherTests(unittest.TestCase):
    def monitor(self, *, timeout=60, browser=True, tunnel=True):
        # The first public response is an HTML error page, not game health.
        script = r"""
        $ErrorActionPreference = 'Stop'
        $global:attempts = 0
        function Invoke-RestMethod($Uri) {
            [Console]::WriteLine("CHECK $Uri")
            if ($Uri -like 'https://*') {
                $global:attempts++
                if ($global:attempts -eq 1) { return '<html>Cloudflare</html>' }
            }
            return @{service='wujiang'; status='ok'}
        }
        function Start-Process($FilePath) { [Console]::WriteLine("OPEN $FilePath") }
        function Set-Clipboard($Value) { [Console]::WriteLine("COPY $Value") }
        function Start-Sleep {
            if ($global:attempts -gt 1) { throw 'unexpected polling loop' }
        }
        """
        script += f"""
        & ./scripts/windows_server_ready.ps1 -LocalUrl 'http://127.0.0.1:8123/' `
            -ShareUrl 'https://friends.invalid/' -QuickTunnel ${tunnel} -OpenBrowser ${browser} `
            -PublicTimeoutSeconds {timeout}
        """
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script],
            cwd=ROOT, capture_output=True, timeout=12,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return [line for line in result.stdout.decode(errors="replace").splitlines()
                if line.startswith(("CHECK ", "OPEN ", "COPY "))]

    def test_local_play_precedes_public_checks_and_copy_waits_for_game(self):
        self.assertEqual(self.monitor(), [
            "CHECK http://127.0.0.1:8123/api/health/live",
            "OPEN http://127.0.0.1:8123/",
            "CHECK https://friends.invalid/api/health/live",
            "CHECK https://friends.invalid/api/health/live",
            "COPY https://friends.invalid/",
        ])

    def test_public_timeout_keeps_local_play_without_copying(self):
        self.assertEqual(self.monitor(timeout=0), [
            "CHECK http://127.0.0.1:8123/api/health/live",
            "OPEN http://127.0.0.1:8123/",
            "CHECK https://friends.invalid/api/health/live",
        ])

    def test_explicit_address_still_opens_without_tunnel_probe(self):
        self.assertEqual(self.monitor(tunnel=False), [
            "CHECK http://127.0.0.1:8123/api/health/live",
            "OPEN https://friends.invalid/",
            "COPY https://friends.invalid/",
        ])

    def test_no_browser_keeps_tunnel_check_and_copy(self):
        self.assertEqual(self.monitor(browser=False), [
            "CHECK http://127.0.0.1:8123/api/health/live",
            "CHECK https://friends.invalid/api/health/live",
            "CHECK https://friends.invalid/api/health/live",
            "COPY https://friends.invalid/",
        ])

    def test_batch_propagates_server_exit_code_without_prompt(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "scripts").mkdir()
            shutil.copy(ROOT / "start_windows_server.bat", folder)
            shutil.copy(ROOT / "scripts/start_windows_server.ps1", folder / "scripts")
            (folder / "run.py").write_text("raise SystemExit(23)\n", encoding="ascii")
            result = subprocess.run(
                ["cmd.exe", "/d", "/c", "start_windows_server.bat", "-NoPrompt", "-NoBrowser",
                 "-LanOnly", "-BindHost", "127.0.0.1", "-Port", "0", "-AIScoring", "legacy",
                 "-PythonExe", sys.executable],
                cwd=folder, stdin=subprocess.DEVNULL, capture_output=True, timeout=30,
            )
            self.assertEqual(result.returncode, 23, (result.stdout, result.stderr))
