**English** · [Русский](README.ru.md)

# Skill Publisher for AI Agents

Compare the skill in your checkout with the ZIP on GitHub and the copy your agent actually uses. See which files changed, test a fresh install and prepare a release candidate. Use `audit --gate` for a separate release decision. Missing test evidence leaves the release unconfirmed. The owner decides whether to publish.

[Install](#install) · [First request](#first-request) · [6 prompts](#what-to-ask) · [2 conversations](#follow-up-questions) · [Bilingual READMEs](#bilingual-readmes)

## Install

Run Skills CLI from an empty project. Add `--global` for a personal install.

```sh
npx skills add asv3nd3r/skill-publisher --copy
```

[Download ZIP](https://github.com/asv3nd3r/skill-publisher/releases/latest/download/skill-publisher.zip) · [Release and SHA256SUMS](https://github.com/asv3nd3r/skill-publisher/releases/latest)

To install the version in a local checkout, replace `asv3nd3r/skill-publisher` with its absolute path. To install a verified package, extract `skill-publisher.zip` into `.agents/skills/` for Codex or Antigravity, or `.claude/skills/` for Claude Code. Keep the enclosing `skill-publisher` folder. When reviewing another single-skill repository, install the publisher personally or in a separate project to avoid adding a second entry point.

**Requirements** · Python 3.9+ with the standard library. Local audits and packaging work offline. Optional checks use Git, GitHub CLI or Skills CLI. The `--npx` option needs Node.js 22.20+ and npm. Keep the entire publisher folder together. A release decision needs Git history and independent test results.

Or paste this into your agent.

```text
Install Skill Publisher from the supplied ZIP or local checkout.
Copy the skill-publisher folder with its subfolders into my agent's
skills directory. Preserve existing installations. From the installed
folder, run python3 -I scripts/publish.py --version and verify 0.8.1.
```

<details>
<summary>Manual installation, invocation and upgrades</summary>

Copy [the skill folder](.agents/skills/skill-publisher) into one of these locations.

| Agent | Project | Personal | Explicit invocation |
|---|---|---|---|
| [Codex](https://developers.openai.com/codex/skills/) | `.agents/skills/` | `~/.agents/skills/` | `$skill-publisher` |
| [Claude Code](https://code.claude.com/docs/en/skills) | `.claude/skills/` | `~/.claude/skills/` | `/skill-publisher` |
| [Antigravity](https://antigravity.google/docs/skills/) | `.agents/skills/` | `~/.gemini/config/skills/` | `/skill-publisher` in the CLI |

The path ends in `skill-publisher/SKILL.md`. On Windows, `~` means your user profile. Version 0.8.1 keeps the previous skill folder name. Replace the entire folder when upgrading from an earlier version. Preserve edits and move the previous folder outside the skills directory before replacing it. Start a new session if needed.

</details>

## First request

This example uses the Publisher source repository, including both guides and the tests. The install ZIP and Skills CLI supply only the skill. If you need a checkout, run this command from a separate directory with Git and network access.

```sh
git clone --branch v0.8.1 https://github.com/asv3nd3r/skill-publisher.git
```

Open the `skill-publisher` directory in your agent. The audit itself works offline.

```text
Audit Skill Publisher in this folder offline. How many files would go
into the install ZIP? Check whether both README files and the tests
would stay outside it. Leave all files as they are.
```

For the 0.8.1 source, expect **18 files** in the package, including the two README templates. The finished root READMEs and the test suite stay in the repository. [Reproduce the count](#try-it-locally).

## What to ask

Use the repository you want to review. Supply local paths to the installed folder or archive when a prompt refers to one.

| Goal | Prompt |
|---|---|
| Review a new skill | Check this repository against the bilingual README standard. Show the first missing or broken step for each language. |
| Draft documentation | Draft English and Russian READMEs from the two templates. Base both conversations on the sample data. Flag anything we still need to verify. |
| Protect local edits | Compare this installed folder with the checkout. Which files would an upgrade overwrite? Leave both copies untouched. |
| Check an earlier release | Compare this downloaded ZIP with the local tag v1.0.0. Show any differences from the working tree separately. Stay offline. |
| Prepare a candidate | Build version 1.2.0 in a new sibling folder. Require both READMEs, check the ZIP and manifest, and give me the checksum. Keep the build local. |
| Review evidence | Using this candidate and the trusted review results, check release readiness for Codex. Separate failed checks from missing observations. |

## Follow-up questions

These two examples use fictional repositories.

### An upgrade with local edits

> **You** · Is it safe to replace my installed copy with this ZIP?
>
> **Agent** · Your installed `SKILL.md` differs from the ZIP. The other files match.
>
> **You** · Compare just that file with the local release tag. Which copy changed?
>
> **Agent** · The ZIP matches the tag. Your installed instructions have a local edit. Save it outside the skills folder before upgrading.

### A missing test result

> **You** · The package passed. Can I release it for Codex?
>
> **Agent** · The release check returned `UNKNOWN`. The review records a successful install but lacks an activation result.
>
> **You** · How do I check that with the same ZIP?
>
> **Agent** · In a fresh Codex project, install that ZIP and try a natural request. Record which skill Codex selected, the client version and a trace. Have the reviewer update the evidence for this build.

## Bilingual READMEs

For a new skill, copy the [English template](.agents/skills/skill-publisher/assets/readme-template.md) and [Russian template](.agents/skills/skill-publisher/assets/readme-template.ru.md) to `README.md` and `README.ru.md` at the repository root. Keep the language switch on the first line of each file. Use the same install command, a first request with a checkable result, at least three distinct example prompts in a table and at least two conversations with two exchanges each. Make each follow-up depend on the previous answer. Match prompt and conversation counts across languages. Replace the placeholders and label fictional results.

Use `--require-bilingual` with `audit`, `prepare` and `audit --gate` for new skills and projects that use this standard. It makes structural problems blocking even without `--strict`. Older projects can review the suggestions before adopting it. Check the translations by hand and try the examples in both languages. The automated check covers structure, install repository names and latest ZIP links.

You can wrap a dialogue turn across lines. Keep the `>` on each line and label the speaker just once per turn. The first request may be indented inside its `text` block. Follow it with a sentence describing the expected result. A heading alone is insufficient. The checker treats HTML comment markers in inline code or fenced examples as literal text. For the latest GitHub release ZIP, use a Markdown link or a URL in angle brackets. Both READMEs should link to the same file.

## Try it locally

From this repository root, choose a fresh output directory and run the following. Use `py -3` on Windows if needed.

```sh
python3 -I .agents/skills/skill-publisher/scripts/publish.py audit . --require-bilingual
python3 -I .agents/skills/skill-publisher/scripts/publish.py prepare . --strict --require-bilingual --version 0.8.1 --out "../publisher candidate"
python3 -I .agents/skills/skill-publisher/scripts/publish.py audit . --strict --require-bilingual --require-canonical --zip "../publisher candidate/skill-publisher.zip" --manifest "../publisher candidate/MANIFEST.json"
```

The self-check packages **18 files** with a single MIT notice. It keeps tests, documentation for maintainers, CI and the manifest outside the installation. The [standalone test](tests/test_publish.py) reproduces the count and runs the extracted helper in two directory layouts.

In a checkout that already has a `v0.8.1` tag, add `--rebuild --tag v0.8.1` to `prepare` to reproduce the tagged files. Use `audit` alone for work in progress.

## Compare a real release

From the installed publisher folder, replace the sample paths and names. Use `--json` on either command for machine-readable results. The first command works offline. The second contacts GitHub and downloads and runs Skills CLI. Use it only with trusted sources and permission to go online.

```sh
python3 -I scripts/publish.py audit "/source/project" --installed "/skills/sample" --published-zip "/downloads/sample-skill.zip" --tag v1.0.0
python3 -I scripts/publish.py audit "/source/project" --installed "/skills/sample" --latest --repo owner/sample-skill --gh --npx --public-install --strict
```

Read each row from left to right. For example, if the source folder has 4 files and the package adds the repository LICENSE, a fresh folder install can match all 4 files and still be missing the notice relative to the ZIP. Check which channel needs a fix before replacing anyone's files.

| Option | Evidence and side effects |
|---|---|
| `--require-bilingual` | Require the [English and Russian README pair](#bilingual-readmes) for this run. |
| `--installed PATH` | Read the exact installed skill folder. Compare paths and SHA-256 hashes with the folder, package and supplied release. |
| `--require-installed-match` | Make a mismatch with both supported layouts or a wrong folder name blocking. The default preserves personal edits as a comparison. |
| `--expect-login LOGIN` | For personal projects compare GitHub noreply logins at HEAD and prospective Git author and committer. Custom addresses stay unverified. |
| `--check-account` | With `--expect-login`, contact GitHub with the active GitHub CLI credentials. Requires permission to access the network. |
| `--client NAME` | Select `codex`, `claude-code` or `antigravity`. Repeat for multiple targets. The default is all three. |
| `--zip-only` | Limit the release scope to ZIP distribution. By default the gate also requires the source directory to deliver the same files. |
| `--verify-cli-version` | Require an observation of the installed CLI version, even if a direct `--version` command was not detected. |
| `--published-zip FILE` | Review an earlier release offline. Historical differences are advisory. A malformed or unsafe ZIP fails the check. |
| `--tag TAG` | Compare install files against the exact local Git tag using blob IDs. No checkout or fetch. |
| `--latest --repo OWNER/REPO` | Request [latest public release metadata](https://docs.github.com/en/rest/releases/releases#get-the-latest-release) and the named ZIP from GitHub. Verify the digest when supplied and look up that tag locally. No authentication or upload. |
| `--gh` | Run [gh skill publish --dry-run](https://cli.github.com/manual/gh_skill_publish) in an isolated metadata copy. For a nested skill the scan starts at its parent, usually `.agents/skills`. Remote settings and signing remain unchecked. |
| `--check-install` | Run the trusted `skills` executable on PATH against the local repository. |
| `--skills-cli PATH` | Use a local executable or Node.js entry point instead. |
| `--npx` | Download and run `skills@1.11.0` through npx with an isolated temporary npm cache. Use only with trusted sources and authorized network access. |
| `--public-install` | Add to one installer option with `--repo` and either `--tag` or `--latest`. Install the selected tag and the default branch from GitHub in two additional temporary projects. Requires network access, Git and Skills CLI with lockfile v2 support. |
| `--zip FILE` | Compare paths and uncompressed file contents. Older deflated ZIPs remain readable. |
| `--require-canonical` | With `--zip`, compare every byte against a fresh Publisher build in memory. Use this in CI for an independent ZIP builder. `--gate` applies this check automatically when given a candidate. |
| `--manifest FILE` | With `--zip`, verify the manifest, including version, repository, filenames, sizes and hashes. Repeat any `--repo` and `--asset` overrides. Use `--expect-version 1.2.0` when the changelog is missing or the version is provisional. |

Choose one of `--check-install`, `--skills-cli` or `--npx`. Each runs [Skills CLI](https://github.com/vercel-labs/skills) with `add`, `--copy` and an explicit client in a fresh temporary project for each selected client. The helper isolates home directories, disables CLI telemetry and compares each installed folder with the source. File placement alone cannot establish discovery or task completion.

For a public check, the tagged installation must match the local tag commit, entry path and file contents. The default branch is compared with your working folder. A newer local revision may explain a difference. The report records both public commit IDs. Codex and Antigravity share a destination in this test. Claude Code uses a separate path. The checks never run installed code.

## Check the package

Start with `audit`. Use `--strict` to enforce package conventions in a clean snapshot or CI. Both modes report packaging errors, additional release issues, recommendations and evidence. An unrequested external tool stays marked `not run`. Strict mode alone never enables a download.

| Evidence | Standard | Strict |
|---|---|---|
| Invalid instructions, unsafe files, missing distribution license, failed installer or wrong candidate contents | Block | Block |
| Requested tool unavailable, unresolved requested tag or public ZIP differing from its tag | Flag | Block |
| New candidate reuses a version tag, falls below the highest local version tag or lacks matching release notes | Flag | Block |
| Missing README body, versioned changelog or test sources, or supplied workflows with no detected jobs | Flag | Block |
| Unknown header fields, placeholder repository names, conflicting install links or wrong candidate ZIP filename | Flag | Block |
| Ignored package files or install file changes against HEAD | Flag | Block |
| Possible unused resources or existing installation differs from the expected layout | Advise | Advise |
| Old release differs from current work but matches its own tag | Report | Report |
| Missing frontmatter license, a repository notice absent from a directory install, or missing documentation signals | Advise | Advise |

Test signals include source files in `tests/`, `test/`, `qa/` or `evals/`. Instructions without scripts can supply a nonempty list of input/output or prompt/expected_output pairs in `evals/*.json`. A project can prepare a local candidate before configuring CI. The release gate requires actual CI results for scripts or configured workflows. Review heuristic findings, especially dynamically constructed file paths. A source export has no Git baseline. An initial checkout without HEAD reports untracked files as information. Build metadata is supported and does not increase SemVer precedence. A shallow clone can omit tags. Use a full checkout with tags when checking version availability. Keep repository tools outside the skill directory.

## Check packaged behavior

JSON reports separate `package_status` and `package_errors` from `policy_issues` and advisory `recommendations`. The release gate requires both package and policy checks to pass. A missing changelog can block a release even when the archive works.

A nested skill can bundle direct `evals/*.json` files up to 1 MiB each. Each file must contain a nonempty list of records or an object with an `evals` list. Records need a text prompt, input or query plus an output, expected_output or boolean should_trigger. Review examples for private data. Repository-level evals stay outside root-layout packages.

The static review checks common literal Python resource paths and flags potential disclosure through previews or diffs. For JavaScript, it looks for calls in output arguments and simple assignments. This is a heuristic. Review dynamic paths, generated files, template literals and data passed through other functions manually.

### Run a trusted script from the ZIP

**Use [probe](.agents/skills/skill-publisher/references/standard.md#trusted-zip-probe) only after reviewing the Python script and its dependencies.** It executes local code with access to the filesystem and network. The temporary directory and reduced environment provide no sandbox.

From the installed publisher folder, supply the source path, the matching archive and its SHA-256 from an independent trusted source. Replace the sample script, arguments and expected fields with those for your reviewed script.

```sh
python3 -IB scripts/publish.py probe "REPO" --zip "CANDIDATE/demo.zip" --sha256 "REVIEWED_SHA256" --script "scripts/check.py" --arg . --expect '{"status":"ok","cases":40}' --json
```

Publisher checks the digest and compares the archive contents with the local package before running the selected script in a temporary copy. Use a skill-relative path under `scripts/`. Repeat `--arg` for each argument, using `--arg=--json` to pass a flag. The script must exit successfully within 20 seconds and return a JSON object of at most 1 MiB on standard output. Every top-level field in the nonempty `--expect` object must match. Publisher hides the script output. A pass covers only this test. Release approval requires separate evidence.

## Prepare a release

> Prepare version 1.2.0 in a new sibling directory. Verify installation, review the changelog and draft a GitHub release for my-org/sample-skill. Do not publish.

`prepare` accepts the comparison and optional tool flags. It uses a single safe GitHub latest-release ZIP filename from the README when available, falling back to `NAME.zip`. Use `--asset custom.zip` to override it. The inner folder always uses the skill name. Versions older than the latest recognized changelog entry or supplied release tag are blocked. For a verification build, add `--rebuild --tag v1.2.0` or `--rebuild --latest --repo owner/sample-skill`. The exact version tag and install files must match, including any supplied release contents. A rebuild does not require identical ZIP compression. Confirm the actual release asset hash separately.

| Local output | Purpose |
|---|---|
| Install ZIP and `SHA256SUMS` | One install folder and the archive digest |
| `MANIFEST.json` | Version, repository, license declaration, entry point, file sizes, per-file hashes and archive hash |
| `audit.md` and `audit.json` | Comparisons, checks, review suggestions and ZIP verification |
| `evidence-template.json` | Empty observations bound to the known candidate identifiers. Keep private. |
| `release-notes.md` and `listing.md` | Editable release notes and directory metadata for owner review |

Exit code `0` means the selected policy passed. In standard mode additional strict issues may remain. `--strict` promotes them to blockers and stops `prepare` before writing any artifacts. Inspect `checks` and `comparisons` before making claims. Code `1` signals a blocker or failed comparison. Code `2` means invalid arguments or an operational error. Use a new directory after an interrupted write.

## Decide whether the release meets policy

From the installed skill folder, check the exact archive with explicit inputs. Replace the paths, version and repository. For an existing release use its exact commit and add `--tag v1.2.0`.

```sh
python3 -I scripts/publish.py audit "/source/project" --gate --require-bilingual --repo owner/sample-skill --expect-version 1.2.0 --zip "/build/sample-skill.zip" --manifest "/build/MANIFEST.json"
```

This first pass lists missing observations. The [release gate guide](.agents/skills/skill-publisher/references/release-gate.md) explains how to obtain evidence for the exact Git commit, ZIP digest, repository, version, clients and channels. Repeat the same command with `--evidence "/review/results.json" --evidence-sha256 TRUSTED_SHA256`. Obtain the digest independently from a trusted job or reviewer. A digest alone cannot authenticate a result. Keep policy, test execution and review outside the untrusted target.

| Gate result | Meaning |
|---|---|
| `PASS` · 0 | All required checks passed for the selected scope. Publication still requires owner approval. |
| `FAIL` · 1 | A required check failed or evidence conflicts with the candidate. |
| `UNKNOWN` · 3 | Required evidence is missing, skipped or incomplete. |
| `N/A` | The check is outside policy. The report includes the reason. |

For a bounded [GitHub Actions check](.agents/skills/skill-publisher/references/release-gate.md#ci-queues), add `--ci-run ID` and one `--require-job NAME` per required job to the gate. The check uses a 20-second total API budget and never polls or schedules jobs. Inspect `ci_snapshot` in JSON or the GitHub Actions section in Markdown. Missing capacity leaves readiness unknown. A failed test still blocks release.

Only `audit --gate` makes the process exit code depend on release evidence. It implies `--strict`. Plain `audit` and `prepare` can exit 0 while the release remains unresolved. Examine `gate.checks` for source, identity, CI, review, tests, client discovery, activation, near misses and outcomes. The gate never executes the target or an evidence command.

## Add a GitHub Actions check

1. Copy [skill-check.yml](.agents/skills/skill-publisher/assets/skill-check.yml) to `.github/workflows/skill-check.yml` in a single-skill repository.
2. Copy the publisher's [scripts directory](.agents/skills/skill-publisher/scripts) and [license](.agents/skills/skill-publisher/LICENSE) into `.github/skill-publisher/`. The entry point is `.github/skill-publisher/scripts/publish.py`. Leave the publisher's `SKILL.md` out of the target repo.
3. Run `python -I .github/skill-publisher/scripts/publish.py audit . --strict --require-bilingual` locally. Keep the target's functional tests in a separate job. Review the vendored scripts when updating.

For the same file bytes on all runners, set `* text=auto eol=lf` in `.gitattributes` and review existing line endings. Give every matrix entry a unique `slot` and include its digest in `Compare ZIP SHA-256`. For a versioned run, require every build and the comparison to succeed. Missing or malformed values identify the affected slot.

The workflow requests read-only repository access. It checks pushes and pull requests. A manual run with a new version also builds a temporary candidate and verifies its checksum and manifest. Treat this as a package check. No artifacts are uploaded or published. Review the [checkout](https://github.com/actions/checkout/releases/tag/v7.0.1) and [setup-python](https://github.com/actions/setup-python/releases/tag/v7.1.0) pins before updating them.

## Scope and limits

- The helper never pushes, creates tags, publishes or submits listings. Audit and preparation do not execute the audited scripts. Review trusted test commands separately. The [review standard](.agents/skills/skill-publisher/references/standard.md) and [README templates](#bilingual-readmes) cover that work.
- Use a stable, clean checkout. Local files include untracked files. The tag comparison covers install paths and applicable notices. An unsigned manifest and a local tag cannot establish authorship. Git inventory compares install paths and bytes. CRLF-only checkout differences are advisory during packaging. The release gate requires exact source bytes and, on POSIX, matching executable bits. Review names and file modes separately.
- This profile accepts a portable UTF-8 YAML subset. For `name`, use 1–64 characters in total. Separate groups of lowercase ASCII letters and digits with single hyphens. For `description`, use 1–1,024 characters without angle brackets. Optional fields include `license`, `compatibility` (up to 500 characters), `allowed-tools` and a flat string-to-string mapping in `metadata`. Plain, quoted and multiline block strings are supported. Quote ambiguous values. Avoid anchors, tags and complex collections. The header limit is 65,536 characters. Imports, documentation coverage, CI runners, standalone test signals and credential patterns are heuristics. Review dynamic dependencies, privacy, licensing and complex markup manually.
- Text footprint counts bytes and Unicode characters for `SKILL.md` and each UTF-8 reference. The rough estimate uses four characters per token, rounded up per file. Actual context usage depends on language, tokenizer and which references the agent loads.
- The package includes `SKILL.md`, `agents/`, `scripts/`, `references/`, `assets/`, applicable notices and eligible evaluation suites. It requires a nonempty LICENSE or COPYING file. A root entry can cause a directory installer to copy extra repository files. Check the file table before distributing.
- Input limits are 64 MiB per inventory or unpacked ZIP, 128 MiB per supplied ZIP and 1 MiB per README or changelog. External evidence is limited to 1 MiB. Static verification reads stored or deflated members without extracting. New ZIPs use `ZIP_STORED` with sorted paths, fixed timestamps and normalized permissions. They take more space in transit. The installed files take the same space.
- Review reports privately. They can include filenames, metadata, dependency declarations and local changes.

## Development

```sh
python3 -I -B -m unittest discover -s tests -v
```

Use `python3 -IB tests/smoke_package.py "../publisher candidate" 0.8.1` to exercise the exact trusted archive produced above. The test verifies its digest, inventory and bytes against this checkout before running the installed CLI.

The `Compare ZIP SHA-256` job requires matching archive hashes from Linux, macOS and Windows, including the extra Python 3.9 build on Linux. Check the release archive against the digest in that job before publishing.

The [offline workflow](.github/workflows/offline.yml) targets Python 3.14 on Linux, macOS and Windows and Python 3.9 on Linux. Git and Node.js integration tests skip when the tools are absent. For independent placement and metadata checks, run `python3 -I .agents/skills/skill-publisher/scripts/publish.py audit . --strict --require-bilingual --gh --check-install` with trusted CLIs on PATH. Hosted CI and end-to-end client tasks require separate verification.

[MIT license](LICENSE) · [Changelog](CHANGELOG.md)
