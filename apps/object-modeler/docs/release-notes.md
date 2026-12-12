# Review draft release notes

Generate Markdown from the edition's pinned baseline and candidate, the
release profile and the checked-in per-issue change records. Supply a JSON
map of canonical specs issue URLs to the reviewed PR URLs for each issue.
Provide every follow-up PR for an included issue. The notes group those PRs
under the same use case. [Issue change records](github/traceability.md)

```sh
python -m modeler.release_notes \
  --repository /path/to/source-clone --baseline /path/to/baseline.json \
  --candidate "$candidate_sha" --edition pilot-2 \
  --profile /path/to/edition-profile.json --scope incremental \
  --pr-index /path/to/reviewed-prs.json --output /path/to/draft-output
```

Open **Release preview** on the integrated edition to read **Draft release notes**.
Start the Modeler with the edition's `--profile` and set
`--github-publication-scope incremental` for an incremental edition. The
preview includes reviewed PRs whose merge commit is present in that candidate.

Review the Markdown alongside the model preview. Commit editorial changes
to `RELEASE-NOTES.md` on the GitHub promotion PR so reviewers can see the exact
wording. Resolve any missing records, dependencies or PR links before sign-off.
Run the same command with `--reviewed /path/to/reviewed/RELEASE-NOTES.md`,
`--reviewed-from /path/to/draft-output/release-notes.json` and a new output
directory to bind the edited text to the original candidate and profile. Keep
the candidate and profile marker comment in the reviewed Markdown. A reviewed
export with missing or stale inputs exits with a failure status.

A release tag publishes the candidate's authored tree. If that tree includes
an edit outside the selected publication profile, preview shows the edit as a
warning. Include the library in the release profile or review a deferral and
revert its source change before promotion.

Give the release manager the reviewed Markdown and its `release-notes.json`.
The sidecar records the edition, baseline and candidate commits, scope, included
and deferred issues, reviewed PRs, profile digest and Markdown digest. Regenerate
if the candidate, profile, reviewed notes or issue scope changes.
[Release notes standards](https://github.com/OpenTravel/opentravel-specifications/issues/5)
