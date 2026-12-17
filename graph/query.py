"""Ask the knowledge graph where a concept is taught, applied and required.

    python -m graph.query "inferential statistics"
    python -m graph.query "time series" --track applied --dept ECON
    python -m graph.query "regression" --evidence
    python -m graph.query --course KAN-CEADO1004U
    python -m graph.query --list
    python -m graph.query "time series" --catalogue <id>   # another catalogue
    python -m graph.query --catalogues                      # list catalogue ids

A query for a concept also covers its narrower concepts, e.g.
"inferential statistics" includes hypothesis testing, estimation and
confidence intervals. It then lists courses that use the concept
indirectly, through concepts that build on it (e.g. regression and time
series build on inferential statistics); --direct turns that off.
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

import networkx as nx

REPO_ROOT = Path(__file__).resolve().parent.parent
CATALOGUE_DIR = REPO_ROOT / "data" / "catalogues"
DEFAULT_CATALOGUE = "msc-in-economics-and-finance-2026-2027"


def catalogue_ids() -> list[str]:
    return sorted(p.parent.name for p in CATALOGUE_DIR.glob("*/graph.json"))


def graph_file(catalogue: str | None) -> Path:
    ids = catalogue_ids()
    cid = catalogue or (DEFAULT_CATALOGUE if DEFAULT_CATALOGUE in ids else (ids[-1] if ids else ""))
    path = CATALOGUE_DIR / cid / "graph.json"
    if not cid or not path.exists():
        raise SystemExit(f"No graph for catalogue {cid!r}. Known: {', '.join(ids) or 'none'}. "
                         "Run `python -m graph.build_graph` first.")
    return path
ROLES = ("TEACHES", "APPLIES", "REQUIRES")
ROLE_TEXT = {
    "TEACHES": "teaches",
    "APPLIES": "applies",
    "REQUIRES": "requires",
}


def load_graph(path: Path) -> nx.MultiDiGraph:
    data = json.loads(path.read_text(encoding="utf-8"))
    try:  # networkx >= 3.4 takes `edges`; older versions always use "links"
        return nx.node_link_graph(data, directed=True, multigraph=True, edges="links")
    except TypeError:
        return nx.node_link_graph(data, directed=True, multigraph=True)


def concept_nodes(g):
    return {n: d for n, d in g.nodes(data=True) if d["kind"] == "Concept"}


def resolve_concept(g, query: str) -> str | None:
    """Find a concept by id, label or alias; fall back to fuzzy matching."""
    q = query.strip().lower()
    concepts = concept_nodes(g)
    names: dict[str, str] = {}
    for n, d in concepts.items():
        names[n.split(":", 1)[1].replace("_", " ")] = n
        names[d["label"].lower()] = n
        for a in d.get("aliases", []):
            if not a.startswith("re:"):
                names[a.lower()] = n
    if q in names:
        return names[q]
    if q.rstrip("s") in names:
        return names[q.rstrip("s")]
    close = difflib.get_close_matches(q, list(names), n=1, cutoff=0.75)
    if close:
        return names[close[0]]
    contains = [k for k in names if q in k]
    return names[min(contains, key=len)] if contains else None


def narrower(g, concept: str) -> list[str]:
    """The concept plus every concept below it (via BROADER edges)."""
    out, stack = [concept], [concept]
    while stack:
        node = stack.pop()
        for child, _, d in g.in_edges(node, data=True):
            if d["type"] == "BROADER" and child not in out:
                out.append(child)
                stack.append(child)
    return out


def builds_on_it(g, scope: list[str], hops: int = 2) -> dict[str, str]:
    """Concepts that build on any concept in scope (up to `hops` steps), with
    their narrower concepts. Returns concept -> the scope concept it leads back to."""
    found: dict[str, str] = {}
    frontier = {c: c for c in scope}
    for _ in range(hops):
        nxt = {}
        for node, origin in frontier.items():
            for user, _, d in g.in_edges(node, data=True):
                if d["type"] == "BUILDS_ON" and user not in scope and user not in found:
                    for c in narrower(g, user):
                        if c not in scope and c not in found:
                            found[c] = origin
                            nxt[c] = origin
        frontier = nxt
    return found


def course_ok(d: dict, track: str | None, dept: str | None) -> bool:
    # courses outside both tracks (e.g. bachelor prerequisites) belong to every track
    if track and d.get("track") and track.lower() not in d["track"].lower():
        return False
    if dept and dept.upper() not in [x.upper() for x in d.get("departments", [])]:
        return False
    return True


def where_used(g, concept: str, track=None, dept=None) -> dict[str, dict]:
    """Course -> {roles: {role: [concepts]}, evidence: [...]} for the concept and narrower ones."""
    result: dict[str, dict] = {}
    for c in narrower(g, concept):
        for course, _, d in g.in_edges(c, data=True):
            if d["type"] not in ROLES:
                continue
            cd = g.nodes[course]
            if not course_ok(cd, track, dept):
                continue
            entry = result.setdefault(course, {"roles": defaultdict(set), "evidence": []})
            entry["roles"][d["type"]].add(g.nodes[c]["label"])
            entry["evidence"].extend((d["type"], e) for e in d.get("evidence", []))
    return result


def print_where_used(g, concept: str, track=None, dept=None, evidence=False, indirect=True) -> None:
    scope = narrower(g, concept)
    label = g.nodes[concept]["label"]
    print(f"\n{label}")
    if len(scope) > 1:
        print("  includes: " + ", ".join(g.nodes[c]["label"] for c in scope[1:]))
    filters = [f for f in (track and f"track={track}", dept and f"department={dept}") if f]
    if filters:
        print("  filter: " + ", ".join(filters))

    result = where_used(g, concept, track, dept)
    if not result:
        print("\n  No courses found.")
        return

    by_stage = defaultdict(list)
    for course, entry in result.items():
        by_stage[g.nodes[course]["stage"]].append((course, entry))
    for stage in sorted(by_stage):
        items = by_stage[stage]
        print(f"\n  {g.nodes[items[0][0]]['stage_label']}")
        for course, entry in sorted(items, key=lambda x: g.nodes[x[0]]["code"]):
            cd = g.nodes[course]
            track_tag = {"Advanced Economics and Finance": "Adv", "Applied Economics and Finance": "App"}.get(cd.get("track"), "")
            kind = "mandatory" if cd["course_type"].startswith("Mandatory") else "elective"
            head = f"    {cd['code']}  {cd['label']}  [{kind}{', ' + track_tag if track_tag else ''}, {', '.join(cd['departments'])}]"
            print(head)
            for role in ROLES:
                if role in entry["roles"]:
                    print(f"        {ROLE_TEXT[role]:<9} {', '.join(sorted(entry['roles'][role]))}")
            if evidence:
                seen = set()
                for role, e in entry["evidence"]:
                    if e not in seen:
                        seen.add(e)
                        print(f"          · {e[:160]}")

    counts = {r: sum(r in e["roles"] for e in result.values()) for r in ROLES}
    print(f"\n  {len(result)} courses: {counts['TEACHES']} teach it, "
          f"{counts['APPLIES']} apply it, {counts['REQUIRES']} require it as prior knowledge")

    if not indirect:
        return
    users = builds_on_it(g, scope)
    later: dict[str, set] = defaultdict(set)
    for c in users:
        for course, _, d in g.in_edges(c, data=True):
            if d["type"] in ROLES and course not in result and course_ok(g.nodes[course], track, dept):
                later[course].add(g.nodes[c]["label"])
    if not later:
        return
    print(f"\n  Also useful indirectly: these courses use methods that build on {label.lower()}")
    by_stage = defaultdict(list)
    for course, via in later.items():
        by_stage[g.nodes[course]["stage"]].append((course, via))
    for stage in sorted(by_stage):
        items = by_stage[stage]
        print(f"\n  {g.nodes[items[0][0]]['stage_label']}")
        for course, via in sorted(items, key=lambda x: g.nodes[x[0]]["code"]):
            cd = g.nodes[course]
            print(f"    {cd['code']}  {cd['label']}")
            print(f"        via       {', '.join(sorted(via))}")
    print(f"\n  {len(later)} more courses use it indirectly")


def print_course(g, code: str) -> None:
    node = f"course:{code.upper()}"
    if node not in g:
        print(f"Unknown course {code}", file=sys.stderr)
        return
    cd = g.nodes[node]
    print(f"\n{cd['code']}  {cd['label']}  ({cd['stage_label']}, {cd['course_type']})")
    by_role = defaultdict(list)
    for _, target, d in g.out_edges(node, data=True):
        if d["type"] in ROLES:
            by_role[d["type"]].append(g.nodes[target]["label"])
        elif d["type"] == "PREREQUISITE":
            by_role["PREREQUISITE"].append(f"{g.nodes[target]['code']} {g.nodes[target]['label']}")
    for role in (*ROLES, "PREREQUISITE"):
        if by_role[role]:
            print(f"  {role.lower():<12} {', '.join(sorted(by_role[role]))}")
    later = [g.nodes[s] for s, _, d in g.in_edges(node, data=True) if d["type"] == "PREREQUISITE"]
    if later:
        print(f"  {'leads to':<12} " + ", ".join(f"{c['code']} {c['label']}" for c in later))


def print_list(g) -> None:
    rows = []
    for n, d in concept_nodes(g).items():
        courses = {s for s, _, e in g.in_edges(n, data=True) if e["type"] in ROLES}
        rows.append((d["group"], d["label"], len(courses)))
    for group, label, count in sorted(rows):
        print(f"  {group:<13} {label:<55} {count:>3} courses")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("concept", nargs="?", help="Concept to look up, e.g. 'inferential statistics'")
    ap.add_argument("--course", help="Show the concepts of one course instead")
    ap.add_argument("--list", action="store_true", help="List all concepts with course counts")
    ap.add_argument("--track", help="Filter by track: advanced or applied")
    ap.add_argument("--dept", help="Filter by coordinating department, e.g. ECON")
    ap.add_argument("--evidence", action="store_true", help="Show the sentences behind each link")
    ap.add_argument("--direct", action="store_true",
                    help="Only courses that mention the concept, not those using methods built on it")
    ap.add_argument("--catalogue", help=f"Catalogue id (default: {DEFAULT_CATALOGUE})")
    ap.add_argument("--catalogues", action="store_true", help="List the catalogue ids")
    args = ap.parse_args(argv)

    if args.catalogues:
        print("\n".join(catalogue_ids()))
        return 0
    g = load_graph(graph_file(args.catalogue))
    if args.list:
        print_list(g)
    elif args.course:
        print_course(g, args.course)
    elif args.concept:
        concept = resolve_concept(g, args.concept)
        if concept is None:
            print(f"No concept matches {args.concept!r}. Try --list.", file=sys.stderr)
            return 1
        print_where_used(g, concept, args.track, args.dept, args.evidence, not args.direct)
    else:
        ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
