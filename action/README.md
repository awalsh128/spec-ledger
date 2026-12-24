# Spec Ledger action

Runs Spec Ledger on a pull request, marks each spec line that your code fails and keeps the report with the run.

## Example

```yaml
permissions:
  contents: read
  checks: write # only for more than 10 errors or 10 warnings

steps:
  - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
    with:
      persist-credentials: false
  - run: docker pull python:3.12-slim
  - uses: awalsh128/spec-ledger/action@<commit>
```

Replace `<commit>` with a full commit hash of this repository. This repository's own CI runs the action as
`uses: ./action`; it has not been run from another repository yet.

## Inputs

| Input               | Default        | Does                                                                                                   |
| ------------------- | -------------- | ------------------------------------------------------------------------------------------------------ |
| `working-directory` | `.`            | The project folder, holding `spec-ledger.yaml`, relative to the workspace                              |
| `strict`            | `false`        | Passes `--strict` to `check`                                                                           |
| `ref`               | empty          | A git ref of this repository to install Spec Ledger from; empty installs the copy the action runs from |
| `github-token`      | `github.token` | Reports more than 10 errors or 10 warnings as a check run; empty skips the check run                   |

## Outputs

| Output                | Is                                                                                                                                       |
| --------------------- | ---------------------------------------------------------------------------------------------------------------------------------------- |
| `failing-clauses`     | The number of `failing` clauses. Set whether `check` passes or fails; unset only when Spec Ledger cannot be installed or its report read |
| `report-artifact-url` | Where the report's artifact is downloaded from; empty when nothing was uploaded                                                          |

## What it does

1. Installs Spec Ledger with the `uv` on the PATH, or with a pinned uv release whose SHA-256 it checks.
2. Runs `spec-ledger check`, then `spec-ledger report --fresh --json`, so evidence committed to a branch cannot
   count as a pass.
3. Adds an error on the spec line of each `failing` clause, and a warning on each `source changed`
   or `orphaned` clause. A step shows at most 10 of each; when there are more, all are also reported as a
   check run, which needs `checks: write`.
4. Writes a job summary: the hash of the code checked (one for each language), the count of clauses by status,
   and every clause that is not verified.
5. Adds an error and a summary line for each other reason that `report` fails: a record that cannot be read, or
   a removed clause awaiting confirmation.
6. Uploads the report as an artifact of the run, whether `check` passes or fails, and links it from a notice and
   from the job summary. An upload that fails is a warning and never fails the step.
7. Fails when `check` fails, or when Spec Ledger cannot be installed or its report read.

## The report artifact

The artifact is a zip file of two files:

- `report.md`: the job summary, to read in any text editor.
- `report.json`: everything `spec-ledger report --fresh --json` printed, including the verified clauses.

Open it from the notice, from the end of the job summary, or under **Artifacts** on the run's page, where its
name starts with `spec-ledger-report-` and the job. Downloading it needs a GitHub sign-in and
read access to the repository. The upload needs no permission in the workflow. GitHub Enterprise Server
[does not support it](https://github.com/actions/toolkit/tree/main/packages/artifact#readme), so there the
action only warns.

GitHub masks secrets in the log but not in an artifact's files. `report.json` holds the report as written,
including the reasons for verified clauses, which the log and the summary leave out.

GitHub [keeps artifacts for 90 days by default](https://github.com/actions/upload-artifact#retention-period).
Change that for the repository under **Settings > Actions > General > Artifact and log retention**.

## What it needs

- **Docker on the runner.** Pull the image first, as in the example, so a runner without Docker fails early.
- **The network** for the first run, which builds an image. Your code then runs without it.
- **Your ledgers and failures files committed.**

When to use `strict`, and what each exit code means for a gate, is in the
[user guide](../docs/user-guide.md#-using-it-in-ci).
