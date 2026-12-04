import sqlite3
from collections import Counter
from contextlib import closing


def quote_identifier(name):
    # Экранируем название таблицы или столбца для SQL
    return '"' + name.replace('"', '""') + '"'


def table_names(connection):
    return [row[0] for row in connection.execute("""
        SELECT name FROM sqlite_master
        WHERE type = 'table' AND name NOT GLOB 'sqlite_*'
        ORDER BY name;
    """)]


def compare_connections(source, target):
    # Сравниваем все пользовательские таблицы, а не только teacher
    tables = table_names(source)
    if tables != table_names(target):
        raise RuntimeError("Не совпадают списки таблиц")

    for table in tables:
        name = quote_identifier(table)
        original = source.execute(f"PRAGMA table_info({name});").fetchall()
        restored = target.execute(f"PRAGMA table_info({name});").fetchall()

        # Названия, объявленные типы, NOT NULL и значения DEFAULT
        if [row[:5] for row in original] != [row[:5] for row in restored]:
            raise RuntimeError(f"{table}: не совпадает структура или типы столбцов")

        # Последний элемент table_info — позиция столбца в первичном ключе
        if [row[5] for row in original] != [row[5] for row in restored]:
            raise RuntimeError(f"{table}: не совпадают первичные ключи")

        # Сравниваем определения всех внешних ключей
        sql = f"PRAGMA foreign_key_list({name});"
        if source.execute(sql).fetchall() != target.execute(sql).fetchall():
            raise RuntimeError(f"{table}: не совпадают внешние ключи")

        # Проверяем количество записей
        sql = f"SELECT COUNT(*) FROM {name};"
        if source.execute(sql).fetchone() != target.execute(sql).fetchone():
            raise RuntimeError(f"{table}: не совпадает количество записей")

        # Получаем значения вместе с фактическими типами SQLite
        fields = []
        for column in original:
            column_name = quote_identifier(column[1])
            fields.extend([column_name, f"typeof({column_name})"])
        sql = f"SELECT {', '.join(fields)} FROM {name};"
        original_rows = source.execute(sql).fetchall()
        restored_rows = target.execute(sql).fetchall()

        if Counter(row[1::2] for row in original_rows) != Counter(
            row[1::2] for row in restored_rows
        ):
            raise RuntimeError(f"{table}: не совпадают фактические типы данных")

        # Counter учитывает повторяющиеся строки, порядок строк не важен
        if Counter(original_rows) != Counter(restored_rows):
            raise RuntimeError(f"{table}: не совпадают данные или их типы")

    # Проверяем также определения CHECK, UNIQUE, индексов, представлений и триггеров
    sql = """
        SELECT type, name, tbl_name, sql FROM sqlite_master
        WHERE name NOT GLOB 'sqlite_*'
        ORDER BY type, name;
    """
    if source.execute(sql).fetchall() != target.execute(sql).fetchall():
        raise RuntimeError("Не совпадают SQL-определения объектов базы")

    return len(tables)


def compare_databases(source_path, target_path):
    # Открываем базы только для чтения, чтобы случайно не изменить их
    with closing(sqlite3.connect(
        source_path.resolve().as_uri() + "?mode=ro", uri=True
    )) as source:
        with closing(sqlite3.connect(
            target_path.resolve().as_uri() + "?mode=ro", uri=True
        )) as target:
            source.execute("BEGIN;")
            target.execute("BEGIN;")
            return compare_connections(source, target)


def print_comparison(table_count):
    print(f"Сравнено таблиц: {table_count}")
    print("Структура и объявленные типы столбцов: совпадают")
    print("Первичные и внешние ключи: совпадают")
    print("Фактические типы значений: совпадают")
    print("Количество и содержимое записей: совпадают")
