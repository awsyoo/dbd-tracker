# Twitch lobby badges / Стримеры Twitch

Off by default. Only visible nicknames inside the calibrated lobby regions are
processed. Use the separate nickname templates for the two roles. The private-lobby roster on the right is never used. The program does
not read game memory, open streams, interact with matchmaking or store lobby
screenshots. Matching channels are not verified player identities.

## Quick start without an account

1. Open **Overlays → Streamers** and select **DecAPI · no sign-in** (default).
2. Select **Test connection** to look up the public TwitchDev channel, then
   enable detection. No Twitch account, tokens or registration required.
3. Calibrate the appropriate **Killer lobby** or **Survivor lobby** template, then enter that lobby. A spinner denotes a pending check, × no channel found, gray dash offline,
   red TV live and red TV~ cached live. The badges are centered above the saved nickname rectangles. A question mark indicates uncertainty, not a verified identity.

DecAPI caches uptime for up to five minutes, so this mode cannot guarantee an
instantaneous live/offline transition. Initial network lookups may take several
seconds; channel existence and statuses are temporarily cached in memory.
[DecAPI documentation](https://docs.decapi.me/) and
[cache policy](https://docs.decapi.me/cached-endpoints).
The optional Heatsync mode attempts the documented public batch
endpoint and falls back to DecAPI on refusal or outage; access denials are not
bypassed. A conservative shared local budget of 70 DecAPI requests per minute
reduces load under its published 100/minute/IP limit. External status may be
unknown: no negative status is inferred from a network failure.

**Privacy:** Only while the module is enabled in an identified killer or survivor lobby, the
selected external provider receives visible, non-anonymous nickname variants.
The connection test sends only the fixed public test channel. Switching provider
disables detection until the user enables it again. No account credentials are
sent to public providers.

## Optional official Twitch API setup

1. Register a Twitch application at https://dev.twitch.tv/console/apps (Twitch
   account with 2FA, client type **Public**, OAuth redirect URL
   **http://localhost:3000**). Until an official DBD Tracker Client ID is provided,
   use your own application's Client ID.
2. In DBD Tracker, open **Overlays → Streamers**. Enter the public Client ID,
   select your game language and save. Never paste an OAuth token or client secret.
3. Select **Connect Twitch**, authorize in the browser, return to the application
   and enable detection. No permissions for private data are requested.
4. Enter either calibrated lobby in borderless/windowed mode. F10 hides all overlays.
   Badges follow recognized names, with two agreeing reads required before a lookup.

The calibrated lobby gate confirms several readable nicknames and checks the
own nickname for the survivor role. Missing or clipped slots do not block the
other readable players. Recalibrate after changes to the HUD or resolution.
Russian OCR needs the local Cyrillic model already used by the map
module. Capture is local and only takes place in the foreground game window;
the lookup sends recognized non-anonymous nickname variants to Twitch. Positive channel candidates and check timestamps may be retained locally for players already in saved match history; full lobby logs and live-status histories are not persisted. OAuth credentials are kept in
Windows Credential Manager. Disconnect removes local credentials.

Each name is checked once per continuous lobby visit. New names are checked as soon
as recognition stabilizes; three missed lobby frames confirm departure. A new visit
requests a fresh lookup, subject to provider limits. The status is the result at lookup time,
not a continuous live monitor.
A question mark indicates an unadvertised or ambiguous channel match.
Channel status may be delayed by the Twitch service itself.

## Быстрый запуск без аккаунта

1. Открой **Оверлеи → Стримеры**, оставь DecAPI (по умолчанию).
2. Нажми «Проверить подключение», затем включи определение стримеров.
3. Настрой шаблон лобби нужной роли в разделе «Калибровка» и войди в лобби. Индикатор ожидания появляется сразу после распознавания.
   × означает, что канал не найден; серый прочерк — офлайн, красный TV — эфир,
   красный TV~ — эфир по кэшированным данным. Анонимы помечаются отдельно.
   Статус может запаздывать до пяти минут, а первый сетевой поиск занимает
   несколько секунд. Знак вопроса обозначает неопределённость.

Heatsync доступен с переходом на DecAPI при ошибках.
Проверка существования и статус каналов ограничены по частоте; неизвестный
результат не считается офлайн. Видимые ники отправляются выбранному внешнему
сервису только после включения модуля. При смене источника нужно включить
модуль повторно. Никакие токены не отправляются в сторонние сервисы.

## Необязательная настройка официального Twitch API

1. В [консоли Twitch](https://dev.twitch.tv/console/apps) создай приложение с
   типом клиента **Public** и адресом **http://localhost:3000**. Нужна включённая
   двухфакторная авторизация Twitch. Пока официальный Client ID трекера не задан,
   используй Client ID своего приложения.
2. Открой **Оверлеи → Стримеры**, введи Client ID, выбери язык игры, сохрани.
   Секретный ключ и токены вводить не нужно.
3. Нажми «Подключить Twitch», подтверди авторизацию в браузере, включи модуль.
4. Войди в откалиброванное лобби любой роли. F10 скрывает все оверлеи.

Отметки показывают статус совпадающего публичного канала, а не подтверждённую
личность игрока. Поиск не проводится по анонимным именам, трансляции не
открываются. Для проверки отправляются только варианты видимого ника в Twitch.
Найденные варианты каналов и время проверки могут сохраняться локально для игроков из записанной истории матчей; полный журнал лобби не записывается. Токены находятся в диспетчере учётных данных
Windows. «Отключить» удаляет локальные токены.

Распознавание зависит от точности калибровки: возможны пропуски при другом масштабе HUD,
смене оформления игры и перекрытии подписей. Для русского языка требуется
локальная кириллическая OCR-модель из модуля карт. Нет гарантии точного
сопоставления игровых ников с Twitch и мгновенности данных API.

The Lobby activity panel shows recognized names, status icons, hover details, the
latest scan time and the reason detection is waiting. It retains the last snapshot
in memory when switching away from the game; no lobby logs are saved to disk.

Журнал лобби показывает распознанные ники, этап проверки, подсказки, время кадра
и причину ожидания. При переключении из игры последний снимок журнала остаётся
в памяти, на диск данные не записываются.

Начиная с 0.8.3 сетевой запрос выполняется один раз за непрерывное присутствие в лобби.
Выход игрока подтверждается повторными наблюдениями; остальные ники повторно не проверяются.
Число в скобках обозначает количество ранее сохранённых матчей с таким ником, независимо
от роли. Статус эфира фиксируется на момент проверки, а DecAPI может дополнительно кэшировать его.
См. [Privacy policy](../PRIVACY.md) / [Политика конфиденциальности](../PRIVACY.ru.md).

В журнале каналы с обнаруженной трансляцией можно открыть в браузере нажатием на ссылку
@канала, ник или TV. Офлайн и неоднозначные результаты не создают ссылку на эфир.
Подсказки показываются возле курсора на текущем мониторе.

В 0.8.5 добавлено лобби выживших: в нём проверяется верхняя область подписей и наличие собственного ника. Поиск Twitch и количество встреч работают для остальных игроков так же, как в лобби убийцы.

[Calibration guide / Калибровка](calibration.md).
