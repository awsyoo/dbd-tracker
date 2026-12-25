# Twitch lobby badges / Стримеры Twitch

Experimental, off by default. Only visible floating labels above the survivors are
processed. The private-lobby roster on the right is never used. The program does
not read game memory, open streams, interact with matchmaking or store lobby
screenshots. Matching channels are not verified player identities.

## Setup

1. Register a Twitch application at https://dev.twitch.tv/console/apps (Twitch
   account with 2FA, client type **Public**, OAuth redirect URL
   **http://localhost:3000**). Until an official DBD Tracker Client ID is provided,
   use your own application's Client ID.
2. In DBD Tracker, open **Overlays → Streamers**. Enter the public Client ID,
   select your game language and save. Never paste an OAuth token or client secret.
3. Select **Connect Twitch**, authorize in the browser, return to the application
   and enable detection. No permissions for private data are requested.
4. Enter a killer lobby in borderless/windowed mode. F10 hides all overlays.
   Badges follow recognized names, with two agreeing reads required before a lookup.

The current build uses an experimental visual gate for the killer lobby button
and the visible Ready/Back controls. A different HUD scale or game update may
prevent recognition; it intentionally does not guess when these indicators are
missing. Russian OCR needs the local Cyrillic model already used by the map
module. Capture is local and only takes place in the foreground game window;
the lookup sends recognized non-anonymous nickname variants to Twitch. No lobby
identities or stream metadata are persisted. OAuth credentials are kept in
Windows Credential Manager. Disconnect removes local credentials.

Twitch status is checked about every 10 seconds; new names are checked as soon
as recognition stabilizes. API outages and limits clear status and back off.
A question mark indicates an unadvertised or ambiguous channel match.
Channel status may be delayed by the Twitch service itself.

## Настройка

1. В [консоли Twitch](https://dev.twitch.tv/console/apps) создай приложение с
   типом клиента **Public** и адресом **http://localhost:3000**. Нужна включённая
   двухфакторная авторизация Twitch. Пока официальный Client ID трекера не задан,
   используй Client ID своего приложения.
2. Открой **Оверлеи → Стримеры**, введи Client ID, выбери язык игры, сохрани.
   Секретный ключ и токены вводить не нужно.
3. Нажми «Подключить Twitch», подтверди авторизацию в браузере, включи модуль.
4. Войди в обычное лобби убийцы. F10 скрывает все оверлеи.

Отметки показывают статус совпадающего публичного канала, а не подтверждённую
личность игрока. Поиск не проводится по анонимным именам, трансляции не
открываются. Для проверки отправляются только варианты видимого ника в Twitch.
Данные лобби не записываются; токены находятся в диспетчере учётных данных
Windows. «Отключить» удаляет локальные токены.

Распознавание экспериментальное: возможны пропуски при другом масштабе HUD,
смене оформления игры и перекрытии подписей. Для русского языка требуется
локальная кириллическая OCR-модель из модуля карт. Нет гарантии точного
сопоставления игровых ников с Twitch и мгновенности данных API.
