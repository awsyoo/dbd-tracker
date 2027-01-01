"""Shared lobby control vocabulary and regions for game phase and Twitch OCR."""
READY_BOX=(.758,.902,.84,.934)
READY_WIDE=(.75,.90,.89,.95)
BACK_BOX=(.052,.925,.084,.960)
BACK_WIDE=(.043,.924,.119,.963)
BACK_LEGACY=(.035,.915,.14,.98)
PROFILE_NICK_BOX=(.83,.06,.91,.09)
READY_WORDS=frozenset(("ready","unready","notready","готов","готово","неготов","неготово"))
BACK_WORDS=frozenset(("back","backesc","назад","назадesc","esc"))
MENU_WORDS=frozenset(("play","играть","найтиматч"))
SEARCH_WORDS=frozenset(("поискигры","searchingformatch"))
LOADING_WORDS=frozenset(("loading","loadingmatch","загрузка","загрузкаматча"))
CONTROL_WORDS=READY_WORDS|MENU_WORDS|SEARCH_WORDS|LOADING_WORDS
