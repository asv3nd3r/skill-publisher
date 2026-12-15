# <Skill name> for AI Agents

<!-- Keep only verified badges and links. Replace placeholders before publishing. -->

Give <agent> <input> and ask for <task>. You get <observable output>. <State a relevant data boundary or limitation.>

## Install

Run this in your project. Add `--global` for all projects.

```sh
npx skills add <owner>/<repo>
```

[Download the install ZIP](https://github.com/<owner>/<repo>/releases/latest/download/<asset>.zip) · [View on Skills.sh](https://skills.sh/<owner>/<repo>/<name>)

**Requirements** · <Runtime, minimum version, external tools and account requirements.>

Or paste this into your agent.

```text
Install https://github.com/<owner>/<repo> in this project.
Copy .agents/skills/<name> into the agent's project skills directory.
Keep the subfolders and preserve any existing installation.
Check <requirements> and verify the installation with <safe check>.
```

Try this with <sample input>.

> <One natural request a person can copy.>

You should see <a specific, verifiable result>.

<details>
<summary>Manual installation and updates</summary>

Copy the [skill folder](.agents/skills/<name>) into one of the following directories. The final path should end in `<name>/SKILL.md`.

| Agent | Project directory | Personal directory | Explicit invocation |
|---|---|---|---|
| [Codex](https://developers.openai.com/codex/skills/) | `.agents/skills/` | `~/.agents/skills/` | `$<name>` |
| [Claude Code](https://code.claude.com/docs/en/skills) | `.claude/skills/` | `~/.claude/skills/` | `/<name>` |
| [Antigravity](https://antigravity.google/docs/skills/) | `.agents/skills/` | `~/.gemini/config/skills/` | `/<name>` in the CLI |

<Explain any change to the previous installation layout or upgrade procedure.>

</details>

## Example results

<Describe the input and settings, show the outcome and mention any trade-off. Link to the measurement procedure.>

## What to ask

| Goal | Example prompt |
|---|---|
| <Common task> | <Prompt> |
| <Task with a constraint> | <Prompt> |

## Limits and data handling

<What the skill reads, sends, stores or changes. What happens when input or access is missing.>

## Development

<How to run a repeatable test. Distinguish environments covered by CI from clients tested end to end.>

<Document how to build and verify the ZIP from the intended version. Check that the filename matches the download link and the folder matches the invocation.>

[License](LICENSE) · [Changelog](CHANGELOG.md)
