"""English-course UI in Russian, separate from card content and command names."""

LANGUAGES = {"nl": ("Nederlands", "EN → NL"), "en": ("English", "RU → EN")}

WELCOME_INTRO = "Hi! I’m Tutor. I help you practise English and Dutch."
WELCOME_STEPS = (
    "• Language — choose what to study.\n"
    "• Review — words and forms. Verbs — forms only. Lessons — choose a deck.\n"
    "• Type your answer in the language you’re studying. Stuck? Type dnk. In Telegram, tap the keyboard icon for controls.\n"
    "• Mistakes revisits recent misses. Focus gives short exercises based on them.\n"
    "• Decks — create, search, edit and transfer decks."
)

EDIT_HELP = "Tell me what to change. Examples: «убери половину», «оставь 20», «переименуй в Animals»."
SAVED_EDIT_HELP = (
    "Send a change, for example «добавь сюда слова про транспорт из колоды 3».",
    "Shortcuts: copy 3 (all cards), copy 3 2,4-6, remove 2, edit 1 prompt | answer, add prompt | answer.",
    "Use variants CARD answer | answer, or variants CARD to clear.",
)


RUSSIAN_BUTTONS = {
    "Import": "Импорт", "Export": "Экспорт", "Merge": "Слияние", "Duplicates": "Дубли",
    "Mistakes": "Ошибки", "Focus": "Практика", "Hints": "Подсказки",
    "Review": "Повторить",
    "Verbs": "Глаголы",
    "Chapters & lessons": "Уроки",
    "Progress": "Прогресс",
    "Language": "Язык",
    "Make deck": "Создать",
    "Resume": "Продолжить",
    "Stop": "Завершить",
    "Don't know": "Не знаю",
    "Pause": "Пауза",
    "Nederlands": "Нидерландский",
    "English": "Английский",
    "Back": "Назад",
    "Rename set": "Новое имя",
    "Edit set": "Править",
    "Find card": "Найти",
    "Manage decks": "Колоды",
    "Delete set": "Удалить",
    "Confirm deletion": "Подтвердить удаление",
    "Save changes": "Сохранить изменения",
    "Cancel": "Отмена",
    "Source sets": "Другие колоды",
    "Next page": "Следующая страница",
    "Previous page": "Предыдущая страница",
    "Save deck": "Сохранить колоду",
    "Edit draft": "Править черновик",
    "Show draft": "Показать черновик",
}

ENGLISH_BUTTONS = {"Chapters & lessons": "Lessons", "Manage decks": "Decks", "Duplicates": "Dupes"}
ENGLISH_COMMANDS = {label.casefold(): name.casefold() for name, label in ENGLISH_BUTTONS.items()}
RUSSIAN_COMMANDS = {label.casefold(): command.casefold() for command, label in RUSSIAN_BUTTONS.items()}

# Telegram clients can keep the previous keyboard until the next bot reply.
RUSSIAN_COMMANDS.update({
    "главы и уроки": "chapters & lessons", "управление колодами": "manage decks",
    "создать колоду": "make deck", "править колоду": "edit set", "найти карточку": "find card",
    "переименовать колоду": "rename set", "удалить колоду": "delete set", "объединить": "merge",
})

RUSSIAN_SOURCES = {"My decks": "Мои колоды", "English A1": "Английский A1", "AI decks": "Колоды ИИ", "AI verb decks": "Глаголы от ИИ"}
RUSSIAN_STARTER_SETS = {
    "Family and home": "Семья и дом",
    "School": "Школа",
    "Food and drink": "Еда и напитки",
    "Everyday actions": "Повседневные действия",
}

RUSSIAN_TEXT = {
    "Download failed. Please try again.": "Не удалось загрузить файл. Попробуй ещё раз.",
    "Use Tutor JSON or one prompt | answer per line, up to 1000 cards and 1 MiB.": "Пришли JSON Tutor или строки вопрос | ответ. До 1000 карточек и 1 МиБ.",
    "Check the course and Tutor file version.": "Проверь язык курса и версию файла Tutor.",
    "Choose Import before sending a deck.": "Перед отправкой колоды выбери «Импорт».",
    "Send a .tsv or .json file up to 1 MiB.": "Пришли файл .tsv или .json до 1 МиБ.",
    "Send a Tutor JSON or TSV file, or paste one prompt | answer per line.": "Пришли JSON Tutor, TSV или текст. Каждая строка — вопрос | ответ.",
    "No cards found.": "Карточек пока нет.",
    "New set · {n} cards": "Новая колода · карточек {n}",
    "Duplicates skipped · {n}. First occurrence wins.": "Пропущено дублей · {n}. Остаётся первый вариант.",
    "Send a new name to save a copy, or Cancel.": "Пришли название новой колоды для сохранения или нажми «Отмена».",
    "Repeated cards · {n}": "Повторяющихся карточек · {n}",
    "Saved {name} · {n} cards.": "Сохранено «{name}» · карточек {n}.",
    "Choose one set number.": "Пришли номер одной колоды.",
    "Choose two or more set numbers, e.g. 1 3.": "Пришли номера двух или нескольких колод, например 1 3.",
    "You need at least two sets to merge.": "Для объединения нужны хотя бы две колоды.",
    "Ready to revisit · {n}. Choose Review whenever you like. /hints": "К повторению готово карточек: {n}. Можно вернуться к ним в удобное время. /hints",
    "Hints off. Use /hints to turn them back on.": "Подсказки выключены. Включить снова — /hints.",
    "Hints on · only inside the welcome message, at most once a day.": "Подсказки включены. Только в приветствии, максимум раз в сутки.",
    "First attempts · words and verbs": "С первой попытки · слова и глаголы",
    "Last 7 days · {value}": "За 7 дней · {value}",
    "Previous 7 days · {value}": "Предыдущие 7 дней · {value}",
    "Answers per day · oldest first": "Ответов по дням · от ранних к последним",
    "Review forecast · studied cards": "План повторений · знакомые карточки",
    "Now {due} · next 24 h {tomorrow} · days 2–7 {later}": "Сейчас {due} · за ближайшие сутки {tomorrow} · со 2-го по 7-й день {later}",
    "Most missed · 30 days, including practice": "Частые ошибки · за 30 дней с практикой",
    "Spelling · {hint}": "Написание · {hint}",
    "Finish the open round first.": "Сначала заверши текущий подход.",
    "No recent mistakes to practise here yet.": "Сейчас нет ошибок для отработки.",
    "Extra practice · your schedule stays the same.": "Тренировка без изменения расписания.",
    "Extra practice · {correct}/{total} correct on the first try. Schedule unchanged.": "Тренировка · с первой попытки {correct} из {total}. Расписание не изменилось.",
    WELCOME_INTRO: "Привет! Я Тьютор. Помогу учить английский и нидерландский.",
    WELCOME_STEPS: (
        "• «Язык» — выбери, что учить.\n"
        "• «Повторить» — слова и формы. «Глаголы» — только формы. «Уроки» — выбор колоды.\n"
        "• Пиши ответ на изучаемом языке. Если не знаешь, напиши dnk. В Telegram кнопки открываются значком клавиатуры.\n"
        "• «Ошибки» — ещё раз пройти сложные карточки. «Практика» — короткие задания по ошибкам.\n"
        "• «Колоды» — создание, поиск карточек, правка и перенос колод."
    ),
    "Choose what to do with your decks.": "Выбери действие с колодами.",
    "No decks in this language yet.": "В этом языке пока нет колод.",
    "Stop the current session to find and edit a card.": "Заверши текущий подход, чтобы найти и исправить карточку.",
    "Save or cancel the current draft before searching for a card.": (
        "Сохрани или отмени текущий черновик перед поиском карточки."
    ),
    "Send a word, translation or part of the card.": "Напиши слово, перевод или часть текста карточки.",
    "Search for up to 160 characters.": "В запросе может быть до 160 символов.",
    "No cards found in this language. Try another word or translation.": (
        "В колодах этого языка ничего не нашлось. Попробуй другое слово или перевод."
    ),
    "Send the card number to edit it, or send a new search.": "Отправь номер карточки или новый поисковый запрос.",
    "Showing the first {count} matches. Narrow the search to see others.": (
        "Первые {count} совпадений. Уточни запрос, если нужной карточки здесь нет."
    ),
    "This card changed since the search. Send the word again.": "Карточка изменилась после поиска. Напиши слово ещё раз.",
    "Describe the correction or send prompt | answer. Leave one side empty to keep it.": (
        "Опиши правку или отправь «подсказка | ответ». Чтобы сохранить одну из частей, оставь её пустой."
    ),
    "Describe a correction to this card or send prompt | answer.": (
        "Опиши правку этой карточки или отправь «подсказка | ответ»."
    ),
    "Send prompt | answer. Leave one side empty to keep it.": (
        "Отправь «подсказка | ответ». Чтобы сохранить одну из частей, оставь её пустой."
    ),
    "Choose Save changes to apply this correction.": "Нажми «Сохранить изменения», чтобы применить правку.",
    "Card corrected in {name}.": "Карточка исправлена в колоде «{name}».",
    "RU → EN": "Русский → английский",
    "Choose a study language. Current: {label}.": "Выбери язык обучения. Сейчас выбран {label}.",
    "Choose Review or a set.": "Нажми «Повторить» или выбери колоду.",
    "Choose Nederlands, English, or Back.": "Выбери «Нидерландский», «Английский» или «Назад».",
    "Choose Review or a chapter.": "Нажми «Повторить» или выбери урок.",
    "Stop the current session to start Verbs.": "Заверши текущий подход, чтобы начать тренировку глаголов.",
    "Stop the current session to change language.": "Заверши текущий подход, чтобы сменить язык.",
    "Stop the current session to choose a different chapter.": "Заверши текущий подход, чтобы выбрать другой урок.",
    "Stop the current session to make a deck.": "Заверши текущий подход, чтобы создать колоду.",
    "Send a number to practice, or choose Edit set, Delete set or Rename set.": (
        "Отправь номер для тренировки или выбери «Править», «Удалить» или «Новое имя»."
    ),
    "Counts show cards confirmed on spaced reviews.": "Рядом с колодой указано, сколько карточек ты запомнил.",
    "Send a set number to practice or choose Rename set.": (
        "Отправь номер для тренировки или выбери действие с колодой."
    ),
    "Send the set number.": "Отправь номер колоды.",
    "Send a set number from the list.": "Отправь номер колоды из списка.",
    "Choose a set number from the list.": "Выбери номер колоды из списка.",
    "Send the set number and new name, for example: 1 My words.": (
        "Отправь номер и новое название, например «1 Мои слова»."
    ),
    "Renamed: {old} → {new}.": "Новое название: {old} → {new}.",
    "Source sets in this language": "Другие колоды на этом языке",
    "Changes discarded.": "Изменения отменены.",
    "No changes to save.": "Нет изменений для сохранения.",
    "Saved: {name} · {added} added, {removed} removed.": (
        "Колода «{name}» сохранена. Добавлено: {added}. Удалено: {removed}."
    ),
    "Choose Confirm deletion or Cancel.": "Нажми «Подтвердить удаление» или «Отмена».",
    "Delete {set_name} ({count} cards)?": "Удалить «{set_name}»? Карточек в колоде: {count}.",
    "Cards in other sets and review history will be kept.": "Карточки в других колодах и история повторений сохранятся.",
    "Deleted set: {name} · {count} cards removed from this set. Review history kept.": (
        "Колода «{name}» удалена. Карточек в ней было: {count}. История повторений сохранена."
    ),
    "Edit set · {name} · {count} cards": "Правка колоды «{name}» · карточек: {count}",
    "Staged: +{added}, −{removed}, {changed} edited. Choose Save changes to apply.": (
        "Предпросмотр: добавлено {added}, убрано {removed}, исправлено {changed}. Нажми «Сохранить изменения»."
    ),
    "Removed: ": "Убрано: ",
    "Send an edit or choose Source sets to copy cards.": (
        "Напиши, что изменить, или нажми «Другие колоды», чтобы скопировать карточки."
    ),
    "Page {page}/{pages}": "Страница {page}/{pages}",
    "Tell me what to change. Examples: «убери половину», «оставь 20», «переименуй в Animals».": (
        "Напиши, что изменить. Например: «убери половину», «оставь 20» или «переименуй в Животные»."
    ),
    "Send a change, for example «добавь сюда слова про транспорт из колоды 3».": (
        "Напиши, что изменить. Например: «добавь сюда слова про транспорт из колоды 3»."
    ),
    "Shortcuts: copy 3 (all cards), copy 3 2,4-6, remove 2, edit 1 prompt | answer, add prompt | answer.": (
        "Команды: «копировать 3» (всю колоду), «копировать 3 2,4-6», «убрать 2», "
        "«исправить 1 подсказка | ответ», «добавить подсказка | ответ»."
    ),
    "You can also send a photo of a vocabulary list.": "Можно прислать фото со списком слов.",
    "Choose Make deck, then send a photo of a vocabulary list.": (
        "Нажми «Создать», затем пришли фото со списком слов."
    ),
    "Save or cancel the current draft before sending another photo.": (
        "Сохрани или отмени текущий черновик, прежде чем отправить другое фото."
    ),
    "Send the photo with a short caption or no caption.": "Пришли фото с короткой подписью или без неё.",
    "Send a smaller photo of the vocabulary list.": "Пришли фото поменьше или обрежь до списка слов.",
    "The photo could not be opened. Please send it again.": "Не удалось открыть фото. Пришли его ещё раз.",
    "Photo draft: {name} · {words} vocabulary cards · {verbs} verbs": (
        "Черновик с фото «{name}» · слов: {words} · глаголов: {verbs}"
    ),
    "Vocabulary cards": "Слова",
    "Verb forms": "Формы глаголов",
    "Unclear entries to check": "Строки, которые нужно проверить",
    "Row {number}": "Строка {number}",
    "Check the draft, then choose Save deck.": "Проверь черновик и нажми «Сохранить колоду».",
    "Draft: {name} · {count} {items}": "Черновик «{name}» · {items}: {count}",
    "…and {count} more {items}.": "…и ещё {items}: {count}.",
    "Prepared {count} of {requested}. You can add another batch to this set.": (
        "Подготовлено {count} из {requested}. Можно добавить в колоду ещё одну партию."
    ),
    "Choose Save deck to add it to your sets.": "Нажми «Сохранить колоду», чтобы добавить её к своим колодам.",
    "Draft cancelled.": "Черновик отменён.",
    "There is no draft to show yet.": "Черновика пока нет.",
    "Saved: {name} · {new} new cards, {linked} set links.": (
        "Колода «{name}» сохранена. Новых карточек: {new}. Добавлено в колоду: {linked}."
    ),
    "No new cards or set links to save.": "Новых карточек и изменений в колоде нет.",
    "Find the set in Lessons.": "Найти колоду можно в разделе «Уроки».",
    "AI editing is unavailable. Your draft is intact.": "Правка через ИИ недоступна. Черновик сохранён.",
    "Draft updated: {old} → {new} cards.": "Черновик обновлён. Карточек: {old} → {new}.",
    "None of these entries are already in your decks.": "Совпадений с твоими колодами нет.",
    "All {count} entries are new to your other decks.": "Все записи в этой колоде новые ({count}).",
    "Already in your other decks: {saved} of {total}. New: {new}.": (
        "В других колодах уже есть {saved} из {total}. Новых записей: {new}."
    ),
    "Removed {count} entries already in your decks.": "Убрано совпадений с твоими колодами: {count}.",
    "All {count} entries are already in your decks. Send a new topic or choose Cancel.": (
        "Все записи из черновика ({count}) уже есть в твоих колодах. Введи новую тему или нажми «Отмена»."
    ),
    "Unclear rows from the photo: {rows}.": "Неразборчивые строки на фото: {rows}.",
    "Enter an edit of up to 400 characters.": "Напиши изменение длиной до 400 символов.",
    "Enter an edit of up to 500 characters.": "Напиши изменение длиной до 500 символов.",
    "Enter a short topic (up to 240 characters) or choose Cancel.": (
        "Введи тему длиной до 240 символов или нажми «Отмена»."
    ),
    "Enter a topic after verbs:, for example verbs: travel.": "Укажи тему после «глаголы:», например «глаголы: в поездке».",
    "Use Set name | topic, or enter only the topic.": "Напиши «Название | тема» или просто тему.",
    "Preparing up to {count} {items} in batches…": "Готовлю несколько партий. Всего {items} — до {count}…",
    "AI generation is unavailable. Choose Cancel.": "Создание колоды через ИИ недоступно. Нажми «Отмена».",
    "Describe a topic for a {label} deck, for example Animals. ": "Напиши тему для колоды на английском, например «Животные». ",
    "To name a set or add to an existing AI set, use Set name | topic.": (
        "Чтобы назвать колоду или дополнить существующую, напиши «Название | тема»."
    ),
    "For verb forms, try: 20 common verbs in different tenses.": (
        "Для тренировки форм напиши, например: 20 частых глаголов в разных временах."
    ),
    "Forms shown: Present (hij/zij) · Simple past · Perfect": "Формы: настоящее (он/она) · простое прошедшее · перфект",
    "verbs": "глаголов",
    "cards": "карточек",
    "Your access to this bot has been disabled.": "Доступ к боту закрыт.",
    "Your request is waiting for approval. After approval, send /start to begin.": (
        "Заявка ждёт подтверждения. Когда доступ будет открыт, отправь /start."
    ),
    "Your Tutor request was approved. Send /start to begin.": (
        "Заявка в Tutor одобрена. Отправь /start, чтобы начать."
    ),
    "Base form": "Базовая форма",
    "Present simple": "Настоящее время",
    "Present simple (he/she)": "Настоящее время (he/she)",
    "Past simple": "Прошедшее время",
    "Past participle": "Причастие прошедшего времени",
    "-ing form": "Форма на -ing",
    " · I ___ yesterday": " · I ___ (вчера)",
    "Verbs · confirmed on spaced reviews": "Глаголы · запомнено по итогам повторений",
    "{label}: {confirmed}/{total} · {due} due": "{label}: {confirmed}/{total} · к повторению: {due}",
    "No verb forms due. Come back later.": "Сейчас нет форм глаголов к повторению. Загляни позже.",
    "No cards due. Come back later.": "Сейчас нет карточек к повторению. Загляни позже.",
    "Continue with /resume.": "Продолжить — /resume.",
    "Paused. Continue with /resume.": "Пауза. Продолжить — /resume.",
    "Session ended. Reviewed answers were saved.": "Тренировка завершена. Ответы сохранены.",
    "Type your answer or dnk.": "Введи ответ по-английски или dnk.",
    "Type this answer to continue: {answer}": "Введи правильный ответ, чтобы продолжить: {answer}",
    "✓ Practice complete.": "✓ Закрепили.",
    "Answer: {answer}.": "Правильный ответ: {answer}.",
    "Example · {example}": "Пример · {example}",
    "✓ Correct.": "✓ Верно.",
    "Words still to learn: {remaining} of {total}": "Ещё учить слов: {remaining} из {total}",
    "Cards still to learn: {remaining} of {total}": "Ещё учить карточек: {remaining} из {total}",
    "Verb forms still to learn: {remaining} of {total}": "Ещё учить форм глаголов: {remaining} из {total}",
    "Errors: {count}": "Ошибок: {count}",
    "Article errors: {count}": "Ошибок в артиклях: {count}",
    "Session complete · {count} attempts": "Подход завершён · попыток: {count}",
    "First-try correct: {correct} · {mistakes} · Didn't know: {revealed}": (
        "Верно с первой попытки: {correct} · {mistakes} · «Не знаю»: {revealed}"
    ),
    "Choose {mode} for another round.": "Нажми «{mode}», чтобы начать новый подход.",
    "Due for review: {due} · New words: {new}": "К повторению: {due} · новых слов: {new}",
    "Confirmed words: {count}": "Запомнено слов: {count}",
    "Scheduled attempts: {count} · {mistakes}": "Попыток: {count} · {mistakes}",
    "Type /quit to exit.": "Для выхода введи /quit.",
}

RUSSIAN_ERRORS = {
    "Tutor creates and edits vocabulary decks. Send a topic, a word list, or a deck edit.": (
        "Я создаю и правлю колоды. Пришли тему, список слов или уточни, что изменить в колоде."
    ),
    "No readable vocabulary found. Send a clearer photo of the list.": (
        "Не удалось прочитать список слов. Пришли более чёткое фото."
    ),
    "A set with that name already exists.": "Колода с таким названием уже есть.",
    "That set no longer exists.": "Этой колоды больше нет.",
    "That set no longer exists. Open Lessons again.": (
        "Этой колоды больше нет. Открой «Уроки» ещё раз."
    ),
    "Use card numbers or ranges, for example 2,4-6.": "Укажи номера карточек или диапазон, например 2,4-6.",
    "Choose card numbers from the list.": "Выбери номера карточек из списка.",
    "Choose a number from the list.": "Выбери номер из списка.",
    "That is the set you are editing. Choose another source set.": "Это колода, которую ты правишь. Выбери другую.",
    "The source set is empty or no longer exists.": "В выбранной колоде нет карточек или она удалена.",
    "Enter both a prompt and an answer.": "Введи подсказку и ответ.",
    "The AI did not return usable changes.": "ИИ не предложил изменений, которые можно применить.",
    "The edit referred to a card outside the list.": "В списке нет карточки с таким номером.",
    "The edit gave conflicting changes to a card.": "Команды для одной карточки противоречат друг другу.",
    "Enter a prompt and an answer of up to 500 characters each.": "Введи подсказку и ответ длиной до 500 символов каждый.",
    "The edit would make two cards have the same answer.": "После правки у двух карточек будет одинаковый ответ.",
    "The set would be empty. Use Delete set to remove it.": "Колода станет пустой. Чтобы убрать её, нажми «Удалить».",
    "No changes to preview. Check whether these cards are already in the set.": (
        "Изменений нет. Проверь, есть ли эти карточки в колоде."
    ),
    "Use copy SET [CARDS], for example copy 3 2,4-6.": "Напиши номер колоды и номера карточек, например «копировать 3 2,4-6».",
    "Use variants CARD answer | answer, or variants CARD to clear.": (
        "Для вариантов ответа напиши «варианты 3 ответ | ответ». Чтобы убрать варианты, отправь «варианты 3»."
    ),
    "Enter up to five alternative answers.": "Можно указать до пяти вариантов ответа.",
    "Use edit CARD prompt | answer.": "Используй формат «исправить номер подсказка | ответ».",
    "No matching cards in {collection}. Try a more specific request.": (
        "В колоде «{collection}» нет подходящих карточек. Уточни запрос."
    ),
    "This set changed since you opened it. Cancel and reopen it to continue.": (
        "Колода изменилась, пока был открыт редактор. Нажми «Отмена» и открой её снова."
    ),
    "A verb form is missing. Cancel and reopen the editor.": "Не найдена форма глагола. Отмени правку и открой редактор снова.",
    "A copied card is no longer available. Cancel and reopen the editor.": (
        "Скопированная карточка больше недоступна. Отмени правку и открой редактор снова."
    ),
    "This edit would add the same card twice.": "Эта правка добавит одну и ту же карточку дважды.",
    "The generated deck contains invalid text. Try another topic.": "В тексте колоды есть недопустимые символы. Попробуй другую тему.",
    "The generated deck contains text of an unsupported length.": "Один из текстов в колоде пустой или слишком длинный.",
    "The AI did not return a usable deck.": "ИИ не смог подготовить колоду. Попробуй ещё раз.",
    "The AI did not return a usable card.": "ИИ прислал карточку в неверном формате. Попробуй ещё раз.",
    "The AI returned invalid verb forms. Try again.": "ИИ прислал некорректные формы глагола. Попробуй ещё раз.",
    "The AI did not understand the requested deck size or type.": "ИИ не понял размер или тип колоды. Уточни запрос.",
    "The AI returned no usable cards. Try another topic.": "ИИ не подготовил подходящих карточек. Попробуй другую тему.",
    "The AI edit could not be applied. Your draft is intact.": "Не удалось применить правку ИИ. Черновик сохранён.",
    "The AI chose an invalid number of cards. Your draft is intact.": "ИИ выбрал неверное число карточек. Черновик сохранён.",
    "The AI referred to a card outside the draft. Try again.": "ИИ указал карточку, которой нет в черновике. Попробуй ещё раз.",
    "The AI returned an invalid card replacement.": "ИИ предложил замену в неверном формате.",
    "The AI proposed conflicting edits for one card.": "ИИ предложил противоречивые правки одной карточки.",
    "The edit would introduce duplicate cards. Your draft is intact.": "Правка создаст дубликаты карточек. Черновик сохранён.",
    "Prompts in a number drill must be digits. Your draft is intact.": "В тренировке чисел подсказки должны быть цифрами. Черновик сохранён.",
    "Today's AI generation limit has been reached.": "Дневной лимит запросов к ИИ исчерпан.",
    "Today's limit for generating new or revised cards has been reached.": (
        "На сегодня исчерпан лимит на создание и переписывание карточек. "
        "Проверка совпадений и удаление повторов доступны."
    ),
    "The AI did not identify valid cards in the source set.": "ИИ не смог выбрать карточки из указанной колоды.",
    "The AI found no change to apply. Try a more specific edit.": "ИИ не нашёл, что изменить. Уточни запрос.",
    "The configured AI key belongs to a different provider.": "Ключ ИИ относится к другому сервису. Сообщи администратору.",
    "The AI connection needs an administrator to check its key.": "Администратору нужно проверить ключ доступа к ИИ.",
    "The AI provider reached its quota or rate limit. Try later.": "Сервис ИИ достиг лимита запросов. Попробуй позже.",
    "The AI service timed out. Try again.": "Сервис ИИ не ответил вовремя. Попробуй ещё раз.",
    "The AI service could not generate a deck. Try again.": "Сервис ИИ не смог создать колоду. Попробуй ещё раз.",
    "The AI service did not return a usable deck. Try again.": "Ответ сервиса ИИ не удалось прочитать. Попробуй ещё раз.",
}


def button(language, name):
    labels = RUSSIAN_BUTTONS if language == "en" else ENGLISH_BUTTONS
    return labels.get(name, name)


def command_for(text, language, *, answering=False):
    command = text.strip().casefold()
    if command.startswith("/"):
        return command.split(maxsplit=1)[0].split("@", 1)[0]
    if not answering and command.rstrip(".!?") in {"show draft", "покажи черновик", "показать черновик"}:
        return "show draft"
    if language != "en":
        return command if answering else ENGLISH_COMMANDS.get(command, command)
    return RUSSIAN_COMMANDS.get(command, "" if answering else command)


def set_title(language, collection):
    source, _ = collection
    label = RUSSIAN_SOURCES.get(source, source) if language == "en" else source
    return f"{label} · {unit_title(language, collection)}"


def unit_title(language, collection):
    source, unit = collection
    return RUSSIAN_STARTER_SETS.get(unit, unit) if language == "en" and source == "English A1" else unit


def say(language, template, **values):
    if language == "en":
        template = RUSSIAN_TEXT.get(template, RUSSIAN_ERRORS.get(template, template))
    return template.format(**values) if values else template
