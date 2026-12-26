[English](README.md) · **Русский**

# {{SP_TITLE}} для ИИ-агентов

<!-- Сохраните как README.ru.md рядом с README.md. Заполните все поля в обоих файлах. Оставьте только проверенные ссылки, клиенты и утверждения. -->

{{SP_INPUT_TASK_AND_RESULT}} **{{SP_MAIN_LIMIT}}**

[Установка](#установка) · [Первый запрос](#первый-запрос) · [О чём спросить](#о-чём-спросить) · [Как продолжить разговор](#как-продолжить-разговор)

## Установка

Выполните команду в папке проекта. Для установки во все свои проекты добавьте `--global`.

```sh
npx skills add {{SP_OWNER}}/{{SP_REPO}}
```

**Требования** · {{SP_REQUIREMENTS}}

<!-- Отдельно укажите, что нужно для работы, установки и входа в сервис. Проверьте доступность архива и страницы в каталоге, уберите нерабочие ссылки. -->
[Скачать ZIP со скиллом](https://github.com/{{SP_OWNER}}/{{SP_REPO}}/releases/latest/download/{{SP_ASSET}}.zip) · [Страница на Skills.sh](https://skills.sh/{{SP_OWNER}}/{{SP_REPO}}/{{SP_NAME}})

<details>
<summary>Поручить установку агенту</summary>

```text
Установи в этот проект скилл https://github.com/{{SP_OWNER}}/{{SP_REPO}}.
Скопируй .agents/skills/{{SP_NAME}} в папку скиллов агента для этого проекта.
Сохрани все вложенные папки. Если скилл уже установлен, ничего не перезаписывай.
{{SP_SAFE_INSTALL_CHECK}}
```

</details>

<details>
<summary>Ручная установка и обновление</summary>

Скопируйте [папку скилла](.agents/skills/{{SP_NAME}}) в один из каталогов ниже. Путь должен заканчиваться на `{{SP_NAME}}/SKILL.md`.

| Агент | Для проекта | Для всех проектов | Вызов по имени |
|---|---|---|---|
| [Codex](https://developers.openai.com/codex/skills/) | `.agents/skills/` | `~/.agents/skills/` | `${{SP_NAME}}` |
| [Claude Code](https://code.claude.com/docs/en/skills) | `.claude/skills/` | `~/.claude/skills/` | `/{{SP_NAME}}` |
| [Antigravity](https://antigravity.google/docs/skills/) | `.agents/skills/` | `~/.gemini/config/skills/` | `/{{SP_NAME}}` в командной строке |

{{SP_UPGRADE_STEPS}}

</details>

## Первый запрос

<!-- Возьмите доступный и безопасный пример. Выполните запрос целиком и покажите, что именно читатель сможет проверить в ответе. -->
{{SP_SAMPLE_INPUT}}

```text
{{SP_FIRST_REQUEST}}
```

{{SP_EXPECTED_RESULT}}

## О чём спросить

<!-- Сформулируйте разные запросы от лица пользователя. Поясните, какие данные подставить. Длинный список разбейте по задачам. -->

| Задача | Запрос |
|---|---|
| {{SP_COMMON_GOAL}} | {{SP_COMMON_PROMPT}} |
| {{SP_CONSTRAINED_GOAL}} | {{SP_CONSTRAINED_PROMPT}} |
| {{SP_CHECK_GOAL}} | {{SP_CHECK_PROMPT}} |

## Как продолжить разговор

<!-- Свяжите каждое уточнение с предыдущим ответом. Пометьте вымышленные диалоги. Используйте только открытые или специально подготовленные данные. -->

### {{SP_RESULT_SCENARIO}}

> **Вы** · {{SP_START_TASK}}
>
> **Агент** · {{SP_INITIAL_RESULT}}
>
> **Вы** · {{SP_FOLLOW_UP_ON_RESULT}}
>
> **Агент** · {{SP_REFINED_RESULT}}

### {{SP_LIMIT_SCENARIO}}

> **Вы** · {{SP_TRY_TASK}}
>
> **Агент** · {{SP_EXPLAIN_LIMIT}}
>
> **Вы** · {{SP_ADAPT_TO_LIMIT}}
>
> **Агент** · {{SP_FEASIBLE_RESULT}}

## Пример результата

<!-- Укажите исходные данные, настройки, базу сравнения, единицы измерения, компромиссы и способ повторить замер. -->
{{SP_WORKED_EXAMPLE}}

## Ограничения и работа с данными

{{SP_DATA_READ_SENT_STORED_OR_CHANGED}} {{SP_MISSING_INPUT_OR_ACCESS}}

## Разработка

<!-- Разделите проверки в CI и реальные запуски в клиентах. Сверьте имя ZIP и папку скилла с инструкцией по установке. -->
{{SP_REPEATABLE_TEST}}

{{SP_BUILD_AND_VERIFY_ZIP}}

[Лицензия](LICENSE) · [История изменений](CHANGELOG.md)
