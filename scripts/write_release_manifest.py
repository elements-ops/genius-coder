"""写出 GeniusCoder 的更新清单和 sha256。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from genius_coder.updates import release_version, write_release_manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="写出 GeniusCoder 的更新清单和 sha256")
    parser.add_argument("--dist", default="dist")
    parser.add_argument("--version", required=True)
    parser.add_argument("--url", default="")
    parser.add_argument("--installer-url", default="")
    parser.add_argument("--notes", default="")
    args = parser.parse_args()
    manifest = write_release_manifest(
        Path(args.dist),
        version=release_version(args.version),
        url=args.url,
        installer_url=args.installer_url,
        notes=args.notes,
    )
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
