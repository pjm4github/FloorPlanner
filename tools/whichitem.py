#!/usr/bin/env python3
"""Decode a plan-item reference: given a saved plan and a token, say which item
it is and -- crucially -- the SESSION LABEL to type into Edit > Find item.

WHY THIS EXISTS. A plan carries two numbers per item and they behave oppositely
across saves (see `floorplanner/labels.py` and `docs/handoff/README.md`):

  * the raw document id  (lowercase `f172`, `w7`) is RENUMBERED BY GEOMETRY at
    every save -- `design/canonical.py` sorts by position and re-mints the ids,
    so `f172` names a DIFFERENT item after an edit. It is the worst handle to
    quote, yet the one that reads most naturally out of the JSON.
  * the SESSION LABEL    (uppercase `F172`, the red callout, the Find dialog,
    the properties "Id" row) is minted once and persisted across save/open
    (0316): it is the stable handle.

So a reference like "f172" quoted from one save has to be decoded against THAT
save to recover the stable label. This tool does that, and also resolves a
label, a name substring, or -- forward-compatibly -- a stable key field if one
is ever added (`ref`/`guid`/`uuid`), so the same command works after that lands.

    python tools/whichitem.py PLAN.json f172        # decode one token
    python tools/whichitem.py PLAN.json F172 "lamp"  # several tokens
    python tools/whichitem.py PLAN.json --list        # every item, as a census
    python tools/whichitem.py PLAN.json f172 --json    # machine-readable

It reads the file only; it does not open the app, change the plan, or need Qt.
The session label it prints is exactly what `labels.adopt` would mint on load:
the record's `uid` if it has one, else the raw id in the session's spelling.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys

# raw-id shape (`f172`, `rf1`); the label is this uppercased, per labels.adopt.
_ID_RE = re.compile(r"^([A-Za-z]+)(\d+)$")
# a stable-key field, if the model ever grows one. Checked in this order.
_KEY_FIELDS = ("ref", "guid", "uuid", "key")

# (list key in the doc, type name, raw-id prefix). Openings are nested in walls.
_SECTIONS = (
    ("vertices", "vertex", "V"),
    ("walls", "wall", "W"),
    ("rooms", "room", "R"),
    ("furnishings", "furnishing", "F"),
    ("roofs", "roof", "RF"),
    ("cameras", "camera", "C"),
)


def _label(rec: dict) -> str:
    """The session label a load would show: `uid` if present, else the raw id
    uppercased (the session's spelling of a well-formed id)."""
    uid = rec.get("uid")
    if uid:
        return str(uid)
    rid = str(rec.get("id", ""))
    m = _ID_RE.match(rid)
    return (m.group(1).upper() + m.group(2)) if m else rid


def _key(rec: dict):
    for f in _KEY_FIELDS:
        if rec.get(f):
            return f, str(rec[f])
    return None, None


def _snap(doc: dict) -> dict:
    """The canonical body, whether the file is a bare snapshot or the saved
    `design_document` wrapper."""
    return doc["design"] if isinstance(doc.get("design"), dict) else doc


def _centroid(pts):
    pts = [p for p in pts if p]
    if not pts:
        return None
    return (round(sum(x for x, _ in pts) / len(pts), 1),
            round(sum(y for _, y in pts) / len(pts), 1))


def _vertex_xy(rec: dict):
    for a, b in (("x", "y"), ("cx", "cy")):
        if a in rec and b in rec:
            return (round(float(rec[a]), 1), round(float(rec[b]), 1))
    p = rec.get("at") or rec.get("pos")
    if isinstance(p, (list, tuple)) and len(p) >= 2:
        return (round(float(p[0]), 1), round(float(p[1]), 1))
    return None


def _records(snap: dict):
    """Every item as a flat dict with the fields this tool reports. Scans the
    top-level lists and, belt-and-braces, the same lists nested under levels."""
    vmap = {}
    containers = [snap] + [lv for lv in snap.get("levels", []) if isinstance(lv, dict)]

    # vertices first, so walls/rooms can resolve their endpoints
    for c in containers:
        for vd in c.get("vertices", []) or []:
            if isinstance(vd, dict) and vd.get("id") is not None:
                vmap[str(vd["id"])] = _vertex_xy(vd)

    out, seen = [], set()
    for c in containers:
        for key, typ, _prefix in _SECTIONS:
            for rec in c.get(key, []) or []:
                if not isinstance(rec, dict):
                    continue
                rid = str(rec.get("id", ""))
                dedup = (typ, rid)
                if rid and dedup in seen:
                    continue
                seen.add(dedup)
                loc = _location(typ, rec, vmap)
                kf, kv = _key(rec)
                row = {
                    "type": typ,
                    "id": rid,
                    "label": _label(rec),
                    "uid": rec.get("uid"),
                    "name": rec.get("name") or "",
                    "kind": rec.get("kind") or rec.get("type") or "",
                    "level": rec.get("level") or c.get("id") or "",
                    "location": loc,
                    "key_field": kf,
                    "key": kv,
                }
                out.append(row)
                # openings live inside their wall
                if typ == "wall":
                    for od in rec.get("openings", []) or []:
                        if not isinstance(od, dict):
                            continue
                        orid = str(od.get("id", ""))
                        okf, okv = _key(od)
                        out.append({
                            "type": "opening", "id": orid, "label": _label(od),
                            "uid": od.get("uid"),
                            "name": od.get("name") or "",
                            "kind": od.get("kind") or "",
                            "level": rec.get("level") or "",
                            "location": f"on {_label(rec)}",
                            "key_field": okf, "key": okv,
                        })
    return out


def _location(typ, rec, vmap):
    if typ == "vertex":
        return _vertex_xy(rec)
    if typ == "furnishing":
        p = rec.get("pos")
        if isinstance(p, (list, tuple)) and len(p) >= 2:
            return (round(float(p[0]), 1), round(float(p[1]), 1))
    if typ == "camera":
        return _vertex_xy(rec)
    if typ == "wall":
        a, b = vmap.get(str(rec.get("v1"))), vmap.get(str(rec.get("v2")))
        if a and b:
            return f"{a} -> {b}"
    if typ == "room":
        pts = [vmap.get(str(e.get("v"))) for e in rec.get("outline", [])
               if isinstance(e, dict)]
        return _centroid(pts)
    if typ == "roof":
        r = rec.get("ridge")
        if isinstance(r, (list, tuple)) and len(r) == 2:
            return f"ridge {tuple(r[0])} -> {tuple(r[1])}"
    return None


def _removals(snap: dict):
    """0394 Phase C: the removal audit log -- items that have LEFT the plan,
    each by the stable label it carried. This is what makes a reference that no
    longer resolves among the live items still answerable: it was removed."""
    out = []
    for e in snap.get("removals", []) or []:
        if isinstance(e, dict) and e.get("label"):
            out.append(e)
    return out


def _removal_matches(entry, token):
    t = token.strip().lower()
    return str(entry.get("label", "")).lower() == t or (
        entry.get("kind") and t in str(entry["kind"]).lower())


def _fmt_removal(e):
    pos = e.get("pos")
    loc = f"  @ {tuple(pos)}" if pos else ""
    lvl = f"  [{e['level']}]" if e.get("level") else ""
    return (f'  REMOVED: {str(e.get("label", "?")):<8} {str(e.get("kind", "?")):<10}'
            f'{lvl}{loc}  (cause: {e.get("cause", "?")}) -- no longer on the plan')


def _matches(row, token):
    t = token.strip().lower()
    for field in ("id", "label", "uid", "key"):
        v = row.get(field)
        if v and str(v).lower() == t:
            return True
    # substring over the human-facing text. `name` is what Find matches; `kind`
    # is added here because a furnishing has only a kind (no user name yet), and
    # a decode tool should still answer "which items are lamps".
    return any(row[f] and t in str(row[f]).lower() for f in ("name", "kind"))


def _fmt(row):
    loc = row["location"]
    loc = f"  @ {loc}" if loc is not None else ""
    name = f'  "{row["name"]}"' if row["name"] else ""
    key = f'  [{row["key_field"]}={row["key"]}]' if row["key"] else ""
    uid = "" if row["uid"] else "  (no uid stored -- label == raw id this save)"
    return (f'  FIND: {row["label"]:<8} {row["type"]:<10} raw id {row["id"]:<8}'
            f' {row["kind"]}{name} [{row["level"]}]{loc}{key}{uid}')


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("plan", help="a saved plan .json")
    ap.add_argument("tokens", nargs="*",
                    help="raw id (f172), session label (F172), a name substring,"
                         " or a stable key")
    ap.add_argument("--list", action="store_true", help="every item (a census)")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    args = ap.parse_args()

    path = pathlib.Path(args.plan)
    if not path.is_file():
        print(f"whichitem: no such file: {path}", file=sys.stderr)
        return 2
    snap = _snap(json.loads(path.read_text(encoding="utf-8")))
    rows = _records(snap)
    removed = _removals(snap)

    if args.list or not args.tokens:
        rows.sort(key=lambda r: (r["type"], r["label"]))
        if args.json:
            print(json.dumps({"items": rows, "removals": removed},
                             indent=2, ensure_ascii=False))
        else:
            print(f"{len(rows)} item(s) in {path.name}:")
            for r in rows:
                print(_fmt(r))
            if removed:
                print(f"\n{len(removed)} removed item(s) (the removal log):")
                for e in removed:
                    print(_fmt_removal(e))
        return 0

    rc, result = 0, {}
    for tok in args.tokens:
        hits = [r for r in rows if _matches(r, tok)]
        gone = [e for e in removed if _removal_matches(e, tok)]
        result[tok] = {"items": hits, "removals": gone}
        if not args.json:
            if not hits and not gone:
                print(f"{tok!r}: no item matches (not a raw id, label, key or "
                      f"name in this plan, and not in the removal log)")
                rc = 1
            else:
                if hits:
                    print(f"{tok!r} -> {len(hits)} live match(es):")
                    for r in hits:
                        print(_fmt(r))
                if gone:
                    print(f"{tok!r} -> {len(gone)} removal-log match(es):")
                    for e in gone:
                        print(_fmt_removal(e))
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    return rc


if __name__ == "__main__":
    sys.exit(main())
