"""Command line entry point. New commands get added here day by day."""

import argparse

from agentzero import __version__
from agentzero.config import load_settings


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="agentzero", description=__doc__)
    parser.add_argument("--version", action="version", version=f"agentzero {__version__}")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("info", help="show current settings")
    # Day 4: "ask"   Day 6: "eval"   Day 9: "learn"
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "info":
        s = load_settings()
        print(f"model:    {s.model}")
        print(f"data dir: {s.data_dir}")
        print(f"runs dir: {s.runs_dir}")
        return 0
    build_parser().print_help()
    return 0
