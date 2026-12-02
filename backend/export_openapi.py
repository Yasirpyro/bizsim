import json
from pathlib import Path

from backend.app.main import app


def main() -> None:
    output = Path(__file__).resolve().parents[1] / "shared" / "openapi.json"
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(app.openapi(), indent=2) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
