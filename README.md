# Skill Publisher for AI Agents

Compare the skill in your checkout with the ZIP on GitHub and the copy your agent actually uses. See which files changed, test a fresh install and prepare a release candidate. Use `audit --gate` for a separate release decision. Missing test evidence leaves the release unconfirmed. Publication stays with the owner.

## Install

Run Skills CLI from an empty project. Add `--global` for a personal install.

```sh
npx skills add asv3nd3r/skill-publisher --copy
```

For a local checkout, replace `asv3nd3r/skill-publisher` with its absolute path. To install a verified package, extract `skill-publisher.zip` into `.agents/skills/` for Codex or Antigravity, or `.claude/skills/` for Claude Code. Keep the enclosing `skill-publisher` folder. When reviewing another single-skill repository, install the publisher personally or in a separate project to avoid adding a second entry point.

**Requirements** · Python 3.9+ with the standard library. Local audits and packaging work offline. Optional checks use Git, GitHub CLI or Skills CLI. The `--npx` option needs Node.js 22.20+ and npm. Keep the entire publisher folder together. A release decision needs Git history and independent test results.

Or paste this into your agent.

```text
Install Skill Publisher from the supplied ZIP or local checkout.
Copy the skill-publisher folder with its subfolders into my agent's
skills directory. Preserve existing installations. From the installed
folder, run python3 -I scripts/publish.py --version and verify 0.6.0.
```

> Audit this repository. Compare its latest public release with the local tag and my installed skill folder. Show missing, extra and changed files. Leave everything in place.

Expect a comparison table, packaging blockers, review suggestions and the status of each requested check. Supply the GitHub owner/repository and installed path for this example.

<details>
<summary>Manual installation, invocation and upgrades</summary>

Copy [the skill folder](.agents/skills/skill-publisher) into one of these locations.

| Agent | Project | Personal | Explicit invocation |
|---|---|---|---|
| [Codex](https://developers.openai.com/codex/skills/) | `.agents/skills/` | `~/.agents/skills/` | `$skill-publisher` |
| [Claude Code](https://code.claude.com/docs/en/skills) | `.claude/skills/` | `~/.claude/skills/` | `/skill-publisher` |
| [Antigravity](https://antigravity.google/docs/skills/) | `.agents/skills/` | `~/.gemini/config/skills/` | `/skill-publisher` in the CLI |

The path ends in `skill-publisher/SKILL.md`. On Windows, `~` means your user profile. Version 0.6.0 keeps the previous skill folder name. Replace the entire folder when upgrading from an earlier version. Preserve edits and move the previous folder outside the skills directory before replacing it. Start a new session if needed.

</details>

## Try it locally

From this repository root, choose a fresh output directory and run the following. Use `py -3` on Windows if needed.

```sh
python3 -I .agents/skills/skill-publisher/scripts/publish.py audit .
python3 -I .agents/skills/skill-publisher/scripts/publish.py prepare . --strict --version 0.6.0 --out "../publisher candidate"
python3 -I .agents/skills/skill-publisher/scripts/publish.py audit . --strict --zip "../publisher candidate/skill-publisher.zip" --manifest "../publisher candidate/MANIFEST.json"
```

The self-check packages **16 files** with a single MIT notice. It keeps tests, documentation for maintainers, CI and the manifest outside the installation. The [standalone test](tests/test_publish.py) reproduces the count and runs the extracted helper in two directory layouts.

In a checkout that already has a `v0.6.0` tag, add `--rebuild --tag v0.6.0` to `prepare` to reproduce the tagged files. Use `audit` alone for work in progress.

## Compare a real release

From the installed publisher folder, replace the sample paths and names. Use `--json` on either command for machine-readable results.

```sh
python3 -I scripts/publish.py audit "/source/project" --installed "/skills/sample" --published-zip "/downloads/sample-skill.zip" --tag v1.0.0
python3 -I scripts/publish.py audit "/source/project" --installed "/skills/sample" --latest --repo owner/sample-skill --gh --npx --public-install --strict
```

Read each row from left to right. For example, if the source folder has 4 files and the package adds the repository LICENSE, a fresh folder install can match all 4 files and still be missing the notice relative to the ZIP. Check which channel needs a fix before replacing anyone's files.

| Option | Evidence and side effects |
|---|---|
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
| `--zip FILE` | Require an exact match against the local package. A mismatch blocks verification. |
| `--manifest FILE` | With `--zip`, verify the manifest, including version, repository, filenames, sizes and hashes. Repeat any `--repo` and `--asset` overrides. Use `--expect-version 1.2.0` when the changelog is missing or the version is provisional. |

The three installer options are alternatives. Each runs [Skills CLI](https://github.com/vercel-labs/skills) with `add`, `--copy` and an explicit client in a fresh temporary project for each selected client. The helper isolates home directories, disables CLI telemetry and compares each installed folder with the source. File placement alone cannot establish discovery or task completion.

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

The static review checks common literal Python resource paths and flags potential disclosure through previews or diffs. Dynamic paths, generated files and output handling need manual review. For trusted Python code only, the optional [probe command](.agents/skills/skill-publisher/references/standard.md#trusted-zip-probe) verifies a pinned archive and executes one selected script. It does not sandbox code or grant release approval.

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
python3 -I scripts/publish.py audit "/source/project" --gate --repo owner/sample-skill --expect-version 1.2.0 --zip "/build/sample-skill.zip" --manifest "/build/MANIFEST.json"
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
3. Run `python -I .github/skill-publisher/scripts/publish.py audit . --strict` locally. Keep the target's functional tests in a separate job. Review the vendored scripts when updating.

The workflow requests read-only repository access. It checks pushes and pull requests. A manual run with a new version also builds a temporary candidate and verifies its checksum and manifest. Treat this as a package check. No artifacts are uploaded or published. Review the [checkout](https://github.com/actions/checkout/releases/tag/v7.0.1) and [setup-python](https://github.com/actions/setup-python/releases/tag/v7.1.0) pins before updating them.

## Scope and limits

- The helper never pushes, creates tags, publishes or submits listings. Audit and preparation do not execute the audited scripts. Review trusted test commands separately. The [review standard](.agents/skills/skill-publisher/references/standard.md) and [README outline](.agents/skills/skill-publisher/assets/readme-template.md) cover that work.
- Use a stable, clean checkout. Local files include untracked files. The tag comparison covers install paths and applicable notices. An unsigned manifest and a local tag cannot establish authorship. Git inventory compares install paths and bytes. CRLF-only checkout differences are advisory during packaging. The release gate requires exact source bytes and, on POSIX, matching executable bits. Review names and file modes separately.
- This profile accepts a portable UTF-8 YAML subset. Use a lowercase ASCII name of up to 64 characters, a description of up to 1,024 characters, optional string fields `license`, `compatibility` (up to 500 characters) and `allowed-tools`, and flat string-to-string `metadata`. Plain, quoted and multiline block strings are supported. Quote ambiguous values. Avoid anchors, tags and complex collections. Keep the header under 65,536 characters. Imports, documentation coverage, CI runners, standalone test signals and credential patterns are heuristics. Review dynamic dependencies, privacy, licensing and complex markup manually.
- Text footprint counts bytes and Unicode characters for `SKILL.md` and each UTF-8 reference. The rough estimate uses four characters per token, rounded up per file. Actual context usage depends on language, tokenizer and which references the agent loads.
- The package includes `SKILL.md`, `agents/`, `scripts/`, `references/`, `assets/` and matching notices. It requires a nonempty LICENSE or COPYING file. A root entry can cause a directory installer to copy extra repository files. Check the file table before distributing.
- Input limits are 64 MiB per inventory or unpacked ZIP, 128 MiB per supplied ZIP and 1 MiB per README or changelog. External evidence is limited to 1 MiB. Static verification reads stored or deflated members without extracting. Fixed timestamps and normalized permissions support repeat builds. Compression libraries can produce different archive hashes.
- Review reports privately. They can include filenames, metadata, dependency declarations and local changes.

## Development

```sh
python3 -I -B -m unittest discover -s tests -v
```

Use `python3 -IB tests/smoke_package.py "../publisher candidate" 0.6.0` to exercise the exact trusted archive produced above. The test verifies its digest, inventory and bytes against this checkout before running the installed CLI.

The [offline workflow](.github/workflows/offline.yml) targets Python 3.14 on Linux, macOS and Windows and Python 3.9 on Linux. Git and Node.js integration tests skip when the tools are absent. For independent placement and metadata checks, run `python3 -I .agents/skills/skill-publisher/scripts/publish.py audit . --strict --gh --check-install` with trusted CLIs on PATH. Hosted CI and end-to-end client tasks require separate verification.

[MIT license](LICENSE) · [Changelog](CHANGELOG.md)
