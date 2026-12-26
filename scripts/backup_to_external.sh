#!/bin/zsh
set -u
# Portable incremental backup script (reads destination from config.local.json via Python)

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
python3 - "$REPO_DIR" << 'PY'
import json, subprocess, sys
from pathlib import Path

repo = Path(sys.argv[1])
sys.path.insert(0, str(repo))
from modules.config_loader import load_config, resolve_path

cfg = load_config()
dest = resolve_path(cfg["paths"].get("external_backup_root"))
if not dest:
    print("SKIP: external_backup_root not configured in config.local.json")
    raise SystemExit(0)
if not dest.parent.exists():
    print(f"SKIP: backup volume not mounted ({dest.parent})")
    raise SystemExit(0)
dest.mkdir(parents=True, exist_ok=True)

jobs = [
    ("zotero_storage", resolve_path(cfg["paths"].get("zotero_storage")), []),
    ("pdf_library", resolve_path(cfg["paths"].get("pdf_library_root")), ["--exclude=legacy_links", "--exclude=OfflineLibrary", "--exclude=*.command"]),
    ("daily_literature", resolve_path(cfg["paths"].get("daily_literature_dir")), ["--exclude=.venv"]),
]
outputs = resolve_path(cfg["paths"].get("offline_library_outputs"))
if outputs and (outputs / "HermesUpdate").exists():
    jobs.append(("hermes_update_assets", outputs / "HermesUpdate", ["--exclude=.cache", "--exclude=__pycache__", "--exclude=*.zip", "--exclude=*.partial", "--exclude=.lock"]))

for name, src, extra in jobs:
    if src and src.exists():
        cmd = ["rsync", "-a", *extra, f"{src}/", f"{dest / name}/"]
        rc = subprocess.run(cmd).returncode
        print(f"BACKUP {name}: rc={rc}")
PY
