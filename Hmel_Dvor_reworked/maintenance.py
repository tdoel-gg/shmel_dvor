"""Backup/restore the local demo SQLite database. Stop app.py before restoring."""
import argparse,sqlite3,sys
from pathlib import Path
from app import DB,init
parser=argparse.ArgumentParser(description='Резервное копирование, проверка и восстановление SQLite')
parser.add_argument('action',choices=['backup','restore','check']);parser.add_argument('file',nargs='?');a=parser.parse_args()
if a.action=='check':
 if not DB.exists():sys.exit('БД ещё не создана. Запустите app.py.')
 with sqlite3.connect(DB) as c: print(c.execute('PRAGMA integrity_check').fetchone()[0])
else:
 if not a.file:parser.error('Укажите путь к файлу копии')
 target=Path(a.file).resolve()
 if target==DB.resolve():sys.exit('Пути к исходной БД и копии должны отличаться')
 if a.action=='backup':
  init();source=DB;dest=target
 else:
  if not target.is_file():sys.exit('Файл резервной копии не найден')
  source=target;dest=DB
  if input('Сервер остановлен? Восстановление перезапишет БД. Введите YES: ')!='YES':sys.exit('Отменено')
 dest.parent.mkdir(parents=True,exist_ok=True)
 with sqlite3.connect(source) as src:
  if src.execute('PRAGMA integrity_check').fetchone()[0]!='ok':sys.exit('Исходная БД повреждена')
  with sqlite3.connect(dest) as dst:src.backup(dst);print('Проверка результата:',dst.execute('PRAGMA integrity_check').fetchone()[0])
 print('Готово:',dest)
