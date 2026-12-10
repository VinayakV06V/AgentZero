"""AgentZero command line."""

import argparse

from agentzero import __version__
from agentzero.config import load_settings


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="agentzero", description=__doc__)
    parser.add_argument("--version", action="version", version=f"agentzero {__version__}")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("info", help="show current settings")
    data = sub.add_parser("data", help="download the Spider databases and show the train/test split")
    data.add_argument("--per-db", type=int, default=20, help="questions to use per database")
    data.add_argument("--seed", type=int, default=42, help="seed for the train/test split")
    return parser


def cmd_info() -> int:
    s = load_settings()
    print(f"model:    {s.model}")
    print(f"data dir: {s.data_dir}")
    print(f"runs dir: {s.runs_dir}")
    return 0


def cmd_data(per_db: int, seed: int) -> int:
    from agentzero.data import DEFAULT_DB_IDS, download_spider, load_examples, split_examples

    s = load_settings()
    fetched = download_spider(s.data_dir)
    print(f"downloaded {len(fetched)} file(s) into {s.data_dir / 'spider'}")
    examples = load_examples(s.data_dir)
    train, test = split_examples(examples, per_db=per_db, seed=seed)
    print(f"{len(train)} train / {len(test)} test from {len(DEFAULT_DB_IDS)} databases")
    for db_id in DEFAULT_DB_IDS:
        n_tr = sum(e.db_id == db_id for e in train)
        n_te = sum(e.db_id == db_id for e in test)
        print(f"  {db_id:<26} {n_tr:>3} train  {n_te:>3} test")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "info":
        return cmd_info()
    if args.command == "data":
        return cmd_data(args.per_db, args.seed)
    build_parser().print_help()
    return 0
