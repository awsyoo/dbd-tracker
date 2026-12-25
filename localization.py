"""Desktop translations only. Stored values and Google Sheets schema stay stable."""
from __future__ import annotations

EN = {
    "Тестовый матч": "Test match",
    "Попробуй изменить ники, исходы и перки, затем нажми «Пробное сохранение».": "Try editing nicknames, outcomes and perks, then press Test save.",
    "DBD Tracker · Тестовый матч": "DBD Tracker · Test match",
    "ТЕСТОВЫЙ РЕЖИМ: данные не сохраняются и не отправляются в Google Sheets.": "TEST MODE: data is not saved or sent to Google Sheets.",
    "Открыт тестовый матч. Игра не требуется.": "Test match open. No game required.",
    "Пробное сохранение (Ctrl+Enter)": "Test save (Ctrl+Enter)",
    "Тест завершён. Данные не сохранены.": "Test completed. No data saved.",
    "Тестовый матч закрыт. Данные не сохранены.": "Test match closed. No data saved.",
    "Ошибка открытия тестового матча: ": "Could not open test match: ",

    "DBD Tracker · Настройки / Settings": "DBD Tracker · Settings",
    "Твой ник в игре / Your in-game nickname": "Your in-game nickname",
    "Google Sheets (необязательно / optional)": "Google Sheets (optional)",
    "Ссылка на отдельную таблицу / Spreadsheet URL": "Dedicated spreadsheet URL",
    "JSON сервисного аккаунта / Service account JSON": "Service account JSON",
    "Выбрать / Browse": "Browse",
    "Оставь Google Sheets пустым для локального режима.\nLeave Google Sheets empty for local-only use.": "Leave Google Sheets empty for local-only use.",
    "Сохранить / Save": "Save",
    "Отмена / Cancel": "Cancel",
    "Нет совпадений": "No matches",
    "Готов. После матча нажми F9 на экране MATCH SCOREBOARD.": "Ready. Press F9 on MATCH SCOREBOARD after a match.",
    "Эталоны перков": "Perk references",
    "Выбери источник эталонов.\nДа: ZIP-файл; Нет: папка с PNG.\nИмпорт не изменяет файлы игры.": "Choose a reference source.\nYes: ZIP file; No: PNG folder.\nImport does not change game files.",
    "Импорт эталонов перков...": "Importing perk references...",
    "Сохранение...": "Saving...",
    "DBD Tracker · Проверка матча": "DBD Tracker · Review match",
    "Дождись завершения текущей операции.": "Wait for the current operation to finish.",
    "Перки: {count} эталонов; импорт необязателен.": "Perks: {count} references; import is optional.",
    "Синхронизация...": "Synchronizing...",
    "Этот матч уже сохранён; итог обновлён при наличии новых данных. ": "This match was already saved; new results were merged. ",
    "Своя роль не определена. ": "Your role is unknown. ",
    "Фрагмент": "Screenshot",
    "Персонаж": "Character",
    "Ник": "Nickname",
    "Очки": "Score",
    "Исход": "Outcome",
    "Статус": "Status",
    "Примечание": "Note",
    "Матч отменён. Можно повторить F9.": "Match cancelled. Press F9 to try again.",
    "F9 • поиск окна DBD • локальная обработка": "F9 · find DBD window · local recognition",
    "Открыть CSV": "Open CSV",
    "Настройки сохранены. Можно продолжать играть.": "Settings saved. You can continue playing.",
    "Настройки": "Settings",
    "Эталонов перков: {count}; добавлено вариантов: {added}. Не сопоставлено файлов: {unmapped}.": "Perk references: {count}; new variants: {added}. Unmatched files: {unmapped}.",
    "Перки: {count} эталонов.": "Perks: {count} references.",
    "Синхронизировать": "Sync",
    "Матч сохранён: участников {participants}, ников {named}. ": "Match saved: {participants} participants, {named} nicknames. ",
    "Перков определено: {count}/20. ": "Perks recognized: {count}/20. ",
    "персонаж": "character",
    "ник": "nickname",
    "очки": "score",
    "исход": "outcome",
    "свой игрок": "your player",
    "Не удалось зарегистрировать F9. Возможно, клавиша уже занята.": "Could not register F9. The key may already be in use.",
    "Ошибка импорта эталонов: ": "Reference import failed: ",
    " Эталоны не удалось сохранить локально. ": " Local references could not be saved. ",
    "Проверь ники, исходы и перки. Исправь нужные поля и нажми «Сохранить».": "Review nicknames, outcomes and perks. Correct the fields and press Save.",
    "  НЕ РАСПОЗНАНО  ": "  NOT RECOGNIZED  ",
    "  ПРОВЕРИТЬ  ": "  CHECK  ",
    "Сохранение доступно всегда. Анонимы сохраняются без ника.": "Saving is always available. Anonymous players have no recorded nickname.",
    "Сохранить (Ctrl+Enter)": "Save (Ctrl+Enter)",
    "Отмена": "Cancel",
    "Распознавание... Можно выйти из итоговой таблицы.": "Recognizing... You can leave the scoreboard.",
    "Ошибка сохранения: ": "Save failed: ",
    "Ошибка распознавания: ": "Recognition failed: ",
    "Синхронизация не удалась. Данные в SQLite сохранены; повтори позже. ": "Sync failed. Data is saved locally in SQLite; try again later. ",
    "Проверь: ": "Check: ",
    "Игрок": "Player", "Я": "Me", "Аноним": "Anonymous", "Бот": "Bot", "Пропустить": "Skip",
    "Не определён": "Unknown", "Побег": "Escaped", "Погиб": "Died", "Выход": "Disconnected",
    "Не распознан": "Unrecognized", "Нет перка": "No perk", "Не записан": "Not recorded",
    "Google Sheets не подключён; CSV сохранены локально.": "Google Sheets is not connected; CSV saved locally.",
    "Локальная база пуста. Google Таблица не изменена.": "Local history is empty. Google Sheets was not changed.",
    "Google Таблица обновлена.": "Google Sheets updated.",
    "Укажи ID или ссылку на Google Таблицу (docs.google.com).": "Enter a Google spreadsheet ID or URL (docs.google.com).",
    "Файл настроек должен содержать JSON-объект.": "The settings file must contain a JSON object.",
    "Сначала запусти трекер и укажи свой ник.": "Start the tracker and enter your nickname first.",
    "Укажи свой ник из итоговой таблицы игры.": "Enter your nickname as shown on the scoreboard.",
    "Выбери файл JSON сервисного аккаунта для Google Sheets.": "Select a Google Sheets service account JSON key.",
    "Выбранный JSON не является ключом сервисного аккаунта.": "The selected JSON is not a service account key.",
    "Выбери ZIP или папку с эталонными PNG.": "Choose a ZIP or folder containing reference PNGs.",
    "Не найден MATCH SCOREBOARD. Открой итоговую таблицу после завершения матча.": "MATCH SCOREBOARD not found. Open the post-match scoreboard.",
    "Выбери ключ сервисного аккаунта в настройках.": "Select a service account key in Settings.",
    "В целевой вкладке уже есть другие данные. Используй отдельную таблицу.": "The target sheet contains other data. Use a dedicated spreadsheet.",
    "В Google Таблице есть матчи, отсутствующие в локальной базе. Восстанови свою базу или используй новую таблицу.": "Google Sheets contains matches missing from the local history. Restore your database or use a new spreadsheet.",
    "Автоматически проверять обновления": "Automatically check for updates",
    "Обновления": "Updates",
    "Проверка обновлений...": "Checking for updates...",
    "Установлена последняя версия.": "You have the latest version.",
    "Доступна версия {tag}. Установить и перезапустить трекер?": "Version {tag} is available. Install it and restart the tracker?",
    "Новая версия доступна.": "A new version is available.",
    "Обновление не удалось: ": "Update failed: ",
    "Для обновления из приложения установи трекер через git clone.": "To update from the app, install the tracker using git clone.",
}


def language_of(config):
    return "ru" if config.get("language") == "ru" else "en"


def translate(language, text):
    if language != "en":
        # Old settings labels were bilingual; Russian still gets Russian.
        return {
            "DBD Tracker · Настройки / Settings":"DBD Tracker · Настройки",
            "Твой ник в игре / Your in-game nickname":"Твой ник в игре",
            "Google Sheets (необязательно / optional)":"Google Sheets (необязательно)",
            "Ссылка на отдельную таблицу / Spreadsheet URL":"Ссылка на отдельную таблицу",
            "JSON сервисного аккаунта / Service account JSON":"JSON сервисного аккаунта",
            "Выбрать / Browse":"Выбрать",
            "Сохранить / Save":"Сохранить",
            "Отмена / Cancel":"Отмена",
            "Оставь Google Sheets пустым для локального режима.\nLeave Google Sheets empty for local-only use.":"Оставь Google Sheets пустым для локального режима.",
        }.get(text,text)
    if text in EN:
        return EN[text]
    if text.startswith("Не найдено видимое окно DBD."):
        return "No visible DBD window found. Keep the game open. Active window: " + text.split("Активное окно: ",1)[-1]
    if text.startswith("Нужен экран 16:9, получено "):
        return "A 16:9 scoreboard is required; received " + text.split("получено ",1)[-1].split(".",1)[0] + ". Check the game resolution."
    return text
