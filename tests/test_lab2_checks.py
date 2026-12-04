import csv
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT / "scripts"))
from compare_db import compare_connections


class DatabaseComparisonTest(unittest.TestCase):
    def setUp(self):
        self.source = sqlite3.connect(":memory:")
        self.target = sqlite3.connect(":memory:")
        self.addCleanup(self.source.close)
        self.addCleanup(self.target.close)
        for connection in (self.source, self.target):
            connection.executescript("""
                CREATE TABLE parent (id INTEGER PRIMARY KEY);
                CREATE TABLE child (
                    id INTEGER PRIMARY KEY,
                    parent_id INTEGER REFERENCES parent(id),
                    value
                );
                INSERT INTO parent VALUES (1);
                INSERT INTO child VALUES (1, 1, 5);
            """)

    def test_equal(self):
        self.assertEqual(compare_connections(self.source, self.target), 2)

    def test_value(self):
        self.target.execute("UPDATE child SET value = 6")
        with self.assertRaisesRegex(RuntimeError, "данные"):
            compare_connections(self.source, self.target)

    def test_actual_type(self):
        self.target.execute("UPDATE child SET value = 5.0")
        with self.assertRaisesRegex(RuntimeError, "фактические типы"):
            compare_connections(self.source, self.target)

    def test_row_count(self):
        self.target.execute("DELETE FROM child")
        with self.assertRaisesRegex(RuntimeError, "количество"):
            compare_connections(self.source, self.target)

    def test_declared_type(self):
        self.target.executescript("""
            DROP TABLE child;
            CREATE TABLE child (
                id INTEGER PRIMARY KEY,
                parent_id INTEGER REFERENCES parent(id),
                value TEXT
            );
        """)
        with self.assertRaisesRegex(RuntimeError, "тип"):
            compare_connections(self.source, self.target)

    def test_primary_key(self):
        self.target.executescript("""
            DROP TABLE child;
            CREATE TABLE child (
                id INTEGER,
                parent_id INTEGER REFERENCES parent(id),
                value
            );
        """)
        with self.assertRaisesRegex(RuntimeError, "первичные ключи"):
            compare_connections(self.source, self.target)

    def test_foreign_key(self):
        self.target.executescript("""
            DROP TABLE child;
            CREATE TABLE child (
                id INTEGER PRIMARY KEY,
                parent_id INTEGER,
                value
            );
        """)
        with self.assertRaisesRegex(RuntimeError, "внешние ключи"):
            compare_connections(self.source, self.target)


class ProjectRoundTripTest(unittest.TestCase):
    def test_csv_comma(self):
        # Проверяем реальные скрипты на временной копии проекта
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            (project / "database").mkdir()
            (project / "scripts").mkdir()
            original = PROJECT / "database" / "LR1_part2.sqlite"
            database = project / "database" / "LR1_part2.sqlite"
            with closing(sqlite3.connect(
                original.resolve().as_uri() + "?mode=ro", uri=True
            )) as source:
                with closing(sqlite3.connect(database)) as target:
                    source.backup(target)
            for name in ("export_csv.py", "import_csv.py", "backup_db.py",
                         "restore_db.py", "compare_db.py"):
                shutil.copy2(PROJECT / "scripts" / name, project / "scripts" / name)

            position = "доцент, заведующий кафедрой"
            with closing(sqlite3.connect(database)) as connection:
                teacher_id = connection.execute(
                    "SELECT MIN(teacher_id) FROM teacher;"
                ).fetchone()[0]
                connection.execute(
                    "UPDATE teacher SET position = ? WHERE teacher_id = ?;",
                    (position, teacher_id)
                )
                connection.commit()

            for name in ("export_csv.py", "import_csv.py"):
                subprocess.run([sys.executable, str(project / "scripts" / name)],
                               check=True, cwd=project, capture_output=True, text=True)

            csv_path = project / "exports" / "python" / "teacher.csv"
            with csv_path.open(encoding="utf-8", newline="") as file:
                content = file.read()
                self.assertIn('"' + position + '"', content)
                file.seek(0)
                rows = list(csv.DictReader(file))
                row = next(row for row in rows if int(row["teacher_id"]) == teacher_id)
                self.assertEqual(len(row), 5)
                self.assertEqual(row["position"], position)

            with closing(sqlite3.connect(database)) as connection:
                fields = "teacher_id, surname, first_name, patronymic, position"
                source_rows = connection.execute(
                    f"SELECT {fields} FROM teacher ORDER BY teacher_id;"
                ).fetchall()
                target_rows = connection.execute(
                    f"SELECT {fields} FROM teacher_import_python ORDER BY teacher_id;"
                ).fetchall()
                self.assertEqual(source_rows, target_rows)

            # Проверяем полный цикл резервного копирования и восстановления
            for command in (["backup_db.py"], ["restore_db.py", "--compare-current"]):
                result = subprocess.run(
                    [sys.executable, str(project / "scripts" / command[0]), *command[1:]],
                    check=True, cwd=project, capture_output=True, text=True
                )
                self.assertIn("Количество и содержимое записей: совпадают", result.stdout)

            print("\nCSV: запятая внутри значения сохранена:", position)
            print("Количество столбцов: 5; данные после импорта совпадают.")
            print("Резервное копирование и восстановление: данные совпадают.")


if __name__ == "__main__":
    unittest.main()
