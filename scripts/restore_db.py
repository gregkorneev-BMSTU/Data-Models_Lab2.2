
import argparse
import shutil
import sqlite3
from pathlib import Path
from compare_db import compare_databases, print_comparison

# Определяем пути
project_dir = Path(__file__).resolve().parent.parent
database_path = project_dir / "database" / "LR1_part2.sqlite"
backup_dir = project_dir / "backups"
restore_dir = project_dir / "restored"

# При необходимости сравниваем также с текущей рабочей базой
parser = argparse.ArgumentParser()
parser.add_argument("--compare-current", action="store_true",
                    help="Сравнить восстановленную базу с текущим оригиналом")
args = parser.parse_args()

# Находим созданные резервные копии
backups = list(backup_dir.glob("LR1_part2_backup_*.sqlite"))

if not backups:
    raise FileNotFoundError("Резервные копии не найдены")

# Выбираем последнюю резервную копию
latest_backup = max(backups, key=lambda path: path.stat().st_mtime)

# Создаём папку восстановления
restore_dir.mkdir(parents=True, exist_ok=True)

# Формируем путь восстановленной базы
restored_path = restore_dir / "LR1_part2_restored.sqlite"

shutil.copy2(latest_backup, restored_path) # Восстанавливаем базу из резервной копии

# Проверяем восстановленную базу
with sqlite3.connect(restored_path) as connection:
    cursor = connection.cursor()

    cursor.execute("PRAGMA integrity_check;")
    integrity = cursor.fetchone()[0]

    # Проверяем внешние ключи
    cursor.execute("PRAGMA foreign_key_check;")
    foreign_key_violations = cursor.fetchall()

    cursor.execute("SELECT COUNT(*) FROM teacher;")
    teacher_count = cursor.fetchone()[0]

    cursor.execute("PRAGMA table_info(teacher);")
    columns = [row[1] for row in cursor.fetchall()]

if integrity != "ok":
    raise RuntimeError("Восстановленная база повреждена")

if foreign_key_violations:
    for table, rowid, parent, foreign_key_id in foreign_key_violations:
        print(
            f"Таблица {table}, rowid={rowid}, родительская таблица {parent}, "
            f"номер внешнего ключа {foreign_key_id}"
        )
    raise RuntimeError("Нарушена ссылочная целостность восстановленной базы")

if "phone" not in columns:
    raise RuntimeError("Столбец phone не найден")

# Сравниваем восстановленную базу с выбранной резервной копией
table_count = compare_databases(latest_backup, restored_path)
if args.compare_current:
    compare_databases(database_path, restored_path)

print("Восстановление базы данных завершено успешно.")
print(f"Источник: {latest_backup}")
print(f"Восстановленный файл: {restored_path}")
print(f"Проверка целостности: {integrity}")
print("Проверка внешних ключей: успешно")
print("Количество нарушений: 0")
print(f"Количество преподавателей: {teacher_count}")
print("Столбец phone присутствует.")
print_comparison(table_count)
if args.compare_current:
    print("Сравнение с текущей исходной базой: совпадает")
