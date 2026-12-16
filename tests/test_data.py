import sqlite3

from agentzero.data import (
    db_file,
    download_spider,
    get_schema,
    load_examples,
    split_examples,
)

DBS = ("shop", "zoo")


def setup_data(fake_spider, tmp_path):
    data_dir = tmp_path / "data"
    # file:// URL lets us test the real download code without the internet
    download_spider(data_dir, DBS, base_url=fake_spider.as_uri())
    return data_dir


def test_download_fetches_questions_and_databases(fake_spider, tmp_path):
    data_dir = tmp_path / "data"
    fetched = download_spider(data_dir, DBS, base_url=fake_spider.as_uri())
    assert len(fetched) == 3
    assert db_file(data_dir, "shop").exists()
    assert db_file(data_dir, "zoo").exists()


def test_download_skips_files_already_present(fake_spider, tmp_path):
    data_dir = setup_data(fake_spider, tmp_path)
    assert download_spider(data_dir, DBS, base_url=fake_spider.as_uri()) == []


def test_load_examples_keeps_only_chosen_databases(fake_spider, tmp_path):
    data_dir = setup_data(fake_spider, tmp_path)
    examples = load_examples(data_dir, DBS)
    assert len(examples) == 7
    assert {e.db_id for e in examples} == {"shop", "zoo"}
    first = examples[0]
    assert first.id == "shop-0000"
    assert first.question == "How many products are there?"
    assert first.gold_sql == "SELECT count(*) FROM product"


def test_gold_sql_runs_on_its_database(fake_spider, tmp_path):
    data_dir = setup_data(fake_spider, tmp_path)
    for ex in load_examples(data_dir, DBS):
        con = sqlite3.connect(ex.db_path)
        con.execute(ex.gold_sql).fetchall()
        con.close()


def test_split_has_no_overlap_and_covers_every_database(fake_spider, tmp_path):
    examples = load_examples(setup_data(fake_spider, tmp_path), DBS)
    train, test = split_examples(examples, per_db=10, test_fraction=0.3)
    train_ids, test_ids = {e.id for e in train}, {e.id for e in test}
    assert not train_ids & test_ids
    assert len(train) + len(test) == 7
    assert {e.db_id for e in test} == {"shop", "zoo"}
    assert {e.db_id for e in train} == {"shop", "zoo"}


def test_split_is_repeatable_and_seed_changes_it(fake_spider, tmp_path):
    examples = load_examples(setup_data(fake_spider, tmp_path), DBS)
    a = split_examples(examples, seed=1)
    b = split_examples(examples, seed=1)
    assert a == b
    others = {tuple(e.id for e in split_examples(examples, seed=s)[1]) for s in range(10)}
    assert len(others) > 1


def test_adding_a_database_keeps_other_splits(fake_spider, tmp_path):
    examples = load_examples(setup_data(fake_spider, tmp_path), DBS)
    shop_only = [e for e in examples if e.db_id == "shop"]
    for seed in range(10):
        alone = split_examples(shop_only, seed=seed)
        together = split_examples(examples, seed=seed)
        assert [e for e in together[1] if e.db_id == "shop"] == alone[1]


def test_default_databases_are_ten_easy_and_hard():
    from agentzero.data import DEFAULT_DB_IDS, EASY_DB_IDS, HARD_DB_IDS

    assert len(DEFAULT_DB_IDS) == len(set(DEFAULT_DB_IDS)) == 10
    assert DEFAULT_DB_IDS == EASY_DB_IDS + HARD_DB_IDS
    assert "world_1" in HARD_DB_IDS


def test_split_respects_per_db_limit(fake_spider, tmp_path):
    examples = load_examples(setup_data(fake_spider, tmp_path), DBS)
    train, test = split_examples(examples, per_db=2)
    assert len(train) + len(test) == 4


def test_get_schema_returns_create_statements(fake_spider, tmp_path):
    data_dir = setup_data(fake_spider, tmp_path)
    schema = get_schema(db_file(data_dir, "shop"))
    assert schema.startswith("CREATE TABLE product")
    assert "price REAL" in schema
