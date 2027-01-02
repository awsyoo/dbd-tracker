# Calibration

Open **Calibration** in the desktop app. Capture the game client after three seconds or load an authorized screenshot of the client alone (no desktop, window borders or other monitors). Select a template, drag it into position, scale it proportionally with the wheel or numeric field, check crop previews and save. All templates are resolution-specific.

| Template | What it enables |
|---|---|
| Scoreboard | 39 fields for automatic recording and F9 review |
| Killer lobby | Four visible nickname regions for Twitch |
| Survivor lobby | Four nickname regions, including your own name for role confirmation |
| Match HUD | Shared by both roles: portraits/statuses and objectives, live log and timers |
| Map intro | Map name at the start of the match |
| Map TAB | Map name in match details, while TAB is open |

The four amber activity rectangles are attached to the portrait geometry and follow its transform. Their placement is estimated from an actual survivor HUD screenshot; verify against your own game. Existing saved HUD transforms remain valid. Each lobby rectangle can be moved/resized independently; In the HUD selector, Generator count, Exit icon and Hatch icon can each be dragged and saved independently; the portraits and other objective areas do not move. Notifications and the collapse bar have fixed normalized regions and require a saved HUD template. Only the saved recognition crops are analyzed; no scale/position search outside them. Recalibrate after changing resolution, HUD scale or layout. A missing template disables its corresponding recognition, not the rest of the app.

Map recognition is independent of map artwork. TAB does not clear the active match or its journal; the confirmed map is prefilled in the F9 review. For overlays use windowed fullscreen. Ctrl+Alt+M (fallback Ctrl+Alt+F11) toggles just the map; F10 toggles all overlays. The caption above the map lists successfully registered keys.

Coordinates and source resolution are stored in `data/template-calibration.json` in the app data directory. Updating the application preserves this file and match history. Old independent rectangle calibration files are not automatically converted.

# Калибровка

Открой **Калибровка**. Выбери шаблон, сделай снимок игрового клиента через три секунды или загрузи свой снимок без рабочего стола, рамок окна и других мониторов. Перетащи шаблон, измени общий масштаб колёсиком или числовым полем, проверь вырезанные области и сохрани.

| Шаблон | Назначение |
|---|---|
| Итоговая таблица | 39 полей автозаписи и проверки F9 |
| Лобби убийцы | Четыре области ников для Twitch |
| Лобби выживших | Четыре области ников, включая свой для подтверждения роли |
| HUD матча | Общий для обеих ролей: портреты, состояния, цели, журнал и таймеры |
| Карта в начале матча | Название карты при загрузке матча |
| Карта при TAB | Название карты в меню матча |

Четыре жёлтые области действий привязаны к портретам и перемещаются вместе с общим шаблоном. Геометрия оценена по снимку HUD выжившего; проверьте на своём экране. Старые сохранённые калибровки остаются действительными. Прямоугольники ников можно менять независимо. В списке HUD можно выбрать «Количество генераторов», «Значок выхода» или «Значок люка», переместить и сохранить каждую область отдельно. Портреты и остальные области целей не смещаются. Области уведомлений и полосы коллапса фиксированы относительно разрешения и требуют сохранённого шаблона HUD. Анализ выполняется только в утверждённых областях, без автоматического перебора положения и масштаба. При изменении разрешения, масштаба HUD или компоновки повтори калибровку. Без шаблона отключается только соответствующее распознавание.

Карта определяется независимо от наличия изображений. TAB не сбрасывает матч и журнал; подтверждённое название подставляется при F9. Для оверлеев используй полноэкранный оконный режим. Ctrl+Alt+M (резервное Ctrl+Alt+F11) скрывает только карту, F10 управляет всеми оверлеями. Над картой отображаются зарегистрированные сочетания.

Координаты и исходное разрешение сохраняются в `data/template-calibration.json` внутри каталога данных. Обновление сохраняет этот файл и историю матчей. Прежние отдельные области автоматически не преобразуются.
