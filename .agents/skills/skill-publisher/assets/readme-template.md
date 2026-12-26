**English** · [Русский](README.ru.md)

# {{SP_TITLE}} for AI Agents

<!-- Save as README.md beside README.ru.md. Replace all placeholders in both files. Keep only verified links, clients and claims. -->

{{SP_INPUT_TASK_AND_RESULT}} **{{SP_MAIN_LIMIT}}**

[Install](#install) · [First request](#first-request) · [What to ask](#what-to-ask) · [Follow-up questions](#follow-up-questions)

## Install

Run this in your project. Add `--global` for all projects.

```sh
npx skills add {{SP_OWNER}}/{{SP_REPO}}
```

**Requirements** · {{SP_REQUIREMENTS}}

<!-- Separate runtime, installer and account requirements. Remove links until the asset and listing are live. -->
[Download the install ZIP](https://github.com/{{SP_OWNER}}/{{SP_REPO}}/releases/latest/download/{{SP_ASSET}}.zip) · [View on Skills.sh](https://skills.sh/{{SP_OWNER}}/{{SP_REPO}}/{{SP_NAME}})

<details>
<summary>Ask your agent to install it</summary>

```text
Install https://github.com/{{SP_OWNER}}/{{SP_REPO}} in this project.
Copy .agents/skills/{{SP_NAME}} into the agent's project skills directory.
Keep all subfolders. Preserve any existing installation.
{{SP_SAFE_INSTALL_CHECK}}
```

</details>

<details>
<summary>Manual installation and upgrades</summary>

Copy the [skill folder](.agents/skills/{{SP_NAME}}) into one directory below. The path should end in `{{SP_NAME}}/SKILL.md`.

| Agent | Project directory | Personal directory | Explicit invocation |
|---|---|---|---|
| [Codex](https://developers.openai.com/codex/skills/) | `.agents/skills/` | `~/.agents/skills/` | `${{SP_NAME}}` |
| [Claude Code](https://code.claude.com/docs/en/skills) | `.claude/skills/` | `~/.claude/skills/` | `/{{SP_NAME}}` |
| [Antigravity](https://antigravity.google/docs/skills/) | `.agents/skills/` | `~/.gemini/config/skills/` | `/{{SP_NAME}}` in the CLI |

{{SP_UPGRADE_STEPS}}

</details>

## First request

<!-- Use a safe, available sample. Run the entire request and give readers something specific they can check. -->
{{SP_SAMPLE_INPUT}}

```text
{{SP_FIRST_REQUEST}}
```

{{SP_EXPECTED_RESULT}}

## What to ask

<!-- Write complete, distinct requests in the user's voice. Explain any inputs to replace. Group longer lists by task. -->

| Goal | Prompt |
|---|---|
| {{SP_COMMON_GOAL}} | {{SP_COMMON_PROMPT}} |
| {{SP_CONSTRAINED_GOAL}} | {{SP_CONSTRAINED_PROMPT}} |
| {{SP_CHECK_GOAL}} | {{SP_CHECK_PROMPT}} |

## Follow-up questions

<!-- Ground each follow-up in the preceding answer. Label fictional exchanges. Use public or synthetic inputs only. -->

### {{SP_RESULT_SCENARIO}}

> **You** · {{SP_START_TASK}}
>
> **Agent** · {{SP_INITIAL_RESULT}}
>
> **You** · {{SP_FOLLOW_UP_ON_RESULT}}
>
> **Agent** · {{SP_REFINED_RESULT}}

### {{SP_LIMIT_SCENARIO}}

> **You** · {{SP_TRY_TASK}}
>
> **Agent** · {{SP_EXPLAIN_LIMIT}}
>
> **You** · {{SP_ADAPT_TO_LIMIT}}
>
> **Agent** · {{SP_FEASIBLE_RESULT}}

## Example result

<!-- Include input, settings, baseline, units, trade-offs and a way to reproduce any measurement. -->
{{SP_WORKED_EXAMPLE}}

## Limits and data handling

{{SP_DATA_READ_SENT_STORED_OR_CHANGED}} {{SP_MISSING_INPUT_OR_ACCESS}}

## Development

<!-- Distinguish CI coverage from actual client runs. Match the ZIP filename and skill folder to the install instructions. -->
{{SP_REPEATABLE_TEST}}

{{SP_BUILD_AND_VERIFY_ZIP}}

[License](LICENSE) · [Changelog](CHANGELOG.md)
