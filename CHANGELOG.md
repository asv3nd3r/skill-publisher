# Changelog

## 0.8.1 · 2026-12-26

- Compare the candidate ZIP byte for byte with a fresh Publisher build during `audit --gate`. Use `audit --zip FILE --require-canonical` to check an independent builder offline. Historical comparisons still accept deflated archives.
- Give each workflow configuration its own output key. Report missing or invalid digests by key and reject an unsuccessful build matrix even when the available hashes agree.
- Read the template manifest as UTF-8 and document LF checkout settings and required job names.

## 0.8.0 · 2026-12-26

- Build install ZIPs with `ZIP_STORED` to keep archive bytes independent of the compression library. Existing deflated ZIPs remain readable.
- Require the same SHA-256 from every OS and both Linux Python versions in CI. The example workflow compares three builds for a versioned manual run.
- Document the release checksum check and test member metadata and compatibility with earlier releases.

## 0.7.2 · 2026-12-26

- Check how JavaScript preview and snippet calls reach diagnostic output. A validator and an unrelated log in the same file no longer trigger a warning.
- Cover nested calls, simple variables and stderr in offline tests. Reports continue to include only locations and reasons.
- Link to the install ZIP and show how to get the full source tree for the first audit in both guides.

## 0.7.1 · 2026-12-26

- Use the same GitHub ZIP targets to compare both READMEs and choose the package filename. Support Markdown links and angle-bracket autolinks.
- Count wrapped dialogue turns and indented prompts. Keep HTML comment examples in code and require result text beyond a heading.
- Complete the Russian CLI, probe and YAML reference. Test both advisory and required documentation reports.

## 0.7.0 · 2026-12-26

- Include English and Russian README templates with language switches, a first request, task examples and follow-up conversations.
- Check both guides offline. Use `--require-bilingual` for new skills and projects that adopt the standard. Keep structural advice optional for earlier projects.
- Apply the standard to this repository and the reusable CI workflow.

## 0.6.0 · 2026-12-17

- Preserve bundled JSON evaluation suites and inspect literal Python resource paths.
- Separate package errors from publisher policy and flag possible diagnostic previews.
- Recognize fenced example prompts and runtime requirements. Add an explicit trusted ZIP probe.

## 0.5.0 · 2026-12-16

- Check one GitHub Actions run with a shared 20-second request budget. Require an explicit job matrix and match the commit and reviewed run ID.
- Distinguish failed steps from pending jobs, missing runners and cancellations. Preserve independent review and local test requirements. No automatic retries.

## 0.4.0 · 2026-12-15

- Separate strict packaging from the evidence-based release gate. Bind external results to a commit, archive digest, version, repository, channels and clients.
- Compare release inputs with HEAD. Add opt-in checks for Git identities and the active GitHub CLI account.
- Tighten header, resource, changelog and test detection. Accept SemVer build metadata, qa tests and instructions-only scenario suites.
- Report possible unused files and edits to personal installations as advice. Allow an explicit installation match requirement.
- Include an evidence template and a guide for trusted checks. All distribution steps remain manual.

## 0.3.0 · 2026-12-15

- Validate multiline descriptions, metadata, field types and length limits with a dependency-free YAML subset.
- Add a strict release profile, check for existing version tags and support explicit verification builds.
- Compare isolated GitHub installs from the selected tag and default branch using Skills CLI 1.11.0.
- Report Git inventory, apparently unused files, README placeholders, text sizes and approximate token counts.
- Include a GitHub Actions workflow for single-skill projects. Keep publication and directory submissions manual.

## 0.2.0 · 2026-12-15

- Compare the source folder, local package, existing installation, release ZIP and local Git tag by file. Report missing, extra and changed paths.
- Check a supplied archive offline or fetch a public GitHub release on request. Verify its digest when provided.
- Test real Skills CLI placement in three temporary projects and GitHub CLI validation on staged metadata.
- Write a separate versioned MANIFEST.json and verify it alongside the candidate ZIP. Detect version regressions and flag naming, licensing, documentation and CI gaps.

## 0.1.0 · 2026-12-15

- Audit a local single-skill repository and separate packaging blockers from review suggestions.
- Compare an install ZIP with local filenames and bytes without extracting it.
- Prepare a checked ZIP, SHA-256 checksum, Markdown and JSON reports, release notes and a directory listing draft.
- Include an English review standard and README outline. All publication steps stay with the owner.
