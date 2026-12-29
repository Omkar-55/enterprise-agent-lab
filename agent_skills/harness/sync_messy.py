"""Copy shared/_messy.py into every skill that uses it (a skill uses it when its scripts import _messy)."""
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT / "shared" / "_messy.py"
for scripts in sorted(ROOT.glob("skills/*/scripts")):
    if any("import _messy" in p.read_text(encoding="utf-8") for p in scripts.glob("*.py") if p.name != "_messy.py"):
        shutil.copyfile(SHARED, scripts / "_messy.py")
        print("copied to", scripts.parent.name)
