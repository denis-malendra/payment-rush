"""Portable artifact and archive contracts."""
import hashlib
import json
from pathlib import Path
from payment_rush import __version__
import platform
import subprocess
import sys
import tarfile
import tempfile
import unittest
import zipfile

ROOT=Path(__file__).resolve().parents[1]
class PackagingTests(unittest.TestCase):
    def test_portable_zipapp_execution(self):
        with tempfile.TemporaryDirectory() as d:
            output=Path(d)/"game.pyz"
            subprocess.run([sys.executable,str(ROOT/"scripts/build_portable.py"),str(output)],check=True,capture_output=True)
            with zipfile.ZipFile(output) as z:
                self.assertIsNone(z.testzip())
                self.assertIn("LICENSE",z.namelist())
            r=subprocess.run([sys.executable,str(output),"--headless-demo","--seed","42"],check=True,capture_output=True,text=True)
            data=json.loads(r.stdout)
            self.assertEqual(data["version"],__version__)
            self.assertGreater(data["score"],0)

    def test_native_archive_contract(self):
        osname=platform.system()
        machine=platform.machine().lower()
        arm=machine in ("aarch64","arm64")
        if osname=="Linux": target="linux-arm64" if arm else "linux-x64"
        elif osname=="Darwin":target="macos-arm64" if arm else "macos-intel"
        elif osname=="Windows" and not arm:target="windows-x64"
        else:self.skipTest("Unsupported native archive target")
        with tempfile.TemporaryDirectory() as d:
            d=Path(d)
            binary=d/("payment-rush.exe" if osname=="Windows" else "payment-rush")
            binary.write_bytes(b"packaging fixture (not a real executable)")
            subprocess.run([sys.executable,str(ROOT/"scripts/package_release.py"),"--target",target,
                            "--binary",str(binary),"--out",str(d)],check=True,capture_output=True)
            checksum=next(d.glob("*.sha256"))
            digest,name=checksum.read_text().split()
            archive=d/name
            self.assertEqual(hashlib.sha256(archive.read_bytes()).hexdigest(),digest)
            if name.endswith(".zip"):
                with zipfile.ZipFile(archive) as z:
                    self.assertSetEqual(set(z.namelist()),{binary.name,"README.md","LICENSE"})
            else:
                with tarfile.open(archive) as t:
                    self.assertSetEqual(set(t.getnames()),{binary.name,"README.md","LICENSE"})
                    self.assertEqual(t.getmember(binary.name).mode,0o755)
