"""Entry point. For now it only checks the setup."""

from pathlib import Path

import yaml

from database.db import connect

ROOT = Path(__file__).parent


def main() -> None:
    rules = yaml.safe_load((ROOT / "governance/policies/rules.yaml").read_text(encoding="utf-8"))
    connect().close()
    print("AutoTube setup OK")
    print("Primary model:", rules["models"]["primary"])


if __name__ == "__main__":
    main()
