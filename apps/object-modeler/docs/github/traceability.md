# Model change issue traceability

Install the [model change issue form](model-change-form.yml) in `opentravel-specifications` at `.github/ISSUE_TEMPLATE/model-change.yml`. Triage the request there, assign the active editor, and set the milestone to the edition being prepared. Record assignment handoff, scope decisions and deferrals on that issue. Keep the issue open when its PR merges into `next/<edition>`. The publication workflow records the edition and closes shipped issues.

## Describe a change

Put one `Model change issue: <https://github.com/OpenTravel/opentravel-specifications/issues/42>` line in the PR description for each issue that covers the change. Other links in that description can supply context. A description without these lines can use full issue URLs or `OpenTravel/opentravel-specifications#42` references.

Store the record for issue 42 under `.github/model-changes/42.json` in the model repository.

```json
{
  "version": 1,
  "issue": "https://github.com/OpenTravel/opentravel-specifications/issues/42",
  "libraries": [
    {
      "path": "object-model/OTA2.0/source/OTM/example/Offer_1_0_0.otm",
      "objects": ["BusinessObject:Offer"]
    }
  ],
  "summary": "Expose the applicable change policy on offers.",
  "compatibility": "Add an optional field. Existing payloads remain valid.",
  "evidence": ["examples/offer-with-change-policy.json"]
}
```

Paths are relative to the Git repository root. For a renamed library, record both its old and new paths. Use an empty `objects` array for a library-wide change. Evidence points to relevant repository files when available. A follow-up PR can reuse the committed issue record when it already covers the change. The same contract applies to changes from DEx and Object Modeler. [Using GitHub with DEx](https://opentravel.org/using-github-with-dex/)

Record files retain the history of changes that reached the integration branch. A new file or newly claimed library path must accompany an authored model change to that path. Corrections to an existing record also require its open, assigned issue link. To defer an integrated change, submit a PR that links the original issue and reverses the authored change. Keep its record and add a nonempty `deferred_reason`; reviewers can then confirm the revert and exclude the deferred change from the draft notes. Retarget the issue after that PR merges. To resume the change in a later edition, apply the authored change and clear the reason in the linked PR.

## Check the proposed merge

Resolve the current integration branch to a base commit and prepare a merge candidate that includes it. In GitHub Actions, use the PR merge checkout and a history that includes its base. Read the issue metadata using the trusted specifications repository and pass the response as a JSON array of GitHub REST issue objects. Treat the repository and source root as workflow configuration. Use a pinned revision of the validator when a PR contributes the candidate.

```sh
python /path/to/opentravel-tools/apps/object-modeler/modeler/traceability.py \
  --repo /path/to/specifications-checkout \
  --base "$base_sha" --head "$candidate_sha" \
  --source-root object-model/OTA2.0/source --edition 2027A \
  --pr-body /path/to/pr-body.md --issue-metadata /path/to/issues.json
```

The checker reads records and changed paths from Git, then returns the base and candidate SHAs, changed libraries and linked issues. An ineligible issue or uncovered path fails the check with an explanation. A PR with neither authored `.otm` changes nor record edits passes without issue checks. Run the same check again if the integration base advances. `--issue-repository` can point to an explicitly configured synthetic pilot repository.

See the [Object Modeler design](https://github.com/OpenTravel/opentravel-tools/issues/17) and GitHub’s [issue form syntax](https://docs.github.com/en/communities/using-templates-to-encourage-useful-issues-and-pull-requests/syntax-for-issue-forms).

## Install the GitHub check

Copy the [workflow template](model-change-traceability.yml) to `.github/workflows/model-change-traceability.yml` in the specifications repository. Replace `REPLACE_WITH_REVIEWED_OPENTRAVEL_TOOLS_SHA` with the full commit ID of the reviewed Tools implementation and set the source root if the pilot uses another location. The workflow uses its read-only token to retrieve the current PR, branch and issue metadata. It checks that the proposed merge contains the current base and head. Keep the workflow under maintainer review and require the **Check model change traceability** check on up-to-date integration PRs. If an issue’s assignment or milestone changes during review, rerun the check before merging.
