"""Bundle a native executable plus docs, and write its checksum."""
import argparse
import hashlib
from pathlib import Path
import tarfile
import zipfile
import sys
import platform

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from payment_rush import __version__

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--target",required=True,choices=["windows-x64","linux-x64","linux-arm64","macos-intel","macos-arm64"])
    parser.add_argument("--binary",required=True,type=Path)
    parser.add_argument("--out",type=Path,default=ROOT/"release-assets")
    args=parser.parse_args()
    binary=args.binary.resolve()
    if not binary.is_file(): parser.error("native executable not found")
    expected_platform={"windows":"Windows","linux":"Linux","macos":"Darwin"}[args.target.split("-")[0]]
    expected_arch="arm64" if args.target.endswith("arm64") else "x64"
    machine=platform.machine().lower()
    arch="arm64" if machine in ("arm64","aarch64") else "x64" if machine in ("x86_64","amd64") else machine
    if platform.system()!=expected_platform or arch!=expected_arch:
        parser.error(f"Cannot build {args.target} on {platform.system()}/{machine}")
    args.out.mkdir(parents=True,exist_ok=True)
    name=f"payment-rush-v{__version__}-{args.target}"
    files=[(binary,binary.name),(ROOT/"README.md","README.md"),(ROOT/"LICENSE","LICENSE")]
    if args.target.startswith("windows"):
        path=args.out/(name+".zip")
        with zipfile.ZipFile(path,"w",zipfile.ZIP_DEFLATED) as z:
            for src,dst in files:z.write(src,dst)
    else:
        path=args.out/(name+".tar.gz")
        with tarfile.open(path,"w:gz") as t:
            for src,dst in files:
                info=t.gettarinfo(str(src),arcname=dst)
                info.uid=info.gid=0;info.uname=info.gname=""
                info.mode=0o755 if src==binary else 0o644
                with src.open("rb") as f:t.addfile(info,f)
    digest=hashlib.sha256(path.read_bytes()).hexdigest()
    Path(str(path)+".sha256").write_text(f"{digest}  {path.name}\n",encoding="ascii")
    print(path)

if __name__=="__main__":main()
