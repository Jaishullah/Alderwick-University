"""Verify original column values in two stopped, disposable SQLite databases."""

import argparse
from contextlib import closing
from pathlib import Path
import sqlite3


def quote(identifier):
    return '"' + identifier.replace('"', '""') + '"'


def schema(connection, table):
    return {column[1]: column[5] for column in connection.execute(f"PRAGMA table_info({quote(table)})")}


def compare(before, after):
    tables = before.execute("SELECT name FROM sqlite_schema WHERE type = 'table' ORDER BY name")
    checked = 0
    table_count = 0
    for (table,) in tables:
        if not table.startswith(("campus_", "auth_")):
            continue
        original_schema = schema(before, table)
        upgraded_schema = schema(after, table)
        if original_schema.keys() - upgraded_schema.keys():
            raise AssertionError(f"{table} is missing original columns")
        keys = sorted((col for col, position in original_schema.items() if position), key=original_schema.get)
        if not keys:
            raise AssertionError(f"{table} has no primary key")
        columns = keys + [col for col in original_schema if col not in keys]
        read = f"SELECT {', '.join(map(quote, columns))} FROM {quote(table)}"
        key_size = len(keys)
        upgraded = {row[:key_size]: row[key_size:] for row in after.execute(read)}
        for row in before.execute(read):
            key = row[:key_size]
            if key not in upgraded:
                raise AssertionError(f"Original row is missing from {table}, key {key!r}")
            if row[key_size:] != upgraded[key]:
                raise AssertionError(f"Original fields changed in {table}, key {key!r}")
            checked += 1
        table_count += 1
    if not checked:
        raise AssertionError("The source database contains no campus or auth rows")
    print(f"Verified {checked} original rows in {table_count} tables, including original binary values.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    args = parser.parse_args()
    old_path = args.before.resolve(strict=True)
    new_path = args.after.resolve(strict=True)
    if old_path.samefile(new_path):
        parser.error("Give two independent database files.")
    with closing(sqlite3.connect(old_path.as_uri() + "?mode=ro", uri=True)) as before:
        with closing(sqlite3.connect(new_path.as_uri() + "?mode=ro", uri=True)) as after:
            compare(before, after)


if __name__ == "__main__":
    main()
