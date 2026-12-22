"""Build the static site and portable game from one source revision."""
import argparse
from pathlib import Path
import re
import shutil
import subprocess
import sys
import hashlib

ROOT = Path(__file__).resolve().parents[1]

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("out", nargs="?", type=Path, default=ROOT/"dist/web")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    for path in (ROOT/"web").iterdir():
        if path.is_file():
            shutil.copyfile(path, args.out/path.name)
    # Stamp content hashes onto local CSS/JS links so cached assets never mismatch new HTML.
    index = args.out/"index.html"
    if index.exists():
        html = index.read_text(encoding="utf-8")
        for asset in ("style.css", "app.js"):
            asset_path = args.out/asset
            if asset_path.exists():
                digest = hashlib.sha256(asset_path.read_bytes()).hexdigest()[:8]
                html = re.sub(
                    rf'((?:href|src)="){re.escape(asset)}(?:\?[^"]*)?(")',
                    rf'\g<1>{asset}?v={digest}\g<2>',
                    html,
                )
        index.write_text(html, encoding="utf-8")
    archive = args.out/"payment-rush.pyz"
    subprocess.run([sys.executable, str(ROOT/"scripts/build_portable.py"), str(archive)], check=True)
    (args.out/"payment-rush.pyz.sha256").write_text(hashlib.sha256(archive.read_bytes()).hexdigest()+"  payment-rush.pyz\n")
    (args.out/".nojekyll").touch()
    print(args.out)

if __name__ == "__main__":
    main()
