# Promote an OTA 2.0 edition

Practice first with an approved synthetic repository and committed synthetic libraries. Use canonical production mode only after OpenTravel records Board approval for the source inventory and license. The specifications administrators configure the protected integration branch, promotion checks, repository permissions and protected edition tags. An authorized release manager uses their GitHub CLI session for publication. The GitHub promotion review remains an independent approval. [Board source publication decision](https://github.com/OpenTravel/opentravel-specifications/issues/4)

## Freeze and review

1. Freeze the commit of `next/<edition>`. Keep the exact generated publication, assessment, acceptance snapshot, semantic diff, release profile and reviewed Markdown with its notes provenance. The Java compiler embeds build metadata, so retain the reviewed publication bytes. [Candidate assessment](release-assessment.md)
2. Ensure the existing publication gate has designated examples. The compiler's illustrative output alone doesn't supply them. The Modeler publication builder reads assigned examples from `modeler-changes.json` in the committed model source.
3. Have the release manager open a GitHub PR from `next/<edition>` to `main`. Attach the evidence, including `approval.json` with the independent reviewer's GitHub login, per-scenario dispositions and publication ratings. Have the reviewer copy the entire printed evidence line into their **Approve** review on the exact frozen PR head.

```sh
python -B -m modeler.promotion review-token \
  --assessment "$candidate_evidence/assessment.json" \
  --approval "$reviewed_approval" \
  --notes "$reviewed_markdown" \
  --notes-provenance "$reviewed_notes_json"
```

The evidence line binds that approval to the assessment, human dispositions and exact reviewed notes. Reassess and obtain a new independent approval when any reviewed input changes.

## Prepare and publish

After the authorized promotion PR is merged, fetch the verified target commit into the local specifications clone. Include the published baseline tag and both commits in the clone. Use the merge commit shown by GitHub as `target_sha`. Prepare the bundle locally with the following settings.

```sh
promotion_inputs=(
  --repository "$specifications_checkout"
  --mode synthetic
  --baseline "$baseline_descriptor"
  --candidate "$candidate_sha"
  --target "$target_sha"
  --profile "$release_profile"
  --assessment-dir "$candidate_evidence"
  --criteria "$acceptance_snapshot"
  --approval "$reviewed_approval"
  --notes "$reviewed_markdown"
  --notes-provenance "$reviewed_notes_json"
  --promotion-pr "$promotion_pr"
  --next-milestone "$next_milestone"
)
python -B -m modeler.promotion prepare "${promotion_inputs[@]}" --output "$new_output"
```

Omit `--next-milestone` if the candidate has no deferred issues. After governance approval, production uses `--mode production` with the canonical specifications repository. The prepare command checks the tagged source tree, issue records and reviewed report. It packages the unchanged publication, notes, assessment, acceptance scenarios and approvals, and writes the manifest and checksums. It operates locally.

After reviewing the prepared manifest, the release manager explicitly publishes using the same inputs.

```sh
python -B -m modeler.promotion publish "${promotion_inputs[@]}" \
  --confirm-edition "$edition" --release-manager "$github_login"
```

Publish verifies the merged PR and its independent approval before creating or resuming the GitHub draft. It verifies asset bytes, creates or verifies the exact `OTA2.0-<edition>` tag, then publishes. It records the edition and notes on shipped issues and closes them as completed. Deferred issues stay open and move to the supplied open milestone.

Have one release manager run publication for each edition. If a request is interrupted, rerun with the same inputs and the same GitHub identity. Verified attachments and issue status updates are reused. GitHub release assets with a different digest, a different tag target or a new review decision require resolution before the edition can continue. [GitHub release asset verification](https://docs.github.com/en/rest/releases/assets)
