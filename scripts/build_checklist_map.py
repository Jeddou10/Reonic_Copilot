"""Generate docs/data/CHECKLIST_MAP.md and data/catalog/checklist_items.json from the example checklist.

Run again whenever the checklist changes:  uv run python scripts/build_checklist_map.py

The "likely source" column is a hand-written planning hint, not ground truth. Edit SOURCE_HINTS below.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECKLIST = ROOT / "data" / "raw" / "checklist" / "checklist.example.en.json"
OUT_MD = ROOT / "docs" / "data" / "CHECKLIST_MAP.md"
OUT_JSON = ROOT / "data" / "catalog" / "checklist_items.json"

FILLABLE = {"Radio", "Checkbox", "Freetext", "Image"}

# item id -> where the answer most likely comes from: photo, transcript, both, human, document
SOURCE_HINTS: dict[str, str] = {
    "6c27d96c-a094-4a04-a792-66b929c22029": "transcript",  # desired kWp
    "b5e75f13-f2fc-4213-8877-e749616d3f8e": "transcript",  # smart energy management
    "9e6950c6-70b7-4121-acb7-f4a348826585": "transcript",  # timeline
    "b9ff8b42-c19f-4c29-977e-0a5eaaf41984": "transcript",  # competing offer
    "3a610b58-00e9-4a9f-8250-dfde30075803": "transcript",  # other wishes
    "e38f2040-5ad2-462f-8bc6-6a44b1dc9762": "transcript",  # listed building
    "f2e029d6-2700-460b-b79b-1c1789c52e39": "transcript",  # ownership
    "bd6aa2b7-d067-4bd8-8f8b-f002d9411e13": "both",        # scaffolding possible
    "b3d365c5-3e1b-44f1-a790-d3f8cb089a81": "photo",
    "c492d8da-7a50-4054-b0ee-6a3420847abf": "both",
    "1aa2942f-cf3c-4dbc-bd41-354d75390a11": "photo",
    "faf31360-166e-49e0-b2e1-0448c2138fc5": "both",        # roof pitch
    "d9a11fbf-48f0-41ce-a06a-4ff3ad12a64b": "both",        # tile type: photo beats speech
    "8386b490-4831-4fd2-b8b1-2b2029872d15": "photo",
    "9b1143a1-f60c-4c6a-8344-c20a9f6817ee": "photo",
    "9e18fc3f-02f8-4064-bc94-9179ee9393de": "both",        # meter cabinet replacement
    "adf45a2f-3f33-4c4f-a737-c1ea25e40034": "photo",       # meter cabinet number
    "b4da743f-5a00-4b3f-b8d5-2a2760ad8a3a": "both",        # hot water supply
    "1de0a7b5-efbc-484b-8b99-b7894753754a": "both",        # solar thermal
    "4a8e978c-35ba-49ef-b311-dc0b423a03d7": "photo",
    "aeea755f-d220-41f8-9175-f22d35fbc349": "both",
    "1c1070c9-1532-4fcd-bc3c-a12f0ea383b0": "photo",
    "4de79312-09c1-4786-af04-56ff91d32a12": "transcript",  # passage dimensions, measured on site
    "7715652d-e2de-475b-9653-781ce74620f3": "photo",
    "409f7ad8-414c-4014-9461-a28450eae8d7": "photo",
    "f2efc498-c270-4a19-8943-9f390c5c98c6": "both",
    "aaa8f15f-fa0b-41ec-bb58-486e92a2e8d9": "photo",
    "5dd345d5-89fc-4db5-a60c-31599a7fdf5c": "photo",
    "a2aa5384-bca5-49f5-8528-3055955fa440": "both",        # distance to neighbours
    "ba7ef50f-a44a-41ce-8ed4-09bac0bfbce0": "both",
    "04111cdb-40ae-4417-a193-33ded8e28e7d": "human",       # date of birth: personal data, never guess
    "6e3005da-1499-4a57-91de-79d6f15719b5": "human",
    "0c08e347-ba0f-481b-875a-622e45450818": "both",        # existing PV
    "f730f804-c238-4e42-aa2e-a58745297225": "both",
    "02312763-1094-45f4-89a8-7df62a843f2e": "photo",       # meter number from meter photo
    "8d990f28-3dc4-43fc-9476-e34b06c5bb4f": "photo",
    "28e68255-1c6f-4cec-93a1-f13444060f26": "transcript",
    "56a5c6e3-8b48-4181-9015-1ba7b54b6282": "transcript",
    "95a7efc3-2acd-4307-a42a-d973f618f6bc": "both",        # property type
    "c53e0089-f574-4d16-87e6-12e4046ac946": "document",    # power of attorney
    "ddae4772-80e2-452f-b0a7-d32d8fc084e9": "document",
    "148134d0-069e-402e-8098-3799af32c279": "photo",       # photo quality check: computed from photos
    "025b3032-678d-4113-828c-ac733e37f1cf": "photo",
    "5b22bc4f-0c46-4db2-acca-80a4c1ad48a5": "transcript",  # 14a EnWG module choice
    "493519fa-c6eb-463f-bc3b-1585317f8716": "transcript",
    "f44ea8c2-194d-4f0a-acb8-e9c93513b6d4": "both",        # control box connection
    "562091a5-de37-4c4a-93a9-500f85b53a52": "both",
    "4e92c68d-178d-421d-bfe0-e730784e6feb": "photo",       # merged meter numbers
    "bbb6898c-dffd-44d9-8e06-a42e5643d9de": "both",
    "c72e7218-9c14-4299-84a9-f85a80aee8dc": "both",
    "3f99f655-a4fe-4fc8-87d0-411c9d5083c7": "transcript",
    "2541a74d-d6fb-4c29-b866-1a159bdac688": "photo",
    "05b94107-b12a-45c5-9682-a538d7f8a6e4": "photo",
    "2dd18f63-5bfd-474b-81d0-f7a8f4ebc287": "photo",
    "8725cdfd-dd2a-4a6f-8de6-a927291132ab": "photo",
}


def parts_text(item: dict) -> str:
    if item["type"] == "Image":
        return "<br>".join(
            f"`{p['id'][:8]}` {p['title']} (req={p['required']}, max={p['maxAttachments']}, {p['allowedAttachmentType']})"
            for p in item["parts"]
        )
    if item["type"] in ("Radio", "Checkbox"):
        return "<br>".join(f"`{p['id'][:8]}` {p['text']}" + (" *req*" if p.get("required") else "") for p in item["parts"])
    return ""


def main() -> None:
    checklist = json.loads(CHECKLIST.read_text(encoding="utf-8"))
    rows, items_json = [], []
    counts: dict[str, int] = {}
    for bi, block in enumerate(checklist["blocks"]):
        for si, seg in enumerate(block["segments"]):
            for ii, item in enumerate(seg["items"]):
                t = item["type"]
                counts[t] = counts.get(t, 0) + 1
                path = f"{bi}.{si}.{ii}"
                entry = {
                    "path": path,
                    "block": block["name"],
                    "segment": seg["name"],
                    "id": item["id"],
                    "type": t,
                    "title": item.get("title", ""),
                    "description": item.get("description", ""),
                    "required": item.get("required"),
                    "parts": item.get("parts", []),
                    "conditionalAction": item.get("conditionalAction"),
                    "fillable": t in FILLABLE,
                    "source_hint": SOURCE_HINTS.get(item["id"], "-" if t not in FILLABLE else "unknown"),
                }
                items_json.append(entry)
                if t in ("Title", "Description"):
                    continue
                rows.append(
                    f"| {path} | {block['name']} / {seg['name']} | {t} | `{item['id']}` | {item.get('title','')} | "
                    f"{item.get('required','')} | {entry['source_hint']} | {parts_text(item)} |"
                )
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(items_json, indent=2, ensure_ascii=False), encoding="utf-8")

    md = [
        "# Checklist map (generated)",
        "",
        "Generated by `scripts/build_checklist_map.py` from `data/raw/checklist/checklist.example.en.json`. Do not edit by hand.",
        "",
        f"Checklist type: `{checklist['type']}`. Item counts: "
        + ", ".join(f"{k} {v}" for k, v in sorted(counts.items()))
        + ".",
        "",
        "`path` is block.segment.item index. Title and Description items are omitted. Signature items are listed so the",
        "pipeline remembers to leave them empty. `source` is a planning hint: photo, transcript, both, human, document.",
        "",
        "| path | block / segment | type | id | title | required | source | parts |",
        "|---|---|---|---|---|---|---|---|",
        *rows,
        "",
    ]
    OUT_MD.parent.mkdir(parents=True, exist_ok=True)
    OUT_MD.write_text("\n".join(md), encoding="utf-8")
    print(f"wrote {OUT_MD.relative_to(ROOT)} and {OUT_JSON.relative_to(ROOT)} ({len(items_json)} items)")


if __name__ == "__main__":
    main()
