from string import Formatter

from .db import Database

DEFAULT_TEXTS = {
    "btn_join": "🎉 Участвовать",
    "result_message": (
        "🏁 Розыгрыш «{title}» завершён!\n"
        "Приз: {prize}\n"
        "Участников: {count}\n"
        "\n"
        "{winners}"
    ),
    "result_winners_header": "🏆 Победители:",
    "result_no_winners": "Победителей нет: все участники отписаны от канала или выиграли предыдущий розыгрыш.",
    "result_no_participants": "Никто не участвовал.",
    "selftest_channel_msg": "🧪 Тест Rozugrush: отправка сообщений в канал работает.",
    "join_inactive": "Розыгрыш уже не активен.",
    "join_subscribe": "Чтобы участвовать, подпишитесь на канал и нажмите «Участвовать» ещё раз.",
    "join_ok": "✅ Вы участвуете! Участников: {count}",
    "join_already": "Вы уже участвуете. Участников: {count}",
    "prize_dm": "🎉 Поздравляем! Вы победили в розыгрыше «{title}». На ваш баланс начислено {amount}.",
    "test_dm": "🧪 Тест Rozugrush: на ваш баланс начислено {amount}.",
    "bedolaga_prize_description": "Приз в розыгрыше #{id} «{title}»",
    "bedolaga_test_description": "Rozugrush /test",
    "admin_unissued_header": (
        "⚠️ Приз на баланс не выдан автоматически — розыгрыш #{id} «{title}».\n"
        "Начисли вручную в Bedolaga по {amount}:"
    ),
    "admin_unissued_line": "• {contact} (id {user_id}) — {reason}",
    "unissued_reason_not_found": "не найден в Bedolaga",
    "unissued_reason_error": "ошибка API",
    "prize_status_issued": "✅ выдано",
    "prize_status_not_found": "❌ не найден в Bedolaga",
    "prize_status_error": "⚠️ ошибка выдачи",
    "prize_status_pending": "🕒 ожидает выдачи",
    "prizes_all_issued": "Все призы выданы ✅",
    "prizes_retry_fail": "Не выдано: {count}. Контакты отправлены в личку.",
    "card_prize_line": "Приз: {contact} — {status}",
    "card_balance_prize": "Приз на баланс: {amount}",
    "confirm_balance": "Приз на баланс: {amount}",
    "q_balance": "Приз на баланс Bedolaga в ₽ (0 — нет)?",
    "err_balance": "Нужно число ≥ 0, например 100 или 0.",
    "err_bedolaga_unset": "Bedolaga не настроен (BEDOLAGA_URL и BEDOLAGA_API_KEY в .env). Введи 0 или настрой интеграцию.",
    "alert_bedolaga_unset": "Bedolaga не настроен (.env).",
    "alert_no_balance_prize": "У розыгрыша нет приза на баланс.",
    "btn_retry_prizes": "🔁 Выдать невыданные",
    "btn_repeat": "🔁 Повторить (финиш через 1 мин)",
    "repeat_created": "🔁 Повтор создан: публикация сразу, финиш через 1 минуту.",
    "selftest_header": "🧪 Тест Rozugrush:",
    "selftest_channel_ok": "✅ Отправка сообщений в канал",
    "selftest_channel_not_deleted": "⚠️ Тестовое сообщение не удалено (нет права удаления)",
    "selftest_channel_fail": "❌ Отправка в канал: {error}",
    "selftest_sub_ok": "✅ Проверка подписки (твой статус: {status})",
    "selftest_sub_fail": "❌ Проверка подписки: {error}",
    "selftest_no_bedolaga": "⚪ Bedolaga не настроен (BEDOLAGA_URL / BEDOLAGA_API_KEY в .env)",
    "selftest_health_ok": "✅ Bedolaga /health: {status}",
    "selftest_health_fail": "❌ Bedolaga /health: {error}",
    "selftest_lookup_fail": "❌ Поиск тебя в Bedolaga: {error}",
    "selftest_not_found": "⚠️ Ты не найден в Bedolaga — запусти бота-магазина (/start)",
    "selftest_lookup_ok": "✅ Поиск в Bedolaga (твой id: {uid})",
    "selftest_topup_ok": "✅ Пополнение твоего баланса на {amount}",
    "selftest_topup_fail": "❌ Пополнение баланса: {error}",
    "err_test_format": "Формат: /test [сумма ₽] — сумма пополнения твоего баланса в Bedolaga (по умолчанию 1 ₽).",
    "menu_main": "🎛 Админ-меню розыгрышей. Выбери действие:",
    "help": "Команды:\n/start — меню\n/newgiveaway — создать розыгрыш\n/newpost — создать пост\n/newseries — создать серию (еженедельный розыгрыш)\n/admin — панель редактирования текстов\n/test [сумма ₽] — самопроверка: канал, подписка, Bedolaga, пополнение\n   твоего баланса (по умолчанию 1 ₽)\n/cancel — сбросить текущий диалог\n\nВремя вводится в формате ДД.ММ.ГГГГ ЧЧ:ММ (или «сейчас» для старта).",
    "btn_giveaways": "🎁 Розыгрыши",
    "btn_posts": "📝 Посты",
    "btn_new_giveaway": "➕ Новый розыгрыш",
    "btn_new_post": "✍️ Новый пост",
    "btn_series": "🔁 Серии (повторяющиеся)",
    "btn_cancel": "❌ Отмена",
    "btn_back": "⬅️ Назад",
    "btn_menu": "⬅️ Меню",
    "btn_to_list": "⬅️ К списку",
    "btn_new_m": "➕ Новый",
    "btn_new_f": "➕ Новая",
    "btn_cancel_giv": "❌ Отменить розыгрыш",
    "btn_link_post": "🔗 Привязать пост",
    "btn_pause": "⏸ Пауза",
    "btn_resume": "▶️ Возобновить",
    "btn_delete": "🗑 Удалить",
    "btn_create": "✅ Создать",
    "giv_list_title": "🎁 Розыгрыши:",
    "giv_list_empty": "Розыгрышей пока нет.",
    "post_list_title": "📝 Посты:",
    "post_list_empty": "Постов пока нет.",
    "series_list_title": "🔁 Серии — повторяющиеся розыгрыши:",
    "series_list_empty": "Серий пока нет.",
    "card_giv": (
        "🎁 Розыгрыш #{id}: {title}\n"
        "Приз: {prize}\n"
        "{balance_line}\n"
        "Победителей: {count}\n"
        "Старт: {start}\n"
        "Финиш: {end}\n"
        "Статус: {status}\n"
        "{post_line}\n"
        "{series_line}\n"
        "{participants_line}\n"
        "{prizes_block}"
    ),
    "card_post": "Пост: #{id}",
    "card_no_post": "Пост: не привязан",
    "card_series": "Серия: #{id}",
    "card_participants": "Участников: {count}",
    "status_scheduled": "🕒 запланирован",
    "status_active": "🟢 активен",
    "status_finished": "🏁 завершён",
    "status_cancelled": "❌ отменён",
    "card_series_view": (
        "🔁 Серия #{id}: {title}\n"
        "Приз: {prize}\n"
        "{balance_line}\n"
        "Победителей: {count}\n"
        "Повтор: {weekday} в {time} (еженедельно)\n"
        "Длительность: {hours} ч\n"
        "{post_line}\n"
        "Статус: {status}\n"
        "{next_run_line}"
    ),
    "series_active": "🟢 активна",
    "series_paused": "⏸ пауза",
    "card_next_run": "Ближайший запуск: {time}",
    "card_post_header": "📝 Пост #{id}{photo}",
    "photo_mark": " 🖼",
    "q_giv_title": "Название розыгрыша?",
    "q_prize": "Приз?",
    "q_winners": "Сколько победителей (число)?",
    "q_start": "Время старта (ДД.ММ.ГГГГ ЧЧ:ММ или «сейчас»)?",
    "q_end": "Время финиша (ДД.ММ.ГГГГ ЧЧ:ММ)?",
    "q_post_pick": "Какой пост привязать к розыгрышу?",
    "q_post_text": "Текст поста?",
    "q_post_photo": "Пришли фото для поста или напиши «пропустить».",
    "q_no_posts_create": "Постов пока нет — создадим первый. Текст поста?",
    "q_series_title": "Название серии (повторяющегося розыгрыша)?",
    "q_weekday": "День недели старта?",
    "q_series_time": "Время старта (ЧЧ:ММ)?",
    "q_duration": "Длительность розыгрыша в часах (1–168)?",
    "q_series_post_pick": "Какой пост привязать к серии?",
    "q_new_post_text": "Текст нового поста?",
    "q_link_post": "Какой пост привязать?",
    "err_number": "Нужно целое число ≥ 1.",
    "err_start_format": "Не понял формат. Пример: 25.12.2026 18:00 или «сейчас».",
    "err_end_format": "Не понял формат. Пример: 26.12.2026 18:00.",
    "err_end_before_start": "Финиш должен быть позже старта.",
    "err_time_format": "Не понял формат. Пример: 18:00.",
    "err_duration": "Нужно целое число от 1 до 168 (неделя).",
    "err_photo": "Пришли фото или напиши «пропустить».",
    "confirm_giv": (
        "📋 Проверь розыгрыш:\n"
        "Название: {title}\n"
        "Приз: {prize}\n"
        "{balance_line}\n"
        "Победителей: {count}\n"
        "Старт: {start}\n"
        "Финиш: {end}\n"
        "Пост #{post}: {preview}"
    ),
    "confirm_series": (
        "📋 Проверь серию:\n"
        "Название: {title}\n"
        "Приз: {prize}\n"
        "{balance_line}\n"
        "Победителей: {count}\n"
        "Повтор: {weekday} в {time} (еженедельно)\n"
        "Длительность: {hours} ч\n"
        "Пост #{post}: {preview}"
    ),
    "giv_created": "✅ Розыгрыш #{id} создан и запланирован.",
    "post_created": "✅ Пост #{id} создан.",
    "series_created": "✅ Серия #{id} создана. Розыгрыши будут создаваться автоматически.",
    "giv_cancelled": "Розыгрыш отменён.",
    "post_linked": "Пост #{id} привязан.",
    "series_resumed": "Серия возобновлена.",
    "series_paused_msg": "Серия на паузе.",
    "series_deleted": "Серия удалена. Созданные розыгрыши доживут свой цикл.",
    "alert_not_found_giv": "Розыгрыш не найден.",
    "alert_not_found_post": "Пост не найден.",
    "alert_not_found_series": "Серия не найдена.",
    "alert_no_posts": "Сначала создай пост (/newpost).",
    "weekday_0": "Понедельник",
    "weekday_1": "Вторник",
    "weekday_2": "Среда",
    "weekday_3": "Четверг",
    "weekday_4": "Пятница",
    "weekday_5": "Суббота",
    "weekday_6": "Воскресенье",
    "weekday_short_0": "пн",
    "weekday_short_1": "вт",
    "weekday_short_2": "ср",
    "weekday_short_3": "чт",
    "weekday_short_4": "пт",
    "weekday_short_5": "сб",
    "weekday_short_6": "вс",
}

TEXT_GROUPS = {
    "📢 Канал": [
        "btn_join", "result_message", "result_winners_header",
        "result_no_winners", "result_no_participants", "selftest_channel_msg",
    ],
    "🙋 Участие": ["join_inactive", "join_subscribe", "join_ok", "join_already"],
    "💰 Призы": [
        "prize_dm", "test_dm", "bedolaga_prize_description", "bedolaga_test_description",
        "admin_unissued_header", "admin_unissued_line",
        "unissued_reason_not_found", "unissued_reason_error",
        "prize_status_issued", "prize_status_not_found", "prize_status_error",
        "prize_status_pending", "prizes_all_issued", "prizes_retry_fail",
        "card_prize_line", "card_balance_prize", "confirm_balance", "q_balance",
        "err_balance", "err_bedolaga_unset", "alert_bedolaga_unset",
        "alert_no_balance_prize", "btn_retry_prizes", "btn_repeat", "repeat_created",
    ],
    "🧪 /test": [
        "selftest_header", "selftest_channel_ok", "selftest_channel_not_deleted",
        "selftest_channel_fail", "selftest_sub_ok", "selftest_sub_fail",
        "selftest_no_bedolaga", "selftest_health_ok", "selftest_health_fail",
        "selftest_lookup_fail", "selftest_not_found", "selftest_lookup_ok",
        "selftest_topup_ok", "selftest_topup_fail", "err_test_format",
    ],
    "🛠 Админка": [
        "menu_main", "help", "btn_giveaways", "btn_posts", "btn_new_giveaway",
        "btn_new_post", "btn_series", "btn_cancel", "btn_back", "btn_menu",
        "btn_to_list", "btn_new_m", "btn_new_f", "btn_cancel_giv", "btn_link_post",
        "btn_pause", "btn_resume", "btn_delete", "btn_create",
        "giv_list_title", "giv_list_empty", "post_list_title", "post_list_empty",
        "series_list_title", "series_list_empty",
        "card_giv", "card_post", "card_no_post", "card_series", "card_participants",
        "status_scheduled", "status_active", "status_finished", "status_cancelled",
        "card_series_view", "series_active", "series_paused", "card_next_run",
        "card_post_header", "photo_mark",
        "q_giv_title", "q_prize", "q_winners", "q_start", "q_end", "q_post_pick",
        "q_post_text", "q_post_photo", "q_no_posts_create", "q_series_title",
        "q_weekday", "q_series_time", "q_duration", "q_series_post_pick",
        "q_new_post_text", "q_link_post",
        "err_number", "err_start_format", "err_end_format", "err_end_before_start",
        "err_time_format", "err_duration", "err_photo",
        "confirm_giv", "confirm_series",
        "giv_created", "post_created", "series_created", "giv_cancelled", "post_linked",
        "series_resumed", "series_paused_msg", "series_deleted",
        "alert_not_found_giv", "alert_not_found_post", "alert_not_found_series",
        "alert_no_posts",
        "weekday_0", "weekday_1", "weekday_2", "weekday_3", "weekday_4", "weekday_5",
        "weekday_6", "weekday_short_0", "weekday_short_1", "weekday_short_2",
        "weekday_short_3", "weekday_short_4", "weekday_short_5", "weekday_short_6",
    ],
}

TEXT_LABELS = {
    "btn_join": "Кнопка «Участвовать»",
    "result_message": "Итоги в канале (шаблон)",
    "result_winners_header": "Итоги: шапка победителей",
    "result_no_winners": "Итоги: нет победителей",
    "result_no_participants": "Итоги: никто не участвовал",
    "selftest_channel_msg": "Тестовое сообщение в канал",
    "join_inactive": "Ответ: розыгрыш не активен",
    "join_subscribe": "Ответ: подпишись на канал",
    "join_ok": "Ответ: вы участвуете",
    "join_already": "Ответ: уже участвуете",
    "prize_dm": "DM победителю о призе",
    "test_dm": "DM админу о /test-пополнении",
    "bedolaga_prize_description": "Bedolaga: описание приза",
    "bedolaga_test_description": "Bedolaga: описание /test",
    "admin_unissued_header": "Админу: приз не выдан (шапка + сумма)",
    "admin_unissued_line": "Админу: строка победителя",
    "unissued_reason_not_found": "Причина: не найден",
    "unissued_reason_error": "Причина: ошибка API",
    "prize_status_issued": "Статус приза: выдано",
    "prize_status_not_found": "Статус приза: не найден",
    "prize_status_error": "Статус приза: ошибка",
    "prize_status_pending": "Статус приза: ожидает",
    "prizes_all_issued": "Ответ: все призы выданы",
    "prizes_retry_fail": "Ответ: часть не выдана",
    "card_prize_line": "Карточка: строка приза",
    "card_balance_prize": "Карточка: приз на баланс",
    "confirm_balance": "Подтверждение: приз на баланс",
    "q_balance": "Вопрос: сумма на баланс",
    "err_balance": "Ошибка: сумма на баланс",
    "err_bedolaga_unset": "Ошибка: Bedolaga не настроен",
    "alert_bedolaga_unset": "Alert: Bedolaga не настроен",
    "alert_no_balance_prize": "Alert: нет приза на баланс",
    "btn_retry_prizes": "Кнопка: выдать невыданные",
    "btn_repeat": "Кнопка: повторить розыгрыш",
    "repeat_created": "Ответ: повтор создан",
    "selftest_header": "/test: шапка отчёта",
    "selftest_channel_ok": "/test: канал OK",
    "selftest_channel_not_deleted": "/test: сообщение не удалено",
    "selftest_channel_fail": "/test: канал ошибка",
    "selftest_sub_ok": "/test: подписка OK",
    "selftest_sub_fail": "/test: подписка ошибка",
    "selftest_no_bedolaga": "/test: Bedolaga не настроен",
    "selftest_health_ok": "/test: health OK",
    "selftest_health_fail": "/test: health ошибка",
    "selftest_lookup_fail": "/test: поиск ошибка",
    "selftest_not_found": "/test: не найден в Bedolaga",
    "selftest_lookup_ok": "/test: поиск OK",
    "selftest_topup_ok": "/test: пополнение OK",
    "selftest_topup_fail": "/test: пополнение ошибка",
    "err_test_format": "Ошибка: формат /test",
    "menu_main": "Главное меню",
    "help": "Справка /start",
    "btn_giveaways": "Кнопка: розыгрыши",
    "btn_posts": "Кнопка: посты",
    "btn_new_giveaway": "Кнопка: новый розыгрыш",
    "btn_new_post": "Кнопка: новый пост",
    "btn_series": "Кнопка: серии",
    "btn_cancel": "Кнопка: отмена",
    "btn_back": "Кнопка: назад",
    "btn_menu": "Кнопка: меню",
    "btn_to_list": "Кнопка: к списку",
    "btn_new_m": "Кнопка: новый (м.р.)",
    "btn_new_f": "Кнопка: новая (ж.р.)",
    "btn_cancel_giv": "Кнопка: отменить розыгрыш",
    "btn_link_post": "Кнопка: привязать пост",
    "btn_pause": "Кнопка: пауза",
    "btn_resume": "Кнопка: возобновить",
    "btn_delete": "Кнопка: удалить",
    "btn_create": "Кнопка: создать",
    "giv_list_title": "Список розыгрышей: шапка",
    "giv_list_empty": "Список розыгрышей: пусто",
    "post_list_title": "Список постов: шапка",
    "post_list_empty": "Список постов: пусто",
    "series_list_title": "Список серий: шапка",
    "series_list_empty": "Список серий: пусто",
    "card_giv": "Карточка розыгрыша (шаблон)",
    "card_post": "Карточка: пост",
    "card_no_post": "Карточка: пост не привязан",
    "card_series": "Карточка: серия",
    "card_participants": "Карточка: участников",
    "status_scheduled": "Статус: запланирован",
    "status_active": "Статус: активен",
    "status_finished": "Статус: завершён",
    "status_cancelled": "Статус: отменён",
    "card_series_view": "Карточка серии (шаблон)",
    "series_active": "Серия: активна",
    "series_paused": "Серия: пауза",
    "card_next_run": "Карточка серии: ближайший запуск",
    "card_post_header": "Карточка поста: шапка",
    "photo_mark": "Пометка фото у поста",
    "q_giv_title": "Вопрос: название розыгрыша",
    "q_prize": "Вопрос: приз",
    "q_winners": "Вопрос: число победителей",
    "q_start": "Вопрос: время старта",
    "q_end": "Вопрос: время финиша",
    "q_post_pick": "Вопрос: выбор поста",
    "q_post_text": "Вопрос: текст поста",
    "q_post_photo": "Вопрос: фото поста",
    "q_no_posts_create": "Вопрос: первый пост",
    "q_series_title": "Вопрос: название серии",
    "q_weekday": "Вопрос: день недели",
    "q_series_time": "Вопрос: время серии",
    "q_duration": "Вопрос: длительность",
    "q_series_post_pick": "Вопрос: пост серии",
    "q_new_post_text": "Вопрос: текст нового поста",
    "q_link_post": "Вопрос: привязка поста",
    "err_number": "Ошибка: число победителей",
    "err_start_format": "Ошибка: формат старта",
    "err_end_format": "Ошибка: формат финиша",
    "err_end_before_start": "Ошибка: финиш раньше старта",
    "err_time_format": "Ошибка: формат времени",
    "err_duration": "Ошибка: длительность",
    "err_photo": "Ошибка: фото поста",
    "confirm_giv": "Подтверждение розыгрыша (шаблон)",
    "confirm_series": "Подтверждение серии (шаблон)",
    "giv_created": "Розыгрыш создан",
    "post_created": "Пост создан",
    "series_created": "Серия создана",
    "giv_cancelled": "Розыгрыш отменён (ответ)",
    "post_linked": "Пост привязан (ответ)",
    "series_resumed": "Серия возобновлена (ответ)",
    "series_paused_msg": "Серия на паузе (ответ)",
    "series_deleted": "Серия удалена (ответ)",
    "alert_not_found_giv": "Alert: розыгрыш не найден",
    "alert_not_found_post": "Alert: пост не найден",
    "alert_not_found_series": "Alert: серия не найдена",
    "alert_no_posts": "Alert: сначала создай пост",
    "weekday_0": "День: понедельник",
    "weekday_1": "День: вторник",
    "weekday_2": "День: среда",
    "weekday_3": "День: четверг",
    "weekday_4": "День: пятница",
    "weekday_5": "День: суббота",
    "weekday_6": "День: воскресенье",
    "weekday_short_0": "День кратко: пн",
    "weekday_short_1": "День кратко: вт",
    "weekday_short_2": "День кратко: ср",
    "weekday_short_3": "День кратко: чт",
    "weekday_short_4": "День кратко: пт",
    "weekday_short_5": "День кратко: сб",
    "weekday_short_6": "День кратко: вс",
}

KEY_GROUP = {key: group for group, keys in TEXT_GROUPS.items() for key in keys}

# Ключи, заменённые цельными шаблонами; строки в БД удаляются при подключении.
REMOVED_TEXT_KEYS = (
    "result_title", "result_prize", "result_count",
    "card_giv_header", "card_prize", "card_winners", "card_start", "card_end",
    "card_status",
    "card_series_header", "card_repeat", "card_duration", "card_series_status",
    "confirm_giv_header", "confirm_series_header", "confirm_title", "confirm_prize",
    "confirm_winners", "confirm_start", "confirm_end", "confirm_post",
    "confirm_repeat", "confirm_duration",
    "admin_unissued_amount",
)


def placeholders(key: str) -> list[str]:
    return sorted({f for _, f, _, _ in Formatter().parse(DEFAULT_TEXTS[key]) if f})


async def get_text(db: Database, key: str, **kwargs) -> str:
    row = await db.get_text_row(key)
    if row and row["disabled"]:
        return ""
    template = row["value"] if row else DEFAULT_TEXTS[key]
    try:
        return template.format(**kwargs)
    except (KeyError, IndexError, ValueError):
        return DEFAULT_TEXTS[key].format(**kwargs)


async def btn(db: Database, key: str, **kwargs) -> str:
    return await get_text(db, key, **kwargs) or DEFAULT_TEXTS[key].format(**kwargs)
