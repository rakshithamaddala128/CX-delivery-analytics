"""Checks on the generated Power BI project (powerbi/). No database or Power BI needed."""

import importlib.util
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PBI = ROOT / "powerbi"
TABLES_DIR = PBI / "CX_Delivery.SemanticModel" / "definition" / "tables"
PAGES_DIR = PBI / "CX_Delivery.Report" / "definition" / "pages"


def load_generator():
    spec = importlib.util.spec_from_file_location(
        "build_powerbi_project", ROOT / "scripts" / "build_powerbi_project.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def model_fields() -> dict[str, set[str]]:
    fields = {}
    for f in TABLES_DIR.glob("*.tmdl"):
        text = f.read_text(encoding="utf-8")
        table = re.search(r"^table (\S+)", text, re.M).group(1)
        names = set(re.findall(r"^\tcolumn (\S+)", text, re.M))
        names |= {m.strip("'") for m in re.findall(r"^\tmeasure ('[^']+'|\S+)", text, re.M)}
        fields[table] = names
    return fields


def field_refs(node, aliases):
    """Yield (table, field) for every column/measure reference in a visual.json."""
    if isinstance(node, dict):
        expr = node.get("Expression")
        if "Property" in node and isinstance(expr, dict) and "SourceRef" in expr:
            src = expr["SourceRef"]
            yield src.get("Entity") or aliases[src["Source"]], node["Property"]
        for value in node.values():
            yield from field_refs(value, aliases)
    elif isinstance(node, list):
        for value in node:
            yield from field_refs(value, aliases)


def filter_aliases(visual: dict) -> dict[str, str]:
    aliases = {}
    for flt in visual.get("filterConfig", {}).get("filters", []):
        for source in flt["filter"]["From"]:
            if "Entity" in source:
                aliases[source["Name"]] = source["Entity"]
            subquery = source.get("Expression", {}).get("Subquery")
            if subquery:
                for inner in subquery["Query"]["From"]:
                    aliases[inner["Name"]] = inner["Entity"]
    return aliases


def test_every_visual_field_exists_in_the_model():
    fields = model_fields()
    visuals = list(PAGES_DIR.rglob("visual.json"))
    assert len(visuals) >= 20
    missing = []
    for path in visuals:
        visual = json.loads(path.read_text(encoding="utf-8"))
        for table, name in field_refs(visual, filter_aliases(visual)):
            if name not in fields.get(table, set()):
                missing.append((path.parent.name, table, name))
    assert missing == []


def test_model_has_all_measures_and_relationships():
    gen = load_generator()
    fields = model_fields()
    assert {m[0] for m in gen.MEASURES} <= fields["fact_orders"]
    assert len(gen.MEASURES) == 12
    rels = (PBI / "CX_Delivery.SemanticModel" / "definition" / "relationships.tmdl").read_text(
        encoding="utf-8")
    assert rels.count("relationship ") == 4


def test_data_folder_is_a_placeholder_not_a_local_path():
    text = (PBI / "CX_Delivery.SemanticModel" / "definition" / "expressions.tmdl").read_text(
        encoding="utf-8")
    assert "CHANGE-ME" in text
    assert "Users" not in text


def test_pages_registered_and_folder_names_valid():
    pages = json.loads((PAGES_DIR / "pages.json").read_text(encoding="utf-8"))
    on_disk = {p.name for p in PAGES_DIR.iterdir() if p.is_dir()}
    assert set(pages["pageOrder"]) == on_disk
    # Desktop silently skips page folders with other characters.
    assert all(re.fullmatch(r"[A-Za-z0-9_-]+", name) for name in on_disk)


def test_visual_names_unique_and_match_folders():
    names = []
    for path in PAGES_DIR.rglob("visual.json"):
        visual = json.loads(path.read_text(encoding="utf-8"))
        assert visual["name"] == path.parent.name
        names.append(visual["name"])
    assert len(names) == len(set(names))


def test_generator_is_deterministic():
    """Rebuilding the pages gives exactly the committed visual names (stable ids)."""
    gen = load_generator()
    built = {v["name"] for page in gen.build_pages() for v in page.visuals}
    committed = {p.parent.name for p in PAGES_DIR.rglob("visual.json")}
    assert built == committed
