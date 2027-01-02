"""Small, local, language-independent notification history.

Persist only known event codes and validated numeric/version parameters, never
exception messages, player names, paths or credentials.
"""
from dataclasses import dataclass, replace, asdict
from datetime import datetime
import json
import os
from pathlib import Path
import re
import tempfile
import time
import uuid

LIMIT = 200
# level, title (RU, EN), explanation (RU, EN)
EVENTS = {
    "match_saved": ("success", "Матч сохранён", "Match saved", "История и статистика обновлены.", "History and statistics have been updated."),
    "match_duplicate": ("info", "Матч уже записан", "Match already recorded", "Новые данные учтены, если они доступны.", "New data was included where available."),
    "match_error": ("error", "Не удалось сохранить матч", "Match could not be saved", "Проверь доступ к локальной базе и повтори сохранение.", "Check access to the local database and try saving again."),
    "capture_error": ("error", "Не удалось захватить экран", "Screen capture failed", "Открой итоговую таблицу игры и повтори F9.", "Open the game's scoreboard and press F9 again."),
    "recognition_error": ("error", "Ошибка распознавания", "Recognition failed", "Повтори захват итогового экрана. При повторении ошибки проверь диагностику.", "Capture the scoreboard again. Check diagnostics if the error recurs."),
    "match_edited": ("success", "Матч изменён", "Match edited", "Исправления сохранены в истории.", "Corrections were saved to history."),
    "match_deleted": ("info", "Матч удалён", "Match deleted", "Статистика обновлена.", "Statistics have been updated."),
    "history_error": ("error", "Ошибка изменения истории", "History edit failed", "Не удалось выполнить действие. Проверь доступ к базе.", "The action failed. Check access to the database."),
    "post_save_error": ("warning", "Матч сохранён, но обработка не завершена", "Match saved, post-processing incomplete", "История сохранена. Не все дополнительные операции завершились.", "History was saved. Some additional operations did not complete."),
    "csv_error": ("warning", "CSV не обновлены", "CSV files not updated", "Локальная история остаётся в базе. Проверь доступ к файлам.", "Local history remains in the database. Check file access."),
    "references_saved": ("success", "Эталоны перков обновлены", "Perk references updated", "Новые эталоны доступны для распознавания.", "New references are available for recognition."),
    "references_error": ("warning", "Не удалось обновить эталоны", "Perk reference update failed", "Проверь исходные файлы и доступ к папке эталонов.", "Check the source files and reference folder access."),
    "sync_unconfigured": ("info", "Google Sheets не подключён", "Google Sheets not connected", "CSV сохранены локально. Подключение можно настроить в приложении.", "CSV files are stored locally. You can connect Google Sheets in settings."),
    "sync_success": ("success", "Google Sheets: синхронизация завершена", "Google Sheets: sync completed", "Операция синхронизации завершилась.", "The synchronization operation completed."),
    "sync_error": ("error", "Google Sheets: ошибка синхронизации", "Google Sheets: sync failed", "История сохранена локально. Проверь подключение и настройки.", "History is stored locally. Check your connection and settings."),
    "update_available": ("info", "Доступна версия {version}", "Version {version} available", "Проверь обновления, чтобы установить новую версию.", "Check for updates to install the new version."),
    "update_current": ("success", "Установлена последняя версия", "You are up to date", "Обновления не найдены.", "No update was found."),
    "update_error": ("error", "Не удалось обновить приложение", "Update failed", "Проверь подключение или повтори проверку обновлений.", "Check your connection or check for updates again."),
    "update_ready": ("success", "Установщик загружен", "Installer downloaded", "Приложение будет закрыто для установки.", "The app will close for installation."),
    "catalog_updated": ("success", "Каталоги обновлены", "Catalogs updated", "Новые названия доступны при следующем запуске.", "New names will be available next time you launch the app."),
    "catalog_current": ("success", "Каталоги актуальны", "Catalogs are up to date", "Обновления не найдены.", "No updates found."),
    "catalog_error": ("warning", "Не удалось обновить каталоги", "Catalog update failed", "Сохранён текущий каталог. Повтори проверку позже.", "The current catalog was retained. Try again later."),
    "settings_saved": ("success", "Настройки сохранены", "Settings saved", "Изменения применены.", "Changes have been applied."),
    "export_success": ("success", "ZIP-архив сохранён", "ZIP archive saved", "Выбранные данные экспортированы.", "Selected data was exported."),
    "export_error": ("error", "Ошибка экспорта", "Export failed", "Проверь место сохранения и доступ к файлам.", "Check the destination and file access."),
    "import_success": ("success", "Импорт завершён", "Import completed", "Добавлено матчей: {added}. Уже существовали: {duplicates}. Хронологий: {timelines}.", "Matches added: {added}. Already present: {duplicates}. Timelines: {timelines}."),
    "import_error": ("error", "Ошибка импорта", "Import failed", "Проверь ZIP-архив и доступ к файлам.", "Check the ZIP archive and file access."),
    "f9_error": ("warning", "F9 недоступна", "F9 unavailable", "Горячая клавиша может быть занята другой программой.", "Another program may be using the hotkey."),
    "map_hotkey_error": ("warning", "Клавиша карты недоступна", "Map shortcut unavailable", "Ctrl+Alt+M и Ctrl+Alt+F11 могут быть заняты. Если F10 доступна, она скрывает все оверлеи.", "Ctrl+Alt+M and Ctrl+Alt+F11 may both be in use. If available, F10 hides all overlays."),
    "f10_error": ("warning", "F10 недоступна", "F10 unavailable", "Горячая клавиша оверлеев может быть занята.", "Another program may be using the overlay hotkey."),
}


def safe_params(code, params):
    if code == "update_available":
        v = params.get("version")
        if not isinstance(v, str) or not re.fullmatch(r"v?\d+\.\d+\.\d+", v):
            raise ValueError("Invalid version")
        return {"version": v.lstrip("v")}
    if code == "import_success":
        return {k: min(10**9, max(0, v)) if type(v := params.get(k)) is int else 0
                for k in ("added", "duplicates", "timelines")}
    return {}


@dataclass(frozen=True)
class Notice:
    id: str
    code: str
    at: float
    read: bool
    count: int
    params: dict

    @property
    def level(self): return EVENTS[self.code][0]

    def text(self, language):
        _, ru, en, detail_ru, detail_en = EVENTS[self.code]
        return ((ru if language=="ru" else en).format(**self.params),
                (detail_ru if language=="ru" else detail_en).format(**self.params))

    def date(self):
        return datetime.fromtimestamp(self.at).strftime("%d.%m.%Y %H:%M")


class Notifications:
    def __init__(self, path=None, *, clock=time.time):
        self.path=Path(path) if path is not None else None
        self.clock=clock;self.items=[];self.error=False
        self._load()

    def _load(self):
        if self.path is None:return
        try:
            if self.path.stat().st_size>512*1024:raise ValueError("Notification file too large")
            raw=json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(raw,list):raise ValueError("Invalid notification file")
            seen=set()
            for r in raw[:LIMIT]:
                if not isinstance(r,dict):continue
                try:
                    code=r["code"];ident=r["id"];at=r["at"]
                    if code not in EVENTS or not isinstance(ident,str) or not re.fullmatch(r"[0-9a-f]{32}",ident) or ident in seen:continue
                    if type(at) not in (int,float) or not 0<=at<=4102444800:continue
                    if type(r["read"]) is not bool or type(r["count"]) is not int or not 1<=r["count"]<=10**9:continue
                    if not isinstance(r["params"],dict):continue
                    self.items.append(Notice(ident,code,at,r["read"],r["count"],safe_params(code,r["params"])));seen.add(ident)
                except (KeyError,ValueError,TypeError):continue
            self.items.sort(key=lambda n:n.at,reverse=True)
        except FileNotFoundError:pass
        except (OSError,ValueError,TypeError,RecursionError):self.error=True

    def _save(self):
        if self.path is None:return
        name=None
        try:
            self.path.parent.mkdir(parents=True,exist_ok=True)
            fd,name=tempfile.mkstemp(dir=self.path.parent,suffix=".tmp")
            with os.fdopen(fd,"w",encoding="utf-8") as f:
                json.dump([asdict(n) for n in self.items],f,ensure_ascii=False,allow_nan=False)
            os.replace(name,self.path);self.error=False
        except OSError:self.error=True
        finally:
            if name is not None:
                try:Path(name).unlink(missing_ok=True)
                except OSError:pass

    @property
    def unread(self):return sum(not n.read for n in self.items)

    def post(self, code, **params):
        if code not in EVENTS:return False
        params=safe_params(code,params);now=self.clock()
        if code=="update_available" and any(n.code==code and n.params==params for n in self.items):return False
        # Only repeated warnings/errors coalesce; each actual match save remains visible.
        if EVENTS[code][0] in ("error","warning"):
            for i,n in enumerate(self.items):
                if n.code==code and n.params==params and 0<=now-n.at<60:
                    self.items.pop(i);self.items.insert(0,replace(n,at=now,read=False,count=min(10**9,n.count+1)))
                    self._save();return True
        self.items.insert(0,Notice(uuid.uuid4().hex,code,now,False,1,params))
        del self.items[LIMIT:];self._save();return True

    def mark_read(self, ident=None):
        self.items=[replace(n,read=True) if ident is None or n.id==ident else n for n in self.items]
        self._save()

    def clear(self):
        self.items=[];self._save()

    def filtered(self, mode="all"):
        if mode=="unread":return [n for n in self.items if not n.read]
        if mode=="errors":return [n for n in self.items if n.level in ("error","warning")]
        return list(self.items)
