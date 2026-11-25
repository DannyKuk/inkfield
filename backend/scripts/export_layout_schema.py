"""Write docs/layout.schema.json from the layout model.

cd backend && uv run python -m scripts.export_layout_schema
"""

from pathlib import Path

from app.layout import layout_schema_text

SCHEMA_PATH = Path(__file__).resolve().parents[2] / "docs" / "layout.schema.json"


def main() -> None:
    SCHEMA_PATH.write_text(layout_schema_text())
    print(f"wrote {SCHEMA_PATH}")


if __name__ == "__main__":
    main()
