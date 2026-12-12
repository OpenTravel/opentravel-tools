# DEx transition pilot

The pilot tests whether OpenTravel modelers can move their authoring work to Object Modeler while using the same GitHub contribution process. In both routes an editor opens local authored `.otm` libraries, pushes changes to a branch or fork and submits a pull request for the library maintainer. DEx editors use their existing GitHub tools for the push and pull request. Object Modeler offers an issue-linked sync action. [OpenTravel’s GitHub workflow for DEx](https://opentravel.org/using-github-with-dex/) · [Workflow design](https://github.com/OpenTravel/opentravel-tools/issues/17)

## Set up the pilot

- Run the public pilot with synthetic libraries in an approved GitHub sandbox. The source owner can arrange a private pilot with representative real source and an approved audience for code, diffs, build logs and artifacts. The OpenTravel Board must record the approved source inventory and license before canonical public authoring or publication. [Source publication approval](https://github.com/OpenTravel/opentravel-specifications/issues/4)
- Choose a single published baseline tag and full commit SHA, its authoring root, the matching published reference, and the release profile for the future edition. Prepare `next/<edition>` from the verified baseline and record the integration SHA used to start both editing passes. Use equivalent library scope and compiler settings across the comparisons. Record the LibraryModel format, installed DEx build, Modeler revision and compiler revision for each route. [Validate the source baseline](source-baselines.md)
- Name the designated editor, independent model reviewer, and release manager. Arrange for two people to practice the editor handoff. Only one editor changes model data during each pass. Have a reviewer with read access exercise preview and inspect the approval evidence.
- Record the business need, expected behavior, affected libraries and assigned editor on each pilot issue. Give each issue the target edition milestone and approved acceptance scenarios. In a synthetic sandbox, use equivalent issue records and branch protections. Modeler sync looks up issues in `OpenTravel/opentravel-specifications`. For a pilot whose issues live only in a sandbox, use the local bare-Git and simulated GitHub transport in `tests/test_github_workspace.py` to exercise Modeler sync. Use the sandbox for the manual GitHub workflow and checks. [Issue and PR traceability](github/traceability.md)

## Run the authoring comparison

1. Select a representative change for each of the following tasks. Include a small concrete example so reviewers can compare the resulting behavior.

   | Task | What to compare |
   | --- | --- |
   | Create a version of an existing library | Original version remains intact, draft status, version and filename, previous-version reference, and namespace. |
   | Edit a cross-library reference | Import or include, file hint, dependency version, facet, type and cardinality resolve in the intended library. |
   | Edit a resource and a service definition | Model structure and the corresponding REST/OpenAPI, XML Schema or SOAP/WSDL contract for the release scope. |
   | Add or update an example | Example association, conformance result and observable behavior from the acceptance scenario. |
   | Generate the publication | Library inventory and dependencies, covered contracts, operation and schema differences and release scope. |

2. **DEx route.** Open a local branch or fork from the recorded integration commit and edit the authored libraries with DEx. Use its normal local versioning and validation workflow. Inspect the Git diff, commit the relevant authored files and the issue change record, and push the branch using the workgroup’s usual GitHub tools. Open a PR manually against `next/<edition>`, link the issue, and request the library maintainer’s review. Capture the DEx build identifier and export artifacts for the comparison. [DEx contribution workflow](https://opentravel.org/using-github-with-dex/)
3. **Object Modeler route.** Starting from the same integration commit, use a separate issue branch in the configured source repository. Open the assigned issue and edition in the local Modeler, repeat the same edit and validate it. Review the proposed files in Modeler, then use GitHub sync to create or update the linked draft PR against `next/<edition>`. Record the authored and publication artifacts. Use separate rehearsal PRs for the two equivalent edits and select one reviewed variant for integration. [Issue-linked GitHub sync](https://github.com/OpenTravel/opentravel-tools/issues/20)
4. Check that both PR routes use the same issue form, change record, technical checks and independent review. Verify that landing a change on the integration branch leaves the issue open and linked to the PR. Capture check run and review links from both routes.
5. Compare the authored and generated results. Check library version, status and dependency metadata in the raw source alongside semantic diff results. Review a DEx export and the equivalent Modeler publication using the same reference profile and comparable contract formats. Record any intended representation differences and have reviewers assess their consumer impact.

From `apps/object-modeler`, run the existing CLI against captured snapshots and generated artifacts. Use a new output path for each build.

```sh
python -B -m modeler diff "$dex_authored" "$modeler_authored" --output "$model_diff"

python -B -m modeler \
  --source "$modeler_authored" --model-schemas "$model_schemas" --work "$new_work" \
  publish "$modeler_publication" --profile "$release_profile" \
  --compiler-lib "$compiler_lib" --reference "$published_baseline"

python -B -m modeler check "$modeler_publication" --independent-xml
python -B -m modeler compare-exports "$dex_publication" "$modeler_publication" \
  --output "$publication_comparison"
```

Inspect removed, added and changed contracts and their dependency paths in the comparison. Validate an affected example and review the version, lifecycle status and import resolution independently of the generated output. Capture the compiler and profile identifiers with the results. [Modeler export and validation](../README.md#export-and-validate)

## Exercise the release workflow

| Scenario | Pilot action | Evidence to retain |
| --- | --- | --- |
| Editor handoff | The outgoing editor syncs an issue-linked draft PR and adds the next action to the issue. Reassign the issue and have the incoming editor open the same draft and continue. | Assignment and handoff timeline, draft PR URL and the branch SHA both editors used. |
| Stale sync | Advance the approved synthetic integration branch after the modeler opens a local draft. Try syncing, then refresh the Git checkout and reapply or reconcile the draft before retrying. | Stale feedback, matching local change before and after the hold, new base SHA and the existing PR updated on retry. |
| Preview and draft notes | Open the integration candidate and one individual PR in Release preview. Check the displayed refs, semantic diff, issue and PR links, and draft Markdown. Advance the candidate again to check that prior evidence is marked stale. | Candidate SHA, PR base and head SHAs, notes provenance and matching check links. |
| Business acceptance failure | Introduce a synthetic behavior that passes schema or contract validation but misses an issue expectation. For example, a valid offer has USD where the acceptance scenario requires EUR. Run candidate assessment and record the reason it holds release. | Passing fixture conformance, unmet acceptance with artifact and field reference, and a candidate-bound HOLD report. |
| Deferred issue | Defer a change with a recorded reason. Verify that the candidate notes omit it from shipped changes and that the release leaves it open on the next target milestone. | Issue timeline, notes and manifest entry, and resulting open state and milestone. |
| Approved synthetic edition | Resolve or defer all blocking scenarios and verify a new pinned candidate. Have the independent reviewer approve the exact evidence and promotion PR. Prepare the checksummed bundle. An authorized sandbox release manager can publish it and confirm that shipped issues close with release links. | Approved evidence hashes, promotion and target SHA, manifest, asset checksums, tag and release URLs, and shipped issue state. |

Use the existing candidate assessment and promotion commands. Retain the exact reviewed publication bytes with the evidence and record whether any release state was exercised through simulation or in the approved sandbox. [Candidate assessment](release-assessment.md) · [Release promotion](https://github.com/OpenTravel/opentravel-tools/issues/24)

## Record evidence and decide on the transition

Keep a reviewed pilot record in the approved location. Repeat the checklist for each approved source and editing environment.

- [ ] **Inputs.** Record source repository and root, baseline tag and SHA, initial integration SHA, Modeler revision, installed DEx version, compiler revision, profile and candidate scope.
- [ ] **People and roles.** Record the participating OTA modelers, issue assignments and handoff, independent reviewer, source owner and release manager.
- [ ] **Equivalent authoring.** Link both sets of PRs and check results. Record expected and observed version, lifecycle, reference, resource/service and example behavior. Link any differences to the affected library, contract, fixture or application evidence.
- [ ] **Review and release.** Link the preview evidence, scoped notes, business acceptance HOLD, subsequent approval, manifest and checksums. Record the shipped and deferred issue dispositions and which GitHub operations were simulated or performed.
- [ ] **Parity gaps.** File issues with reproducible evidence, owners and a disposition for any gap that affects adoption. Record the candidate or milestone used to close each blocking gap.
- [ ] **Decision.** Record modeler and release-owner sign-off on using Object Modeler for the agreed workflows. Link the decision and any follow-up work on the Modeler user guide. [Object Modeler user guide](https://github.com/OpenTravel/opentravel-tools/issues/15)

A synthetic compiler run and simulated GitHub transitions cover the tooling path. The transition decision still needs a hands-on DEx desktop comparison with representative OpenTravel workflows, reviewed outputs from both editor routes, and OTA modeler and release-owner sign-off. Canonical rollout also needs the Board source and license decision and the approved specifications branch and release configuration.
