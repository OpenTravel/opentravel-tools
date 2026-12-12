# Assess a release candidate

Use the acceptance scenarios from the specifications issues to assess an immutable OTA 2.0 candidate. Run the same command for the proposed merge result of an individual PR and for the integrated future release branch. Pass the exact commit of the result under test. Use a clean clone that contains the published baseline and the proposed candidate commit.

## Capture the acceptance scenarios

Create a JSON snapshot from the linked GitHub issues. Review it against the original issue text. Include stable scenario IDs and their expected behavior. The assessor reads the candidate's changed `.github/model-changes/<issue-number>.json` records to determine which issues require evidence. An issue without captured scenarios holds release approval.

```json
{
  "version": 1,
  "baseline_sha": "<full published source commit>",
  "candidate_sha": "<full candidate commit>",
  "issues": [
    {
      "issue": "https://github.com/OpenTravel/opentravel-specifications/issues/123",
      "scenarios": [
        {
          "id": "offer-currency",
          "expectation": "The offer example uses the customer's requested currency.",
          "checks": [
            {"artifact": "examples/offer.json", "pointer": "/currency", "equals": "EUR"}
          ]
        }
      ]
    }
  ]
}
```

A check reads a JSON artifact from the generated publication. Add `"source": "candidate"` to use a repository-relative JSON fixture from the pinned candidate commit. Keep examples sanitized. Use an empty checks list for scenarios that require manual evidence. A differing value or absent location in an available artifact is unmet. Missing artifacts or checks leave a scenario unverified.

## Build and inspect the evidence

Run from the Object Modeler checkout with its Python dependencies, the OpenTravel compiler, its LibraryModel schemas, and Java available.

```sh
python -B -m modeler.assessment build \
  --repository /path/to/specifications-checkout \
  --model-path object-model/OTA2.0/source \
  --baseline "$baseline_sha" --candidate "$candidate_sha" \
  --profile /path/to/release-profile.json \
  --model-schemas /path/to/library-model-schemas \
  --compiler-lib /path/to/compiler-jars \
  --reference-publication /path/to/published-baseline \
  --criteria /path/to/acceptance-snapshot.json \
  --output /path/to/new/candidate-evidence
```

The evidence directory holds `assessment.json`, the semantic `model-diff.json` when the source is valid, and `publication/` when generation completes. It records the selected commits, tool, profile and compiler inputs, authored and dependency checks, publication checks, compatibility, and per-issue scenario results. A technically valid artifact can still produce an unmet acceptance result. Build returns exit 1 for technical failures or an unmet automated scenario, and exit 2 for invalid or unavailable command inputs. CI can retain evidence produced for a failed check with the same visibility as the source.

## Run the specifications repository check

1. In the specifications repository, trigger the check for pull requests into `next/<edition>` and for pushes to that branch. On a pull request, use `GITHUB_SHA` from the `pull_request` event so the assessment tests the proposed merge result. On a push, use the pushed edition commit. Fetch the complete candidate history and published baseline before building. Require the current merge result for integration. [GitHub Actions event revisions](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#pull_request)
2. Resolve the baseline from the approved edition descriptor. Use the corresponding reference publication and the approved release profile. Check out Modeler and the compiler at pinned revisions and prepare the matching LibraryModel schemas. Keep the workflow and build tool revisions under maintainers' control.
3. Capture the acceptance scenarios from the linked specifications issues for the selected commit and run the build command. Name the retained evidence by its candidate SHA and keep artifacts within the source's approved visibility. Retain available evidence on failed checks so reviewers can diagnose the issue or missing inputs.
4. Display the check and evidence for the exact assessed commit. Use the integrated-branch report for release approval and refresh it and the acceptance snapshot after a material input change.

## Record and verify human approval

Review the original issue requirements, report, generated artifacts and compatibility findings. Record the approval in the release PR through a reviewer authorized by the repository rules. Preserve the acceptance snapshot and approved evidence alongside the edition. Use the exact SHA-256 of `assessment.json` as `assessment_sha256`. Record `version: 1`, the reviewer name in `reviewer`, and the overall decision in `approved`. Under `issues`, map each issue URL to its scenario IDs and give each resolved scenario a `status` of `met` with a specific `evidence` location or rationale. Supply the existing Modeler review ratings and evidence in `publication_review`.

```sh
python -B -m modeler.assessment review \
  --candidate "$candidate_sha" \
  --assessment /path/to/candidate-evidence/assessment.json \
  --publication /path/to/candidate-evidence/publication \
  --approval /path/to/human-approval.json
```

The command checks that approval and publication bytes match the assessed candidate and reruns the existing reviewed publication gate. New candidate evidence requires a new approval. Release promotion also verifies the repository's independent reviewer approval and the actual commit to be tagged.
