"""Python zipapp: no installed packages, only Python 3.10+."""
import argparse
from pathlib import Path
import zipfile

ROOT=Path(__file__).resolve().parents[1]
def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("out",nargs="?",type=Path,default=ROOT/"dist/payment-rush.pyz")
    args=parser.parse_args()
    args.out.parent.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(args.out,"w",zipfile.ZIP_DEFLATED) as z:
        z.writestr("__main__.py","from payment_rush.__main__ import main\nraise SystemExit(main())\n")
        for p in sorted((ROOT/"payment_rush").glob("*.py")):
            z.write(p,p.relative_to(ROOT))
        z.write(ROOT/"LICENSE","LICENSE")
    print(args.out)
if __name__=="__main__":main()
