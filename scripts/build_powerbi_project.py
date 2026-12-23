"""Generate the Power BI project (PBIP) for the CX delivery dashboard.

Writes the semantic model (TMDL) and the report pages/visuals (PBIR JSON) into
powerbi/. The report shell files (.pbip, definition.pbir, version.json,
report.json, base theme) were created once with Microsoft's
powerbi-report-authoring CLI `scaffold` command and are left untouched here.

Run:  python scripts/build_powerbi_project.py
Then open powerbi/CX_Delivery.pbip in Power BI Desktop, set the DataFolder
parameter to your data/powerbi folder, and refresh (see POWERBI_GUIDE.md).
"""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "powerbi"
MODEL = OUT / "CX_Delivery.SemanticModel"
REPORT = OUT / "CX_Delivery.Report"

# Placeholder: the real path is set once in Power BI Desktop (Transform data ->
# Edit parameters). Keeps the local Windows path out of the public repo.
DATA_FOLDER_PLACEHOLDER = "C:\\CHANGE-ME\\cx-delivery-analytics\\data\\powerbi\\"

TAB = "\t"

# --------------------------------------------------------------------------
# Semantic model (TMDL)
# --------------------------------------------------------------------------

# (column, tmdl dataType, M type, extra properties)
TABLES: dict[str, dict] = {
    "fact_orders": {
        "description": "One row per delivered order (96,470). Grain: order.",
        "columns": [
            ("order_id", "string", "type text", {"isHidden": True}),
            ("purchase_date", "dateTime", "type date", {"isHidden": True, "fmt": "yyyy-mm-dd"}),
            ("customer_state", "string", "type text", {"isHidden": True}),
            ("seller_id", "string", "type text", {"isHidden": True}),
            ("category", "string", "type text", {"isHidden": True}),
            ("is_on_time", "int64", "Int64.Type", {}),
            ("is_late", "int64", "Int64.Type", {}),
            ("delivery_days", "double", "type number", {"fmt": "0.00"}),
            ("promised_days", "int64", "Int64.Type", {}),
            ("estimate_error_days", "int64", "Int64.Type", {}),
            ("days_late", "int64", "Int64.Type", {}),
            ("days_late_bin", "string", "type text", {"sortBy": "days_late_bin_order"}),
            ("days_late_bin_order", "int64", "Int64.Type", {"isHidden": True, "none": True}),
            ("review_score", "int64", "Int64.Type", {}),
            ("is_low_rating", "int64", "Int64.Type", {}),
            ("has_review", "int64", "Int64.Type", {}),
            ("n_items", "int64", "Int64.Type", {}),
            ("is_multi_seller", "int64", "Int64.Type", {}),
            ("items_value", "double", "type number", {"fmt": "#,##0.00"}),
            ("freight_value", "double", "type number", {"fmt": "#,##0.00"}),
            ("distance_km", "double", "type number", {"fmt": "#,##0.0"}),
            ("distance_band", "string", "type text", {"sortBy": "distance_band_order"}),
            ("distance_band_order", "int64", "Int64.Type", {"isHidden": True, "none": True}),
            ("route", "string", "type text", {}),
            ("main_cause", "string", "type text", {}),
            ("seller_delay_days", "double", "type number", {"fmt": "0.00"}),
            ("carrier_overrun_days", "double", "type number", {"fmt": "0.00"}),
        ],
    },
    "dim_date": {
        "description": "Calendar, one row per day from the first to the last purchase date.",
        "dataCategory": "Time",
        "columns": [
            ("date", "dateTime", "type date", {"isKey": True, "fmt": "yyyy-mm-dd", "none": True}),
            ("year", "int64", "Int64.Type", {"none": True, "fmt": "0"}),
            ("quarter", "int64", "Int64.Type", {"none": True}),
            ("month_number", "int64", "Int64.Type", {"isHidden": True, "none": True}),
            ("month_name", "string", "type text", {"sortBy": "month_number"}),
            ("year_month", "string", "type text", {}),
            ("month_start", "dateTime", "type date", {"fmt": "mmm yyyy", "none": True}),
            ("day_of_week", "int64", "Int64.Type", {"isHidden": True, "none": True}),
            ("day_name", "string", "type text", {"sortBy": "day_of_week"}),
            ("is_weekend", "int64", "Int64.Type", {"none": True}),
        ],
    },
    "dim_customer_state": {
        "description": "Brazilian customer states (27) with region and map coordinates.",
        "columns": [
            ("customer_state", "string", "type text", {"isKey": True}),
            ("state_name", "string", "type text", {"dataCategory": "StateOrProvince"}),
            ("map_location", "string", "type text", {"dataCategory": "Place"}),
            ("region", "string", "type text", {}),
            ("latitude", "double", "type number", {"dataCategory": "Latitude", "none": True}),
            ("longitude", "double", "type number", {"dataCategory": "Longitude", "none": True}),
            ("is_often_late_state", "int64", "Int64.Type", {"none": True}),
        ],
    },
    "dim_seller": {
        "description": "Sellers with their late-rate decile (sellers with 30+ orders).",
        "columns": [
            ("seller_id", "string", "type text", {"isKey": True}),
            ("seller_city", "string", "type text", {}),
            ("seller_state", "string", "type text", {}),
            ("seller_zip_prefix", "string", "type text", {}),
            ("late_decile", "int64", "Int64.Type", {"none": True}),
            ("seller_segment", "string", "type text", {}),
        ],
    },
    "dim_category": {
        "description": "Product categories (English name, Portuguese name, product count).",
        "columns": [
            ("category", "string", "type text", {"isKey": True}),
            ("category_pt", "string", "type text", {}),
            ("products", "int64", "Int64.Type", {}),
        ],
    },
}

# (name, DAX, format string, display folder, description)
MEASURES = [
    ("Delivered Orders", "COUNTROWS ( fact_orders )", "#,##0", "Volume",
     "Delivered orders in the current filter."),
    ("Late Orders", "SUM ( fact_orders[is_late] )", "#,##0", "Volume",
     "Orders delivered after the promised date."),
    ("On-Time Rate", "DIVIDE ( SUM ( fact_orders[is_on_time] ), [Delivered Orders] )", "0.00%",
     "Delivery", "Share of delivered orders that arrived on or before the promised date."),
    ("Late Rate", "DIVIDE ( [Late Orders], [Delivered Orders] )", "0.00%", "Delivery",
     "Share of delivered orders that arrived late."),
    ("Avg Delivery Days", "AVERAGE ( fact_orders[delivery_days] )", "0.00", "Delivery",
     "Average days from purchase to delivery."),
    ("Reviewed Orders", "SUM ( fact_orders[has_review] )", "#,##0", "Volume",
     "Delivered orders that have a review score."),
    ("Avg Review Score", "AVERAGE ( fact_orders[review_score] )", "0.00", "Satisfaction",
     "Average review score, 1 to 5 stars. Orders without a review are ignored."),
    ("Low-Rating Rate", "DIVIDE ( SUM ( fact_orders[is_low_rating] ), [Reviewed Orders] )",
     "0.00%", "Satisfaction", "Share of reviewed orders scored 1 or 2 stars."),
    ("Early 7+ Days Rate",
     "DIVIDE (\n\tCALCULATE ( [Delivered Orders], fact_orders[estimate_error_days] > 7 ),\n"
     "\t[Delivered Orders]\n)", "0.00%", "Delivery",
     "Share of orders that arrived more than 7 days before the promised date."),
    ("On-Time Rate MoM (pts)",
     "VAR CurrentRate = [On-Time Rate]\n"
     "VAR PreviousRate = CALCULATE ( [On-Time Rate], DATEADD ( dim_date[date], -1, MONTH ) )\n"
     "RETURN\n\tIF ( NOT ISBLANK ( PreviousRate ), ( CurrentRate - PreviousRate ) * 100 )",
     "+0.00;-0.00;0.00", "Delivery",
     "Change in on-time rate versus the previous month, in percentage points."),
    ("Share of Late Orders",
     "DIVIDE ( [Late Orders], CALCULATE ( [Late Orders], ALLSELECTED () ) )", "0.00%",
     "Root cause", "This row's late orders as a share of all late orders currently selected."),
    ("Logistics-Caused %",
     "VAR WithCause = CALCULATE ( [Delivered Orders], NOT ISBLANK ( fact_orders[main_cause] ) )\n"
     "VAR Logistics = CALCULATE ( [Delivered Orders],\n"
     "\tfact_orders[main_cause] = \"Logistics (carrier too slow)\" )\n"
     "RETURN\n\tDIVIDE ( Logistics, WithCause )", "0.00%", "Root cause",
     "Share of late orders (with a valid split) whose delay was mainly the carrier's."),
]

RELATIONSHIPS = [
    ("fact_orders", "purchase_date", "dim_date", "date"),
    ("fact_orders", "customer_state", "dim_customer_state", "customer_state"),
    ("fact_orders", "seller_id", "dim_seller", "seller_id"),
    ("fact_orders", "category", "dim_category", "category"),
]


def q(name: str) -> str:
    """Quote a TMDL object name when it needs it."""
    if name.replace("_", "").isalnum() and not name[0].isdigit():
        return name
    return "'" + name.replace("'", "''") + "'"


def m_query(table: str, columns: list) -> list[str]:
    """Power Query (M) that loads one CSV; indented under `source =`."""
    types = [f'{TAB * 3}{{"{c}", {mtype}}},' for c, _, mtype, _ in columns]
    types[-1] = types[-1].rstrip(",")
    body = [
        "let",
        f'{TAB}Source = Csv.Document(File.Contents(DataFolder & "{table}.csv"), '
        '[Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),',
        f"{TAB}Promoted = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),",
        f"{TAB}// Empty CSV cells become real blanks (null), not empty text.",
        f'{TAB}Blanks = Table.ReplaceValue(Promoted, "", null, Replacer.ReplaceValue, '
        "Table.ColumnNames(Promoted)),",
        f"{TAB}// en-US culture: '12.56' always reads as twelve point five six.",
        f"{TAB}Typed = Table.TransformColumnTypes(",
        f"{TAB * 2}Blanks,",
        f"{TAB * 2}{{",
        *types,
        f"{TAB * 2}}},",
        f'{TAB * 2}"en-US"',
        f"{TAB})",
        "in",
        f"{TAB}Typed",
    ]
    return [TAB * 4 + line for line in body]


def table_tmdl(name: str, spec: dict) -> str:
    out = [f"/// {spec['description']}", f"table {q(name)}"]
    if "dataCategory" in spec:
        out.append(f"{TAB}dataCategory: {spec['dataCategory']}")
    out.append("")
    if name == "fact_orders":
        for m_name, dax, fmt, folder, desc in MEASURES:
            out.append(f"{TAB}/// {desc}")
            if "\n" in dax:
                out.append(f"{TAB}measure {q(m_name)} =")
                out += [TAB * 3 + line for line in dax.split("\n")]
                out.append("")  # as in Microsoft's TMDL example
            else:
                out.append(f"{TAB}measure {q(m_name)} = {dax}")
            out.append(f"{TAB * 2}formatString: {fmt}")
            out.append(f"{TAB * 2}displayFolder: {folder}")
            out.append("")
    for col, dtype, _, props in spec["columns"]:
        out.append(f"{TAB}column {q(col)}")
        out.append(f"{TAB * 2}dataType: {dtype}")
        if props.get("isKey"):
            out.append(f"{TAB * 2}isKey")
        if props.get("isHidden"):
            out.append(f"{TAB * 2}isHidden")
        if "fmt" in props:
            out.append(f"{TAB * 2}formatString: {props['fmt']}")
        if "dataCategory" in props:
            out.append(f"{TAB * 2}dataCategory: {props['dataCategory']}")
        if props.get("none") or dtype == "string" or dtype == "dateTime":
            out.append(f"{TAB * 2}summarizeBy: none")
        elif dtype in ("int64", "double"):
            out.append(f"{TAB * 2}summarizeBy: sum")
        out.append(f"{TAB * 2}sourceColumn: {col}")
        if "sortBy" in props:
            out.append(f"{TAB * 2}sortByColumn: {q(props['sortBy'])}")
        out.append("")
    out.append(f"{TAB}partition {q(name)} = m")
    out.append(f"{TAB * 2}mode: import")
    out.append(f"{TAB * 2}source =")
    out += m_query(name, spec["columns"])
    out.append("")
    return "\n".join(out)


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # UTF-8 without BOM, LF line endings (as Power BI writes them).
    path.write_bytes(text.encode("utf-8"))


def write_json(path: Path, obj: dict) -> None:
    write(path, json.dumps(obj, indent=2, ensure_ascii=False) + "\n")


def build_model() -> None:
    definition = MODEL / "definition"
    if definition.exists():
        shutil.rmtree(definition)
    write_json(MODEL / "definition.pbism", {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/semanticModel/"
                   "definitionProperties/1.0.0/schema.json",
        "version": "4.2",
        "settings": {},
    })
    write(definition / "database.tmdl", f"database CX_Delivery\n{TAB}compatibilityLevel: 1567\n")
    model = [
        "model Model",
        f"{TAB}culture: en-US",
        f"{TAB}defaultPowerBIDataSourceVersion: powerBI_V3",
        "",
    ]
    model += [f"ref table {q(t)}" for t in TABLES]
    write(definition / "model.tmdl", "\n".join(model) + "\n")
    write(
        definition / "expressions.tmdl",
        "/// Folder holding the five CSVs from src/07_export_powerbi.py, ending with a backslash.\n"
        f'expression DataFolder = "{DATA_FOLDER_PLACEHOLDER}" '
        'meta [IsParameterQuery = true, Type = "Text", IsParameterQueryRequired = true]\n',
    )
    for name, spec in TABLES.items():
        write(definition / "tables" / f"{name}.tmdl", table_tmdl(name, spec))
    rels = []
    for frm, fcol, to, tcol in RELATIONSHIPS:
        rels += [
            f"relationship {q(frm + '_' + fcol + '_to_' + to)}",
            f"{TAB}fromColumn: {q(frm)}.{q(fcol)}",
            f"{TAB}toColumn: {q(to)}.{q(tcol)}",
            "",
        ]
    write(definition / "relationships.tmdl", "\n".join(rels))


def stable_id(*parts: str) -> str:
    """Deterministic 20-hex-char name, so re-running gives identical files."""
    return hashlib.sha1("|".join(parts).encode()).hexdigest()[:20]


# --------------------------------------------------------------------------
# Report (PBIR JSON)
# --------------------------------------------------------------------------

SCHEMA = "https://developer.microsoft.com/json-schemas/fabric"
VISUAL_SCHEMA = f"{SCHEMA}/item/report/definition/visualContainer/2.9.0/schema.json"
PAGE_SCHEMA = f"{SCHEMA}/item/report/definition/page/2.1.0/schema.json"

BLUE = "#257DE0"     # main series colour (dataviz palette slot 1)
ORANGE = "#F47230"   # accent for "late" (slot 2)
TEXT = "#191919"
TEXT_2 = "#666666"
FACT = "fact_orders"


def lit(value: str) -> dict:
    return {"expr": {"Literal": {"Value": value}}}


def text_lit(s: str) -> dict:
    return lit("'" + s.replace("'", "''") + "'")


def color(hex_: str) -> dict:
    return {"solid": {"color": text_lit(hex_)}}


def col(table: str, column: str) -> dict:
    return {"Column": {"Expression": {"SourceRef": {"Entity": table}}, "Property": column}}


def measure(name: str) -> dict:
    return {"Measure": {"Expression": {"SourceRef": {"Entity": FACT}}, "Property": name}}


def proj(field: dict, active: bool = False) -> dict:
    kind = "Column" if "Column" in field else "Measure"
    inner = field[kind]
    table = inner["Expression"]["SourceRef"]["Entity"]
    out = {
        "field": field,
        "queryRef": f"{table}.{inner['Property']}",
        "nativeQueryRef": inner["Property"],
    }
    if active:
        out["active"] = True
    return out


def roles(**role_fields: list) -> dict:
    state = {}
    for role, fields in role_fields.items():
        state[role] = {"projections": [proj(f, active=(i == 0 and "Column" in f and role in
                                                         ("Category", "Rows")))
                                       for i, f in enumerate(fields)]}
    return state


def rename(state: dict, role: str, names: list[str]) -> dict:
    """Short column headers (projection displayName), in projection order."""
    for projection, name in zip(state[role]["projections"], names, strict=True):
        projection["displayName"] = name
    return state


def sort_by(field: dict, direction: str = "Descending") -> dict:
    return {"sort": [{"field": field, "direction": direction}], "isDefaultSort": True}


def vco_title(title: str) -> dict:
    return {
        "title": [{"properties": {
            "show": lit("true"),
            "text": text_lit(title),
            "fontColor": color(TEXT),
            "fontSize": lit("12D"),
        }}],
        "subTitle": [{"properties": {"show": lit("false")}}],
    }


def axis_objects(bar_colour: str, labels: bool, label_fmt_pct: bool = False) -> dict:
    objects = {
        "dataPoint": [{"properties": {"defaultColor": color(bar_colour)}}],
        "valueAxis": [{"properties": {"show": lit("true"), "gridlineStyle": text_lit("dotted")}}],
        "categoryAxis": [{"properties": {"show": lit("true")}}],
    }
    if labels:
        objects["labels"] = [{"properties": {
            "show": lit("true"), "color": color(TEXT_2),
            "labelDisplayUnits": lit("1D"),  # exact values, not 1.4K
        }}]
    return objects


# ---- filters -------------------------------------------------------------

def _where_col(alias: str, column: str) -> dict:
    return {"Column": {"Expression": {"SourceRef": {"Source": alias}}, "Property": column}}


def filter_in(table: str, column: str, values: list[str], fid: str) -> dict:
    return {
        "name": fid,
        "field": col(table, column),
        "type": "Categorical",
        "filter": {
            "Version": 2,
            "From": [{"Name": "t", "Entity": table, "Type": 0}],
            "Where": [{"Condition": {"In": {
                "Expressions": [_where_col("t", column)],
                "Values": [[{"Literal": {"Value": v}}] for v in values],
            }}}],
        },
        "howCreated": "User",
    }


def filter_not_blank(table: str, column: str, fid: str) -> dict:
    return {
        "name": fid,
        "field": col(table, column),
        "type": "Categorical",
        "filter": {
            "Version": 2,
            "From": [{"Name": "t", "Entity": table, "Type": 0}],
            "Where": [{"Condition": {"Not": {"Expression": {"In": {
                "Expressions": [_where_col("t", column)],
                "Values": [[{"Literal": {"Value": "null"}}]],
            }}}}}],
        },
        "howCreated": "User",
    }


def filter_top_n(table: str, column: str, by_sum_of: str, n: int, fid: str) -> dict:
    return {
        "name": fid,
        "field": col(table, column),
        "type": "TopN",
        "filter": {
            "Version": 2,
            "From": [
                {
                    "Name": "subquery",
                    "Expression": {"Subquery": {"Query": {
                        "Version": 2,
                        "From": [{"Name": "f", "Entity": table, "Type": 0}],
                        "Select": [{"Column": {
                            "Expression": {"SourceRef": {"Source": "f"}}, "Property": column},
                            "Name": "field"}],
                        "OrderBy": [{"Direction": 2, "Expression": {"Aggregation": {
                            "Expression": {"Column": {
                                "Expression": {"SourceRef": {"Source": "f"}},
                                "Property": by_sum_of}},
                            "Function": 0}}}],
                        "Top": n,
                    }}},
                    "Type": 2,
                },
                {"Name": "t", "Entity": table, "Type": 0},
            ],
            "Where": [{"Condition": {"In": {
                "Expressions": [_where_col("t", column)],
                "Table": {"SourceRef": {"Source": "subquery"}},
            }}}],
        },
        "howCreated": "User",
    }


# ---- visuals -------------------------------------------------------------

class Page:
    def __init__(self, name: str, display: str):
        self.name, self.display = name, display
        self.visuals: list[dict] = []

    def add(self, key: str, x: int, y: int, w: int, h: int, visual: dict,
            filters: list[dict] | None = None) -> None:
        vid = stable_id(self.name, key)
        z = len(self.visuals) * 1000
        container = {
            "$schema": VISUAL_SCHEMA,
            "name": vid,
            "position": {"x": x, "y": y, "z": z, "height": h, "width": w, "tabOrder": z},
            "visual": visual,
        }
        if filters:
            container["filterConfig"] = {"filters": filters}
        self.visuals.append(container)


def textbox(lines: list[tuple[str, int, bool, str]]) -> dict:
    """lines: (text, font px, bold, colour)."""
    paragraphs = [{
        "textRuns": [{"value": t, "textStyle": {
            "fontFamily": "Segoe UI Semibold" if bold else "Segoe UI",
            "fontSize": f"{size}px",
            "color": c,
        }}],
        "horizontalTextAlignment": "left",
    } for t, size, bold, c in lines]
    return {
        "visualType": "textbox",
        "objects": {"general": [{"properties": {"paragraphs": paragraphs}}]},
        "visualContainerObjects": {
            "background": [{"properties": {"show": lit("false")}}],
            "border": [{"properties": {"show": lit("false")}}],
        },
    }


def dropdown_slicer(table: str, column: str, header: str) -> dict:
    return {
        "visualType": "slicer",
        "query": {"queryState": roles(Values=[col(table, column)])},
        "objects": {
            "data": [{"properties": {"mode": text_lit("Dropdown")}}],
            "header": [{"properties": {"show": lit("true"), "text": text_lit(header)}}],
        },
    }


def chart(vtype: str, category: dict, y: list[dict], title: str, colour: str,
          labels: bool = False, tooltips: list[dict] | None = None,
          sort: dict | None = None) -> dict:
    state = roles(Category=[category], Y=y)
    if tooltips:
        state["Tooltips"] = roles(Tooltips=tooltips)["Tooltips"]
    query: dict = {"queryState": state}
    if sort:
        query["sortDefinition"] = sort
    return {
        "visualType": vtype,
        "query": query,
        "objects": axis_objects(colour, labels),
        "visualContainerObjects": vco_title(title),
    }


def card(measures: list[str], title: str | None = None) -> dict:
    v = {
        "visualType": "cardVisual",
        "query": {"queryState": roles(Data=[measure(m) for m in measures])},
        # exact values (96,470 rather than 96K); 1 = no display units
        "objects": {"value": [{"properties": {"labelDisplayUnits": lit("1D")},
                               "selector": {"id": "default"}}]},
    }
    if title:
        v["visualContainerObjects"] = vco_title(title)
    return v


def header(page: Page, title: str, subtitle: str) -> None:
    page.add("title", 24, 12, 820, 72, textbox([
        (title, 22, True, TEXT),
        (subtitle, 12, False, TEXT_2),
    ]))
    page.add("slicer_year", 868, 8, 180, 80, dropdown_slicer("dim_date", "year", "Year"))
    page.add("slicer_region", 1064, 8, 192, 80,
             dropdown_slicer("dim_customer_state", "region", "Customer region"))


def build_pages() -> list[Page]:
    years_2017_on = lambda key: filter_in("dim_date", "year", ["2017L", "2018L"],  # noqa: E731
                                          stable_id("f", key))
    month = col("dim_date", "month_start")

    # Page 1 -- overview ------------------------------------------------
    p1 = Page("overview", "1. Overview")
    header(p1, "Are we keeping our delivery promise?",
           "93% of orders arrive on time, and late orders are rated about 2 stars lower.")
    p1.add("kpis", 24, 100, 1232, 104, card([
        "Delivered Orders", "On-Time Rate", "Avg Delivery Days",
        "Avg Review Score", "Low-Rating Rate", "Early 7+ Days Rate"]))
    p1.add("ontime_month", 24, 216, 600, 236, chart(
        "lineChart", month, [measure("On-Time Rate")],
        "On-time rate by month (dips in Nov 2017 and Feb-Mar 2018)", BLUE,
        tooltips=[measure("On-Time Rate MoM (pts)"), measure("Delivered Orders")],
        sort=sort_by(month, "Ascending")), [years_2017_on("ontime_month")])
    p1.add("review_month", 24, 464, 600, 240, chart(
        "lineChart", month, [measure("Avg Review Score")],
        "Average review score by month (falls in the same months)", BLUE,
        tooltips=[measure("Reviewed Orders")],
        sort=sort_by(month, "Ascending")), [years_2017_on("review_month")])
    p1.add("score_by_late", 648, 216, 608, 332, chart(
        "clusteredColumnChart", col(FACT, "days_late_bin"), [measure("Avg Review Score")],
        "Review score by days late (stars, 1-5)", ORANGE, labels=True,
        tooltips=[measure("Reviewed Orders")],
        sort=sort_by(col(FACT, "days_late_bin"), "Ascending")))
    p1.add("note", 648, 560, 608, 144, textbox([
        ("What this shows", 14, True, TEXT),
        ("Late orders average 2.27 stars against 4.29 for on-time orders, and 36.7% of "
         "1-star reviews follow a late delivery. The worst months for delivery are also "
         "the worst-rated.", 12, False, TEXT_2),
    ]))

    # Page 2 -- where ---------------------------------------------------
    p2 = Page("where", "2. Where")
    header(p2, "Where are deliveries late?",
           "Click a state's bar to filter the page. Expand a state in the table to "
           "see its sellers.")
    # A ranked bar chart rather than an Azure Maps visual: Azure Maps needs a work or school
    # Power BI sign-in, so it would be blank for most people opening this file.
    p2.add("state_bar", 24, 100, 600, 604, chart(
        "clusteredBarChart", col("dim_customer_state", "customer_state"), [measure("Late Rate")],
        "Late rate by customer state (worst first; hover for order counts)", ORANGE,
        labels=True,
        tooltips=[measure("Late Orders"), measure("Delivered Orders")],
        sort=sort_by(measure("Late Rate"))))
    p2.add("state_matrix", 648, 100, 608, 276, {
        "visualType": "pivotTable",
        "query": {
            "queryState": {
                **rename(roles(Rows=[col("dim_customer_state", "state_name"),
                                     col("dim_seller", "seller_id")]),
                         "Rows", ["State", "Seller"]),
                **rename(roles(Values=[measure("Delivered Orders"), measure("Late Orders"),
                                       measure("On-Time Rate"), measure("Avg Review Score")]),
                         "Values", ["Orders", "Late", "On time", "Avg stars"]),
            },
            "sortDefinition": sort_by(measure("Late Orders")),
        },
        "objects": {"columnHeaders": [{"properties": {
            "columnAdjustment": text_lit("growToFit"),
            "autoSizeColumnWidth": lit("true")}}]},
        "visualContainerObjects": vco_title("States ranked by late orders (expand for sellers)"),
    })
    p2.add("region_bar", 648, 388, 608, 244, chart(
        "clusteredBarChart", col("dim_customer_state", "region"), [measure("On-Time Rate")],
        "On-time rate by region", BLUE, labels=True,
        tooltips=[measure("Delivered Orders")],
        sort=sort_by(measure("On-Time Rate"), "Ascending")))
    p2.add("note", 648, 644, 608, 60, textbox([
        ("Rio de Janeiro is the 2nd-biggest market but only 87.89% on time. Northeast "
         "states are late most often.", 12, False, TEXT_2),
    ]))

    # Page 3 -- why -----------------------------------------------------
    p3 = Page("why", "3. Why")
    header(p3, "Why are deliveries late?",
           "Most late orders are a carrier problem, concentrated on long routes and on "
           "Sao Paulo to Rio.")
    p3.add("logistics_card", 24, 100, 400, 104,
           card(["Logistics-Caused %"], "Late orders mainly caused by the carrier"))
    p3.add("cause_bar", 24, 216, 400, 192, chart(
        "clusteredBarChart", col(FACT, "main_cause"), [measure("Late Orders")],
        "Late orders by main cause", ORANGE, labels=True,
        sort=sort_by(measure("Late Orders"))),
        [filter_not_blank(FACT, "main_cause", stable_id("f", "cause"))])
    p3.add("distance_col", 448, 100, 384, 308, chart(
        "clusteredColumnChart", col(FACT, "distance_band"), [measure("Late Rate")],
        "Late rate by delivery distance", ORANGE, labels=True,
        tooltips=[measure("Delivered Orders")],
        sort=sort_by(col(FACT, "distance_band"), "Ascending")),
        [filter_not_blank(FACT, "distance_band", stable_id("f", "distance"))])
    p3.add("routes_bar", 856, 100, 400, 352, chart(
        "clusteredBarChart", col(FACT, "route"), [measure("Late Orders")],
        "Top 10 routes by late orders (seller state -> customer state)", ORANGE,
        labels=True, tooltips=[measure("Late Rate"), measure("Delivered Orders")],
        sort=sort_by(measure("Late Orders"))),
        [filter_top_n(FACT, "route", "is_late", 10, stable_id("f", "routes"))])
    p3.add("segments", 24, 424, 808, 280, {
        "visualType": "tableEx",
        "query": {
            "queryState": rename(roles(Values=[
                col("dim_seller", "seller_segment"), measure("Delivered Orders"),
                measure("Late Orders"), measure("Late Rate"),
                measure("Share of Late Orders")]),
                "Values", ["Seller segment", "Orders", "Late orders", "Late rate",
                           "Share of all late orders"]),
            "sortDefinition": sort_by(measure("Late Rate")),
        },
        "objects": {"columnHeaders": [{"properties": {
            "columnAdjustment": text_lit("growToFit"),
            "autoSizeColumnWidth": lit("true")}}]},
        "visualContainerObjects": vco_title("Seller segments: the worst 10% of sellers"),
    })
    p3.add("note", 856, 468, 400, 236, textbox([
        ("What to do", 14, True, TEXT),
        ("1. Seller SLA: bring the worst-decile sellers up to the median late rate.",
         12, False, TEXT_2),
        ("2. Review the Sao Paulo to Rio carrier against comparable routes.", 12, False,
         TEXT_2),
        ("3. Add 3 days to promises in often-late states.", 12, False, TEXT_2),
        ("4. Set promises per route instead of one national rule.", 12, False, TEXT_2),
        ("Combined projection: on-time rate +1.7 points (93.2% to 94.9%). See "
         "reports/recommendations.md.", 12, False, TEXT_2),
    ]))
    return [p1, p2, p3]


SHELL_FILES = [
    "CX_Delivery.pbip",
    "CX_Delivery.Report/.platform",
    "CX_Delivery.Report/definition.pbir",
    "CX_Delivery.Report/definition/version.json",
    "CX_Delivery.Report/definition/report.json",
    "CX_Delivery.Report/StaticResources/SharedResources/BaseThemes/Fluent2-CY26SU10.json",
]


def check_shell() -> None:
    """The shell was made once with `powerbi-report-author scaffold`; never rewritten here."""
    missing = [f for f in SHELL_FILES if not (OUT / f).exists()]
    if missing:
        raise SystemExit(f"Missing scaffolded shell files: {missing}")


def build_report() -> None:
    check_shell()
    definition = REPORT / "definition"
    pages_dir = definition / "pages"
    if pages_dir.exists():
        shutil.rmtree(pages_dir)
    pages = build_pages()
    write_json(pages_dir / "pages.json", {
        "$schema": f"{SCHEMA}/item/report/definition/pagesMetadata/1.1.0/schema.json",
        "pageOrder": [p.name for p in pages],
        "activePageName": pages[0].name,
    })
    for p in pages:
        write_json(pages_dir / p.name / "page.json", {
            "$schema": PAGE_SCHEMA,
            "name": p.name,
            "displayName": p.display,
            "displayOption": "FitToPage",
            "height": 720,
            "width": 1280,
        })
        for v in p.visuals:
            write_json(pages_dir / p.name / "visuals" / v["name"] / "visual.json", v)


if __name__ == "__main__":
    build_model()
    build_report()
    print(f"Wrote {MODEL.relative_to(ROOT)} and {REPORT.relative_to(ROOT)}")
