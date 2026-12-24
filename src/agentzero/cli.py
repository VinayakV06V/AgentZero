"""AgentZero command line."""

import argparse
from pathlib import Path

from agentzero import __version__
from agentzero.config import load_settings

MAX_REPAIRS = 2  # with --repair: how many fixes to ask for per question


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
    ask = sub.add_parser("ask", help="turn an English question into SQL for one database")
    ask.add_argument("question", nargs="?", help="the question in plain English")
    ask.add_argument("--db", help="database id, e.g. concert_singer")
    ask.add_argument("--example", help="a Spider question id, e.g. concert_singer-0003")
    ask.add_argument("--lessons", action="store_true", help="show the agent its best 3 lessons")
    ask.add_argument(
        "--examples", action="store_true", help="show the agent 3 similar solved questions"
    )
    ask.add_argument(
        "--repair", action="store_true", help="let the agent fix its SQL when the query fails"
    )
    ask.add_argument(
        "--rules", action="store_true", help="tell the agent which columns to return, and in what order"
    )
    ask.add_argument(
        "--samples", action="store_true", help="show the agent the first rows of each table"
    )
    ev = sub.add_parser("eval", help="run the agent on all test questions and show the score")
    ev.add_argument(
        "--split", choices=("test", "train"), default="test", help="which questions to use"
    )
    ev.add_argument("--limit", type=int, help="only the first N questions (quick check)")
    ev.add_argument("--per-db", type=int, default=20, help="questions to use per database")
    ev.add_argument("--seed", type=int, default=42, help="seed for the train/test split")
    ev.add_argument(
        "--lessons", action="store_true", help="give each question its best lessons from reflect"
    )
    ev.add_argument(
        "--examples", action="store_true", help="show each question similar solved ones from memory"
    )
    ev.add_argument(
        "--repair", action="store_true", help="let the agent fix its SQL when a query fails"
    )
    ev.add_argument(
        "--rules", action="store_true", help="tell the agent which columns to return, and in what order"
    )
    ev.add_argument(
        "--samples", action="store_true", help="show the agent the first rows of each table"
    )
    ev.add_argument("--top-k", type=int, default=3, help="lessons/examples per question")
    rf = sub.add_parser("reflect", help="turn failed training questions into lessons")
    rf.add_argument("--run", help="a results.json from `eval --split train` (default: newest)")
    vf = sub.add_parser("verify", help="keep only lessons that fix the question they came from")
    vf.add_argument("--again", action="store_true", help="re-check lessons already checked")
    ln = sub.add_parser("learn", help="practise in rounds and draw the learning curve")
    ln.add_argument("--rounds", type=int, default=4, help="practice rounds (after round 0)")
    ln.add_argument("--top-k", type=int, default=3, help="worked examples per question")
    ln.add_argument("--per-db", type=int, default=20, help="questions to use per database")
    ln.add_argument("--seed", type=int, default=42, help="seed for the split and practice order")
    pl = sub.add_parser("plot", help="draw a learning curve as an SVG picture")
    pl.add_argument("--run", help="a curve.json from `learn` (default: newest)")
    pl.add_argument("--out", default="docs/learning-curve.svg", help="where to save the SVG")
    rm = sub.add_parser("remember", help="add a training run to the experience memory")
    rm.add_argument("--run", help="a results.json from `eval --split train` (default: newest)")
    mem = sub.add_parser("memory", help="show what is in the experience memory")
    mem.add_argument("--clear", action="store_true", help="forget everything")
    ls = sub.add_parser("lessons", help="list the lessons the agent has learned")
    ls.add_argument("--clear", action="store_true", help="delete all lessons and start over")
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


def load_retriever(s, hidden_ids=frozenset()):
    """The lesson retriever over data/lessons.db, or None (with a message) if there are none.

    Lessons learned from the questions in `hidden_ids` are left out.
    """
    from agentzero.lessons import VERIFIED, LessonStore
    from agentzero.retrieve import LessonRetriever

    store = LessonStore(lessons_path(s))
    lessons = store.all(VERIFIED)
    if not lessons:
        if len(store):
            print("error: no verified lessons yet. Run `python -m agentzero verify` first.")
        else:
            print("error: no lessons yet. Run `eval --split train`, then `reflect`.")
        return None
    return LessonRetriever([les for les in lessons if les.source_id not in hidden_ids])


def memory_path(s) -> Path:
    return s.data_dir / "memory.db"


def load_examples_retriever(s, asked=()):
    """The worked-example retriever over data/memory.db, or None (with a message) if empty.

    Remembered questions with the same correct SQL as a question in `asked` are left out,
    so the agent is never shown the answer to the question it is being tested on.
    """
    from agentzero.data import without_repeats
    from agentzero.memory import ExampleRetriever, ExperienceStore

    experiences = ExperienceStore(memory_path(s)).all()
    if not experiences:
        print("error: the memory is empty. Run `eval --split train`, then `remember`.")
        return None
    fair = without_repeats(experiences, asked)
    if len(fair) < len(experiences):
        print(f"left out {len(experiences) - len(fair)} remembered question(s) that have the same "
              "SQL as a question being asked")
    return ExampleRetriever(fair)


def cmd_ask(
    question: str | None,
    db: str | None,
    example: str | None,
    use_lessons: bool = False,
    use_examples: bool = False,
    repair: bool = False,
    rules: bool = False,
    samples: bool = False,
) -> int:
    from agentzero.agent import SQLAgent
    from agentzero.data import DEFAULT_DB_IDS, db_file, load_examples
    from agentzero.llm import LLMError, make_llm

    s = load_settings()
    gold, found = None, []
    if example:
        try:
            found = [e for e in load_examples(s.data_dir, DEFAULT_DB_IDS) if e.id == example]
        except FileNotFoundError:
            pass  # same message as an unknown id: it says how to get the data
        if not found:
            print(f"error: no question with id '{example}'. Run `python -m agentzero data` first.")
            return 1
        question, db, gold = found[0].question, found[0].db_id, found[0].gold_sql
    if not question or not db:
        print('usage: agentzero ask "question" --db DB_ID   or   agentzero ask --example ID')
        print(f"databases: {', '.join(DEFAULT_DB_IDS)}")
        return 2
    db_path = db_file(s.data_dir, db)
    if not db_path.exists():
        print(f"error: database '{db}' not found. Run `python -m agentzero data` first.")
        return 1

    lessons = []
    if use_lessons:
        retriever = load_retriever(s)
        if retriever is None:
            return 1
        lessons = [les.as_text() for les in retriever.top(question)]
    shown = []
    if use_examples:
        ex_retriever = load_examples_retriever(s, found)
        if ex_retriever is None:
            return 1
        shown = ex_retriever.top(question, db, exclude=example or "")
    try:
        llm = make_llm(s)
        pairs = [(e.question, e.gold_sql) for e in shown] or None
        agent = SQLAgent(llm, MAX_REPAIRS if repair else 0, rules, samples)
        result = agent.answer(question, db_path, lessons, pairs)
    except LLMError as err:
        print(f"error: {err}")
        return 1
    print(f"question:    {question}")
    if use_lessons:
        print(f"lessons:     {len(lessons)} picked")
        for text in lessons:
            print(f"  - {text}")
    if use_examples:
        print(f"examples:    {len(shown)} similar solved question(s)")
        for e in shown:
            print(f"  - [{e.id}] {e.question}")
    if result.repairs:
        print(f"first try:   {result.first_sql}")
        print(f"repairs:     {result.repairs}")
    print(f"agent SQL:   {result.sql}")
    if gold:
        from agentzero.grader import grade

        print(f"correct SQL: {gold}")
        result_grade = grade(result.sql, gold, db_path)
        verdict = "PASS" if result_grade.passed else f"FAIL ({result_grade.status})"
        print(f"result:      {verdict}" + (f": {result_grade.detail}" if result_grade.detail else ""))
    source = "cache" if llm.usage.cache_hits else s.provider
    print(f"[{s.model} via {source}]")
    return 0


def cmd_eval(
    split: str,
    limit: int | None,
    per_db: int,
    seed: int,
    use_lessons: bool = False,
    top_k: int = 3,
    use_examples: bool = False,
    repair: bool = False,
    rules: bool = False,
    samples: bool = False,
) -> int:
    from agentzero.agent import SQLAgent
    from agentzero.data import DEFAULT_DB_IDS, load_examples, split_examples
    from agentzero.evaluate import (
        LLM_ERROR,
        format_repairs,
        format_summary,
        run_eval,
        save_run,
        summarize,
    )
    from agentzero.llm import LLMError, make_llm

    s = load_settings()
    try:
        examples = load_examples(s.data_dir, DEFAULT_DB_IDS)
    except FileNotFoundError:
        print("error: no questions found. Run `python -m agentzero data` first.")
        return 1
    train, test = split_examples(examples, per_db=per_db, seed=seed)
    chosen = test if split == "test" else train
    if limit:
        chosen = chosen[:limit]
    pick = None
    n_lessons = 0
    if use_lessons:
        hidden = {e.id for e in test} if split == "test" else frozenset()
        retriever = load_retriever(s, hidden)
        if retriever is None:
            return 1
        n_lessons = len(retriever.lessons)

        def pick(ex):
            return [les.as_text() for les in retriever.top(ex.question, k=top_k)]

    pick_examples = None
    n_memory = 0
    if use_examples:
        ex_retriever = load_examples_retriever(s, test if split == "test" else ())
        if ex_retriever is None:
            return 1
        n_memory = len(ex_retriever.experiences)

        def pick_examples(ex):
            return ex_retriever.top(ex.question, ex.db_id, k=top_k, exclude=ex.id)

    try:
        llm = make_llm(s)
    except LLMError as err:
        print(f"error: {err}")
        return 1

    print(f"running {len(chosen)} {split} question(s) with {s.model} via {s.provider}")
    if use_lessons:
        print(f"with up to {top_k} of {n_lessons} lesson(s) per question")
    if use_examples:
        print(f"with up to {top_k} similar solved question(s) from {n_memory} in memory")
    if samples:
        print("with the first rows of each table in the prompt")
    if rules:
        print("with the answer rules: only the columns asked for, in the order asked")
    if repair:
        print(f"with self-repair: up to {MAX_REPAIRS} fixes when a query fails")
    print()

    def show(i: int, r) -> None:
        mark = "PASS" if r.passed else f"FAIL ({r.status})"
        note = f"  repairs: {r.repairs}" if r.repairs else ""
        print(f"[{i:>3}/{len(chosen)}] {mark:<20} {r.id}  {r.seconds:.1f}s{note}")

    agent = SQLAgent(llm, MAX_REPAIRS if repair else 0, rules, samples)
    results = run_eval(
        agent, chosen, on_result=show, pick_lessons=pick, pick_examples=pick_examples
    )
    info = {"provider": s.provider, "model": s.model, "per_db": per_db, "seed": seed,
            "lessons": n_lessons, "memory": n_memory,
            "top_k": top_k if (use_lessons or use_examples) else 0,
            "rules": rules, "samples": samples,
            "max_repairs": MAX_REPAIRS if repair else 0}
    tags = (("lessons", use_lessons), ("examples", use_examples), ("rules", rules), ("samples", samples),
            ("repair", repair))
    tag = "_".join(t for t, on in tags if on)
    run_dir = save_run(results, s.runs_dir, split, info, tag=tag)
    print()
    print(format_summary(summarize(results)))
    silent = sum(r.status == LLM_ERROR for r in results)
    if silent:
        reason = next(r.detail for r in results if r.status == LLM_ERROR)
        print(f"\nno answer from the model for {silent} question(s), so this score is not final: "
              f"{reason}\nRun the same command again later; answers so far are saved.")
    if repair:
        print("\n" + format_repairs(results))
    u = llm.usage
    print(f"\nmodel calls: {u.calls} (+{u.cache_hits} from cache)")
    print(f"saved: {run_dir / 'results.json'}")
    return 0


def lessons_path(s) -> Path:
    return s.data_dir / "lessons.db"


def cmd_reflect(run: str | None) -> int:
    from agentzero.data import db_file
    from agentzero.evaluate import latest_run, load_run
    from agentzero.lessons import LessonStore
    from agentzero.llm import LLMError, make_llm
    from agentzero.reflect import reflect_on

    s = load_settings()
    path = Path(run) if run else latest_run(s.runs_dir, "train")
    if path is None or not path.exists():
        print("error: no training run found. Run `python -m agentzero eval --split train` first.")
        return 1
    split, results = load_run(path)
    if split != "train":
        print(f"error: {path} is a '{split}' run. Lessons may only come from training questions.")
        return 1
    try:
        llm = make_llm(s)
    except LLMError as err:
        print(f"error: {err}")
        return 1

    store = LessonStore(lessons_path(s))
    done = store.sources()
    failed = [r for r in results if not r.passed and r.id not in done]
    skipped = sum(1 for r in results if not r.passed and r.id in done)
    print(f"run: {path}")
    print(f"{len(failed)} failed training question(s) to reflect on", end="")
    print(f" ({skipped} already have a lesson)" if skipped else "")
    print()

    added = duplicates = unusable = 0
    for i, r in enumerate(failed, start=1):
        ref = reflect_on(llm, r, db_file(s.data_dir, r.db_id))
        if ref.lesson is None:
            unusable += 1
            print(f"[{i:>3}/{len(failed)}] {r.id}: no lesson ({ref.reason})")
        elif store.add(ref.lesson):
            added += 1
            print(f"[{i:>3}/{len(failed)}] {r.id}: {ref.lesson.as_text()}")
        else:
            duplicates += 1
            print(f"[{i:>3}/{len(failed)}] {r.id}: same lesson as one we already have")
    print(f"\nnew lessons: {added}   duplicates: {duplicates}   unusable replies: {unusable}")
    print(f"lessons in total: {len(store)}  ({lessons_path(s)})")
    return 0


def cmd_verify(again: bool) -> int:
    from agentzero.agent import SQLAgent
    from agentzero.data import DEFAULT_DB_IDS, load_examples
    from agentzero.lessons import NEW, VERIFIED, LessonStore
    from agentzero.llm import LLMError, make_llm
    from agentzero.verify import check_lesson

    s = load_settings()
    store = LessonStore(lessons_path(s))
    todo = store.all() if again else store.all(NEW)
    if not todo:
        print("nothing to check: no new lessons. (`--again` re-checks all of them)")
        return 0
    try:
        examples = {e.id: e for e in load_examples(s.data_dir, DEFAULT_DB_IDS)}
    except FileNotFoundError:
        print("error: no questions found. Run `python -m agentzero data` first.")
        return 1
    try:
        agent = SQLAgent(make_llm(s))
    except LLMError as err:
        print(f"error: {err}")
        return 1

    print(f"checking {len(todo)} lesson(s): each one is tried on the question it came from\n")
    for i, lesson in enumerate(todo, start=1):
        example = examples.get(lesson.source_id)
        if example is None:
            print(f"[{i:>3}/{len(todo)}] #{lesson.id}: source question {lesson.source_id} not found")
            continue
        check = check_lesson(agent, lesson, example)
        store.set_status(lesson.id, check.status)
        mark = "KEEP" if check.status == VERIFIED else "DROP"
        why = f"  ({check.detail})" if check.detail else ""
        print(f"[{i:>3}/{len(todo)}] {mark}  #{lesson.id} {lesson.as_text()}{why}")
    c = store.counts()
    print(f"\nverified: {c['verified']}   rejected: {c['rejected']}   not checked: {c['new']}")
    print("only verified lessons are used by `eval --lessons` and `ask --lessons`")
    return 0


def cmd_learn(rounds: int, top_k: int, per_db: int, seed: int) -> int:
    import json
    from dataclasses import asdict
    from datetime import datetime

    from agentzero.agent import SQLAgent
    from agentzero.data import DEFAULT_DB_IDS, load_examples, split_examples, without_repeats
    from agentzero.evaluate import summarize
    from agentzero.llm import LLMError, make_llm
    from agentzero.loop import chart, learn
    from agentzero.memory import ExperienceStore

    s = load_settings()
    if rounds < 1:
        print("error: --rounds must be 1 or more")
        return 2
    try:
        examples = load_examples(s.data_dir, DEFAULT_DB_IDS)
    except FileNotFoundError:
        print("error: no questions found. Run `python -m agentzero data` first.")
        return 1
    train, test = split_examples(examples, per_db=per_db, seed=seed)
    fair = without_repeats(train, test)
    if len(fair) < len(train):
        print(f"left out {len(train) - len(fair)} training question(s) that have the same SQL as "
              "a test question")
    train = fair
    try:
        llm = make_llm(s)
    except LLMError as err:
        print(f"error: {err}")
        return 1

    run_dir = s.runs_dir / f"{datetime.now():%Y-%m-%d_%H%M%S}_learn"
    run_dir.mkdir(parents=True)
    store = ExperienceStore(run_dir / "memory.db")  # a fresh memory, just for this run
    calls = (rounds + 1) * len(test) + len(train)
    print(f"learning loop: {rounds} round(s), {len(train)} training / {len(test)} test questions")
    print(f"model: {s.model} via {s.provider}   about {calls} model calls (cached ones are free)")
    print(f"saving to {run_dir}\n")

    def on_step(phase, i, n, r):
        mark = "PASS" if r.passed else "FAIL"
        print(f"\r  {phase:<9} {i:>3}/{n}  last: {mark} {r.id:<40}", end="", flush=True)

    def on_round(rnd, results):
        print("\r" + " " * 70, end="\r")
        practice = (f"practised {rnd.practised} ({rnd.practice_passed} right), "
                    if rnd.practised else "")
        print(f"round {rnd.round}: {practice}memory {rnd.memory} -> test {rnd.passed}/{rnd.total} "
              f"({rnd.score:.0%})")
        payload = {"round": rnd.round, "memory": rnd.memory, "summary": summarize(results),
                   "results": [asdict(r) for r in results]}
        (run_dir / f"round_{rnd.round}.json").write_text(json.dumps(payload, indent=2),
                                                         encoding="utf-8")

    curve = learn(SQLAgent(llm), train, test, store, rounds=rounds, top_k=top_k, seed=seed,
                  on_round=on_round, on_step=on_step)
    info = {"provider": s.provider, "model": s.model, "per_db": per_db, "seed": seed,
            "rounds": rounds, "top_k": top_k, "curve": [r.as_dict() for r in curve]}
    (run_dir / "curve.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
    print("\n" + chart(curve))
    gain = curve[-1].passed - curve[0].passed
    print(f"\nchange from round 0 to round {curve[-1].round}: {gain:+d} test question(s)")
    print(f"saved: {run_dir / 'curve.json'}")
    return 0


def latest_curve(runs_dir: Path) -> Path | None:
    found = sorted(runs_dir.glob("*_learn/curve.json"))
    return found[-1] if found else None


def cmd_plot(run: str | None, out: str) -> int:
    from agentzero.plot import curve_svg, curve_table, load_curve

    s = load_settings()
    path = Path(run) if run else latest_curve(s.runs_dir)
    if path is None or not path.exists():
        print("error: no learning curve found. Run `python -m agentzero learn` first.")
        return 1
    try:
        info = load_curve(path)
    except (ValueError, KeyError) as err:
        print(f"error: {err}")
        return 1
    target = Path(out)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(curve_svg(info), encoding="utf-8")
    print(f"curve from {path}\n")
    print(curve_table(info))
    print(f"\nsaved: {target}")
    return 0


def cmd_remember(run: str | None) -> int:
    from agentzero.evaluate import latest_run, load_run
    from agentzero.memory import ExperienceStore

    s = load_settings()
    path = Path(run) if run else latest_run(s.runs_dir, "train")
    if path is None or not path.exists():
        print("error: no training run found. Run `python -m agentzero eval --split train` first.")
        return 1
    split, results = load_run(path)
    if split != "train":
        print(f"error: {path} is a '{split}' run. Only training questions may be remembered.")
        return 1
    store = ExperienceStore(memory_path(s))
    new = sum(store.remember(r) for r in results)
    passed = sum(r.passed for r in results)
    print(f"run: {path}")
    print(f"remembered {len(results)} training question(s): {new} new, {len(results) - new} updated")
    print(f"  {passed} the agent got right, {len(results) - passed} it got wrong (now with the fix)")
    print(f"memory size: {len(store)}  ({memory_path(s)})")
    return 0


def cmd_memory(clear: bool) -> int:
    from collections import Counter

    from agentzero.memory import ExperienceStore

    s = load_settings()
    store = ExperienceStore(memory_path(s))
    if clear:
        print(f"forgot {store.clear()} question(s)")
        return 0
    items = store.all()
    if not items:
        print("the memory is empty. Run `eval --split train`, then `remember`.")
        return 0
    per_db = Counter(e.db_id for e in items)
    wrong = Counter(e.db_id for e in items if not e.passed)
    print(f"{len(items)} remembered training question(s)\n")
    for db_id in sorted(per_db):
        print(f"  {db_id:<30} {per_db[db_id]:>3}   ({wrong[db_id]} once wrong)")
    return 0


def cmd_lessons(clear: bool) -> int:
    from agentzero.lessons import LessonStore

    s = load_settings()
    store = LessonStore(lessons_path(s))
    if clear:
        print(f"deleted {store.clear()} lesson(s)")
        return 0
    lessons = store.all()
    if not lessons:
        print("no lessons yet. Run `eval --split train`, then `reflect`.")
        return 0
    for les in lessons:
        print(f"#{les.id:<3} WHEN {les.when}")
        print(f"     DO   {les.do}")
        print(f"     from {les.source_id} ({les.failure})   status: {les.status}\n")
    c = store.counts()
    print(f"{len(lessons)} lesson(s): {c['verified']} verified, {c['rejected']} rejected, "
          f"{c['new']} not checked yet")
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
    from agentzero.data import (
        DEFAULT_DB_IDS,
        download_spider,
        load_examples,
        split_examples,
        without_repeats,
    )

    s = load_settings()
    fetched = download_spider(s.data_dir)
    print(f"downloaded {len(fetched)} file(s) into {s.data_dir / 'spider'}")
    examples = load_examples(s.data_dir)
    train, test = split_examples(examples, per_db=per_db, seed=seed)
    print(f"{len(train)} train / {len(test)} test from {len(DEFAULT_DB_IDS)} databases")
    for db_id in DEFAULT_DB_IDS:
        n_tr = sum(e.db_id == db_id for e in train)
        n_te = sum(e.db_id == db_id for e in test)
        print(f"  {db_id:<30} {n_tr:>3} train  {n_te:>3} test")
    fair = without_repeats(train, test)
    answered = len(test) - len(without_repeats(test, train))
    print(f"{len(train) - len(fair)} train question(s) have the same SQL as a test question "
          f"({answered} test question(s) affected); `learn` and `eval --examples` leave them out")
    print("example question:", train[0].question)
    print("its correct SQL: ", train[0].gold_sql)
    if check:
        return check_gold_sql(train + test)
    return 0


def check_gold_sql(examples) -> int:
    import sqlite3

    from agentzero.grader import QueryTimeout, run_query

    failed = 0
    for ex in examples:
        try:
            run_query(ex.db_path, ex.gold_sql)  # exactly how the grader will run it
        except (sqlite3.Error, QueryTimeout) as err:
            failed += 1
            print(f"  FAILED {ex.id}: {err}")
    print(f"correct SQL runs on its database: {len(examples) - failed}/{len(examples)}")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "info":
        return cmd_info()
    if args.command == "data":
        return cmd_data(args.per_db, args.seed, args.check)
    if args.command == "ask":
        return cmd_ask(args.question, args.db, args.example, args.lessons, args.examples,
                       args.repair, args.rules, args.samples)
    if args.command == "eval":
        return cmd_eval(
            args.split, args.limit, args.per_db, args.seed, args.lessons, args.top_k,
            args.examples, args.repair, args.rules, args.samples,
        )
    if args.command == "reflect":
        return cmd_reflect(args.run)
    if args.command == "verify":
        return cmd_verify(args.again)
    if args.command == "plot":
        return cmd_plot(args.run, args.out)
    if args.command == "learn":
        return cmd_learn(args.rounds, args.top_k, args.per_db, args.seed)
    if args.command == "remember":
        return cmd_remember(args.run)
    if args.command == "memory":
        return cmd_memory(args.clear)
    if args.command == "lessons":
        return cmd_lessons(args.clear)
    if args.command == "doctor":
        return cmd_doctor()
    if args.command == "llm":
        return cmd_llm(args.prompt, args.no_cache)
    build_parser().print_help()
    return 0
