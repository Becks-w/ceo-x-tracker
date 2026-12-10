"""Command line. stdlib only."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ceox.build import repo_root, write_outputs
from ceox.changed import main as changed_main
from ceox.fetch import write_snapshot_if_token
from ceox.site import write_site


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="ceox")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("fetch", help="If X_BEARER_TOKEN is set, write today's snapshot")
    sub.add_parser("build", help="Merge screen + snapshots into data/view.json")
    sub.add_parser("site", help="Write docs/index.html from data/view.json")
    p_changed = sub.add_parser("changed", help="Exit 0 if data/docs changed beyond timestamps")
    p_changed.add_argument("paths", nargs="*")

    args = parser.parse_args(argv)
    root = repo_root()
    if args.cmd == "fetch":
        write_snapshot_if_token(root)
        return
    if args.cmd == "build":
        view = write_outputs(root)
        meta = view["meta"]
        print(
            f"companies={meta['company_count']} qualifiers={meta['qualifier_count']} "
            f"near={meta['near_miss_count']} snapshot={meta['latest_snapshot']}"
        )
        return
    if args.cmd == "site":
        path = write_site(root)
        print(path)
        return
    if args.cmd == "changed":
        # changed.main reads sys.argv unless we pass paths. Re-exec with paths.
        code = changed_main(args.paths)
        raise SystemExit(code)
    parser.error(f"unknown command {args.cmd}")


if __name__ == "__main__":
    main()
