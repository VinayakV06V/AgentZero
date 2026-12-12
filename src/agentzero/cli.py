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
    data.add_argument(
        "--check", action="store_true", help="run every correct SQL on its database as a sanity check"
    )
    sub.add_parser("doctor", help="check Python, data and AI provider setup, with fixes")
    llm = sub.add_parser("llm", help="send one prompt to the configured model and show the answer")
    llm.add_argument("prompt", help="the text to send")
    llm.add_argument("--no-cache", action="store_true", help="always call the API, skip the cache")
    return parser


def cmd_llm(prompt: str, no_cache: bool) -> int:
    from agentzero.llm import LLMError, make_llm

    s = load_settings()
    try:
        llm = make_llm(s)
        answer = llm.ask(prompt, use_cache=not no_cache)
    except LLMError as err:
        print(f"error: {err}")
        return 1
    print(answer)
    u = llm.usage
    source = "cache (free)" if u.cache_hits else f"{s.provider} API"
    print(f"\n[{s.model} via {source} | tokens in {u.input_tokens}, out {u.output_tokens}]")
    return 0


def cmd_doctor() -> int:
    from agentzero.doctor import report, run_checks

    s = load_settings()
    print(f"provider: {s.provider}   model: {s.model or '(not set)'}\n")
    checks = run_checks(s)
    print(report(checks))
    return 0 if all(c.ok for c in checks) else 1


def cmd_info() -> int:
    s = load_settings()
    print(f"provider: {s.provider}")
    print(f"model:    {s.model}")
    print(f"data dir: {s.data_dir}")
    print(f"runs dir: {s.runs_dir}")
    print(f"cache:    {s.cache_dir}")
    return 0


def cmd_data(per_db: int, seed: int, check: bool = False) -> int:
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
    print("example question:", train[0].question)
    print("its correct SQL: ", train[0].gold_sql)
    if check:
        return check_gold_sql(train + test)
    return 0


def check_gold_sql(examples) -> int:
    import sqlite3

    failed = 0
    for ex in examples:
        con = sqlite3.connect(f"file:{ex.db_path}?mode=ro", uri=True)
        try:
            con.execute(ex.gold_sql).fetchall()
        except sqlite3.Error as err:
            failed += 1
            print(f"  FAILED {ex.id}: {err}")
        finally:
            con.close()
    print(f"correct SQL runs on its database: {len(examples) - failed}/{len(examples)}")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "info":
        return cmd_info()
    if args.command == "data":
        return cmd_data(args.per_db, args.seed, args.check)
    if args.command == "doctor":
        return cmd_doctor()
    if args.command == "llm":
        return cmd_llm(args.prompt, args.no_cache)
    build_parser().print_help()
    return 0
