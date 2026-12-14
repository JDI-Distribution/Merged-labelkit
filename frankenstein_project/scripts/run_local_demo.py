"""Run the existing local profile with isolated, persistent demo files."""

import argparse
import json
import os
from pathlib import Path
import shutil
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=9000)
    args = parser.parse_args()
    base = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(base))
    from labelkit.app_config import is_catalyst_runtime

    if is_catalyst_runtime():
        parser.error("The local demo cannot run inside Catalyst.")
    root = base / ".local" / "workdrive-demo"
    root.mkdir(parents=True, exist_ok=True)
    config = json.loads((base / "labelkit_config.json").read_text(encoding="utf-8"))
    profile = config["profiles"]["local"]
    for env, filename in [
        ("MPL_PRODUCT_MASTER_FILE", "mpl_product_master.json"),
        ("MPL_DIRECTORY_FILE", "mpl_directory.json"),
    ]:
        target = root / filename
        if not target.exists():
            shutil.copyfile(base / "data" / filename, target)
        os.environ[env] = str(target)
    os.environ["AUDIT_LOG_FILE"] = str(root / "audit.json")
    profile.update(
        mpl_product_master_store="file",
        mpl_directory_store="file",
        audit_log_store="file",
        mpl_drafts_store="file",
        mpl_drafts_file=str(root / "drafts.json"),
        workdrive_mode="local_test",
        workdrive_transfer_root=str(root / "pending"),
        workdrive_local_root=str(root / "files"),
    )
    config.update(active_profile="local", profiles={"local": profile})
    path = root / "config.json"
    path.write_text(json.dumps(config, indent=2), encoding="utf-8")
    os.environ.update(LABELKIT_CONFIG_FILE=str(path), LABELKIT_PROFILE="local")
    print(f"Local demo: http://127.0.0.1:{args.port}/#operations; files: {root}", flush=True)
    import uvicorn

    uvicorn.run("server:app", host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
