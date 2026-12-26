# Evidence for a release decision

Use this local policy for one completed skill. The portable format checks and the release requirements have different purposes. The gate can check recorded results. It cannot certify the job that produced them, prove a claim in free text or authorize publication.

## Run from a clean commit

Choose the supported clients before testing. The default covers Codex, Claude Code and Antigravity, with both the directory and ZIP installation channels. Repeat `--client codex`, `--client claude-code` or `--client antigravity` to narrow the scope. Use `--zip-only` only for ZIP distribution. Repeat these flags in both commands. An excluded client is outside the decision. For new skills and projects using the [bilingual README standard](standard.md#review-both-languages), keep `--require-bilingual` on both commands. For older single-language projects omit it until adoption.

```sh
python3 -I scripts/publish.py prepare "REPO" --strict --require-bilingual --repo owner/sample --version 1.2.0 --out "CANDIDATE"
python3 -I scripts/publish.py audit "REPO" --gate --require-bilingual --repo owner/sample --expect-version 1.2.0 --zip "CANDIDATE/sample.zip" --manifest "CANDIDATE/MANIFEST.json"
```

Substitute the actual archive name. The second command should return `UNKNOWN` (exit 3) until independently reviewed observations are available. A failed check takes precedence. A successful preparation only establishes that the selected package checks passed. Keep the candidate, private reports and evidence outside the repository.

- Use a full checkout with tags. The release check compares local HEAD, the index, source files, tests and workflows. It checks fetch and push destinations when `origin` exists. A missing HEAD leaves the source unverified. Check remote tag availability independently.
- For an existing release, add `--rebuild --tag v1.2.0` to preparation and `--tag v1.2.0` to the gate. Run from that exact commit. For a historical comparison use `--published-zip` and the corresponding tag. A matching archive from an earlier release cannot stand in for this candidate.
- For a personal project, pass `--expect-login LOGIN` to compare both Git author and committer at HEAD and for the next commit. GitHub noreply addresses provide a metadata check. Other addresses leave the login unverified. In this mode the gate additionally needs `--check-account`, which contacts GitHub via `gh api user`. Use it only with permission. Recheck immediately before a remote action. Shared projects can omit personal policy.
- Use `--verify-cli-version` to require a version observation for unconventional commands. Documented direct invocations of a bundled script with `--version` activate this check automatically.

## Reproducible archives

Build the same commit on Linux, macOS and Windows. Set `* text=auto eol=lf` in `.gitattributes` for tracked text, check existing files and use the default `ZIP_STORED` builder. Give each matrix entry a distinct output key, including separate architectures or Python versions on the same OS. Preserve sorted names, fixed timestamps, Unix modes and exact file bytes. The workflow template checks a new candidate when dispatched with a version. Include `Compare ZIP SHA-256` and each build in the required jobs. A missing or different digest blocks publication. Verify that the agreed digest equals the candidate manifest, `SHA256SUMS` and the downloaded release ZIP. A content match with an older deflated ZIP does not establish byte identity.

The gate rebuilds the candidate in memory and requires byte equality, even for a matching manifest. In CI, check an independent builder with `audit "REPO" --require-bilingual --zip "FILE" --require-canonical`. Plain `--zip` compares file contents and paths. Use `--published-zip` to review earlier releases, including deflated ZIPs.

## CI queues

For a release with GitHub Actions, agree on the required job names before checking results. Use the exact expanded names from the intended workflow matrix. With permission to contact GitHub, add the following arguments to the complete `audit --gate` command, including the candidate, trusted evidence and digest.

```sh
--ci-run 123456789 --require-job "review (ubuntu-latest)" --require-job "review (windows-latest)" --require-job "review (macos-26-intel)" --require-job "Compare ZIP SHA-256"
```

The example matches a manual run of the template with a version. Push and pull request runs of that template omit the ZIP comparison and cannot confirm a release.

The optional check uses `gh api` for one read-only snapshot on github.com. Its requests share 20 seconds. Other explicit audit operations have separate budgets. Without this option the original offline gate remains available. For each workflow, check the commit, run ID and required jobs. Verify the actual assertions, test counts and required steps in the logs before accepting evidence. GitHub can skip conditional steps in successful jobs. A green workflow alone never grants release approval.

- A failed job, failed step or timeout returns `FAIL` even when another job is waiting. Investigate it first.
- A missing, queued, skipped or cancelled job leaves the decision `UNKNOWN`. A cancelled job with no runner and no steps is only classified as `runner_unavailable` when GitHub confirms allocation failure. Show the workflow conclusion separately. Missing access, ambiguous names and more than 100 jobs also leave the snapshot unconfirmed.
- Return immediately with the run link, pending jobs and verified results. Preserve the commit, ZIP, manifest, client results and logs outside the checkout. Continue independent tests while the workflow runs. Do not change the matrix, drop a platform or count local checks as hosted checks.
- No automatic retries. If the owner requests monitoring, agree on a finite budget and stop when it expires. A retry requires authorization and should target only the unavailable job. Recheck the same commit, latest attempt and all required jobs. Refresh independently reviewed CI evidence and its digest before rerunning the gate. A changed commit needs new evidence.
- Keep the release in draft until PASS. An explicit owner exception for this version permits a separate publication decision. Disclose missing checks and retain the actual gate status. Never carry an exception into another release.

## Record real observations

Give a trusted reviewer or an isolated job the exact commit, ZIP, manifest and generated `evidence-template.json`. Review the target code and commands before execution. Use clean projects, synthetic inputs, minimal permissions and no personal credentials. Never run commands copied from an evidence file. Do not accept a result file and matching digest both supplied by the project under review.

Start from a copy of the template. Preserve `schema`, `repository`, `version`, `commit`, `zip_sha256`, `channels` and `clients`. Rebuild from the intended commit if a binding is missing. Each applicable check has a unique key. Leave unobserved checks `UNKNOWN`. Use `FAIL` for observed failures. A `PASS` needs a command or scenario in `case`, observable `expected` and `observed` results, a trace or log identifier in `source` and an ISO 8601 `timestamp` with timezone between commit and review. Keep private logs and sensitive data out of the release.

| Check | What to verify |
|---|---|
| `tests` | Run the suite against the actual candidate. For instructions, evaluate real answers against scenarios. Include success and error cases. |
| `ci` | Required for scripts or a configured workflow. Confirm required jobs ran for this commit. Supply the actual run ID in `run_id`. |
| `review` | Check the diff, public files, license, privacy, intended actions, external access, instructions and distribution claims. For bilingual projects verify the paired examples and translations. |
| `cli_version` | If required, run the installed CLI. Record only the candidate version without a leading v in both result fields. |
| `CLIENT.placement` | Verify every selected channel in clean projects, including paths, file hashes and notices. Include the installer and version in `installer_version`. |
| `CLIENT.discovery` | Confirm the client lists the installed skill as enabled. |
| `CLIENT.activation` | Observe selection on an intended request. Check explicit invocation and a natural request where supported. |
| `CLIENT.near_miss` | Try a similar out-of-scope request with competing skills available. Confirm the client leaves this skill unused. |
| `CLIENT.success` | Perform the intended task from the extracted ZIP. Verify the actual result and side effects. |
| `CLIENT.failure` | Exercise invalid input. Confirm the expected error or clarification, preserved inputs and absence of unintended output. |

For `tests` and `ci` provide integer counts for required checks only. A pass requires `executed` above zero, `failed` zero and `skipped` zero. Use one consistent `client_version` for all stages of each client. Keep placement, discovery and activation distinct. If discovery is the only observable stage, leave task and activation outcomes unknown. Record the model, repetitions and relevant limits in the linked trace.

## Verify a reviewed file

Obtain the file digest through an independently trusted channel, for example a protected job output after checking provenance. The digest verifies the bytes selected by that reviewer. Anyone able to choose both the file and digest can supply false claims. Do not let the candidate choose the gate options, its own reviewers or the trusted digest.

```sh
python3 -I scripts/publish.py audit "REPO" --gate --require-bilingual --repo owner/sample --expect-version 1.2.0 --zip "CANDIDATE/sample.zip" --manifest "CANDIDATE/MANIFEST.json" --evidence "REVIEW/results.json" --evidence-sha256 "TRUSTED_SHA256" --json
```

Read `gate.checks` for each result. `PASS` (0) covers only this source, archive and scope. `FAIL` (1) records a failed check, malformed evidence or contradiction. Invalid arguments and operational errors use 2. `UNKNOWN` (3) indicates missing confirmation. `N/A` is assigned by policy with a reason. Only 0 satisfies the gate. Publication and each directory submission still require separate owner approval.
