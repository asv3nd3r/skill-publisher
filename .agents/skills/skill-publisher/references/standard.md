# Release review for one existing skill

## Inspect the install

Prefer one `.agents/skills/NAME/SKILL.md` with the folder, frontmatter name and invocation aligned. Existing layouts can work. Inspect the files a directory installer actually copies. In particular, a root entry can cause fixtures, CI and development files to ship. Keep only instructions, useful scripts, references, assets, optional client metadata and applicable notices. Compare the file count, bytes and largest files with the benefit of each dependency.

For a new project prefer a short invocation such as `sample`, a repository such as `sample-skill` and a download named `sample-skill.zip` containing `sample/`. Preserve working public names. Check all links, explicit commands, UI prompts and folder names independently. Match the frontmatter license to the actual notice. Include the notice in the skill folder so a directory install carries it too.

Read the description against a real trigger and a similar task outside its scope. Check required inputs, observable output, failure behavior and side effects. Look for hardcoded shell conventions, working directories, network assumptions, hidden dependencies, client-specific tools and fallback behavior. Inspect imports, subprocess calls, manifests, file references and configured integrations. Distinguish runtime requirements, installation tools, optional helpers and development dependencies. Verify minimum versions where practical. Review private paths, credentials, personal data and redistribution rights in the full diff and payload.

Inspect the inventory against the intended commit. Explain Git-ignored, untracked, added, changed or deleted paths. Review resources with no detected link or import, including files referenced through code or variable paths. Check the total text loaded on a typical task. Count references only when needed. Treat token estimates as approximate.

## Check the first screen

Lead with the outcome and most important limitation. Try the exact install instructions and a copyable prompt with a verifiable result. Name requirements and data boundaries. Keep personal paths, explicit invocation and upgrades in a collapsed section. Check badges and links against existing evidence. Add a measured example with input, units, baseline, trade-offs and a reproducible check. Start from the paired templates and omit unavailable links.

| Client | Project | Personal | Invocation |
|---|---|---|---|
| [Codex](https://developers.openai.com/codex/skills/) | `.agents/skills/` | `~/.agents/skills/` | `$NAME` |
| [Claude Code](https://code.claude.com/docs/en/skills) | `.claude/skills/` | `~/.claude/skills/` | `/NAME` |
| [Antigravity](https://antigravity.google/docs/skills/) | `.agents/skills/` | `~/.gemini/config/skills/` | `/NAME` in CLI |

Verify current paths against client documentation when changing installation advice. Record the installer version. Personal paths can differ across versions and variants.

## Review both languages

For a new project, save the [English template](../assets/readme-template.md) as `README.md` and the [Russian template](../assets/readme-template.ru.md) as `README.ru.md` at the repository root. Keep one installable skill. Preserve existing project names and useful instructions. Replace every template field and remove author notes. Use natural wording in each language.

1. Keep the first line of each template intact. Click both links in the rendered repository. Verify matching installation commands, runtime versions, links, upgrade instructions, limitations and data handling. Check that each example uses supported options.
2. Keep the three example headings from each template. Under **First request** or **Первый запрос**, give a safe sample and a copyable `text` fence, then describe an observable outcome. Run the request in both languages. Mark illustrative output and variable measurements clearly.
3. Under **What to ask** or **О чём спросить**, include at least three distinct prompts in two-column tables. Cover an everyday task, a constraint and a check. Group more examples by user goal when useful.
4. Under **Follow-up questions** or **Как продолжить разговор**, include at least two different conversations in separate blockquotes. Keep the template's role labels and middle dots. Show at least two complete user and agent exchanges per conversation. Let a follow-up use a specific result. Show how to handle a limitation or missing input. Mark fictional exchanges, avoid personal data and never invent a successful test.
5. Match the scenarios across languages, including units, examples and caveats. Review the actual answers. A passing structure check cannot judge translation quality, prove that follow-ups use context or verify results.

Run `audit`, `prepare` and `audit --gate` with `--require-bilingual` for new projects and later releases using this standard. The helper checks the template format offline, including the relative switches, first task and result text, prompt and conversation counts, unfilled fields, Skills CLI repository names and latest ZIP links. Other Markdown layouts need manual review. A requested failure blocks packaging independently of `--strict`. For earlier single-language repositories, omit the flag until adoption, including in a copied workflow.

## Verify in isolation

1. Inspect commands before running them. Use an authorized clean export, a temporary project with spaces in its path and synthetic inputs. Keep personal settings and credentials out. Test a previous-version upgrade after layout changes.
2. Compare actual installed paths and hashes to the manifest. Check the notice files. Inspect the workflow triggers, commands, matrix and permissions. Record jobs configured separately from runs observed.
3. Exercise one successful task and a failure case. For a reader, compare counters and verify reply parents, including an unknown count. For a compressor, compare bytes at a stated resolution, check audio and hash the original. For an instructions-only skill, inspect actual answers to an intended and unrelated request.
4. Report each client separately. Check selection on a natural request and a near miss with competing skills. Record any uncertainty. Files placed, skill discovered and task completed require distinct evidence. Include exact commands, versions and skipped checks with reasons.

## Prepare and hand off

Check the working tree, version and changelog. Prefer a clean export for packaging. Use a repository root with Git history for tag checks. The helper reads the exact local tag, filters the install paths and compares Git blob IDs to the supplied bytes. Tag comparison is local and cannot authenticate the tag. With authorized network access, add `--public-install` to an explicit installer, repository and tag or latest-release selection. Check the lockfile commit and actual files. Compare each channel with its own baseline. If a tag is missing, report that gap.

Interpret each comparison in the direction shown. Missing paths are absent from the first set. The folder is the directory a client copies. The package also includes root notices. A tag can predate a license added to the main branch. An old release can match that tag exactly while omitting the new notice. If an installed copy has extra tests and lacks UI metadata, check earlier layouts before suggesting an upgrade.

Use `--published-zip` for historical evidence. Use `--zip` to check member paths and file contents. Add `--require-canonical` to check the archive bytes against a fresh build. The gate enforces this for candidates. Keep MANIFEST.json beside the ZIP. When the changelog or repository mapping is missing, supply `--expect-version` or `--repo` from independent evidence. Check SHA-256 against a trusted copy. An unsigned manifest cannot authenticate its author.

For direct GitHub CLI review of the usual nested layout, run `gh skill publish --dry-run .agents/skills`. A root scan can miss the skill. The helper runs the same validation on a temporary metadata copy so remote settings remain untested.

Use `--strict` to check package conventions. Require a README, versioned changelog and test sources or instruction scenarios. For a decision follow [the release gate](release-gate.md). Require actual CI results for scripted skills or configured workflows. Check the actual assertions, workflow triggers and runner coverage by hand. For a new version, check tags in a complete checkout. Use `--rebuild` only to verify the same version and matching tag contents. Default branch differences can reflect unpublished work.

Review the generated notes for missing changes, relative links, limitations, upgrade steps and tests. Confirm the repository slug, topics, directory requirements and links. Keep audit reports out of public assets. Distribute the verified ZIP and checksum only after owner approval. After a separately requested publication, download the actual asset, compare its checksum, verify it against the tag and repeat the example. Treat each listing submission as a separate action.

## Trusted ZIP probe

Only after reviewing the script and its dependencies, run a small deterministic check on synthetic data. Obtain the SHA-256 independently from the reviewed build. The command checks the digest and exact checkout inventory before writing verified members into a temporary folder. It executes the specified Python script with the installed skill as its working directory, a reduced environment and a 20-second timeout. This grants local code execution. It provides no filesystem or network sandbox. Do not use it for untrusted code.

```sh
python3 -IB scripts/publish.py probe "REPO" --zip "CANDIDATE/demo.zip" --sha256 "REVIEWED_SHA256" --script "REVIEWED_SCRIPT" --arg . --expect '{"status":"ok","cases":40}' --json
```

Replace REVIEWED_SCRIPT with the skill-relative path under the scripts directory. Repeat `--arg` for each argument. Use `--arg=--json` for an option. Require exit zero and a nonempty set of expected top-level JSON fields. The command suppresses child output and rejects responses over 1 MiB. Confirm the actual assertions separately. A validation helper can count examples without testing agent selection.

Review `resource_checks` for literal Python paths, skipped scripts and possible output previews. Check templated paths and indirect reads manually. Exercise synthetic private markers and review where they appear before sharing results. Avoid including raw values in review notes.
