# Source baselines and release branches

An edition baseline identifies an authored OpenTravel 2.0 snapshot and its
corresponding publication. The authored snapshot contains the editable
`.otm` libraries, including the dependencies required by the approved
scope. The generated publication can be full or incremental.

## Record an edition baseline

Before the first tag, the source owner reviews the authored library inventory
and dependency closure, including which library versions correspond to the
last published edition. Run the Modeler's publication checks with the reviewed
release profile. Record the publication ID and the result with the edition.
[Publication and validation](../README.md#export-and-validate)

Store a version 1 baseline descriptor with the release inputs. The commit is
the full commit SHA that the edition tag resolves to. Use the repository's
canonical GitHub owner and name and a POSIX path relative to that repository.
A path of `.` identifies the checkout root.

```json
{
  "version": 1,
  "repository": "OpenTravel/example-model",
  "path": "object-model/OTA2.0/source",
  "tag": "ota2-pilot-1",
  "commit": "0123456789abcdef0123456789abcdef01234567",
  "publication": "pilot-1",
  "scope": "full"
}
```

From the Modeler app directory, verify the previously fetched tag and
integration branch. In a fork, pass the remote for the canonical source,
such as `--remote upstream`.

```sh
python -m modeler verify-baseline /path/to/baseline.json \
  --checkout /path/to/specifications --edition pilot-2
```

The command checks the configured remote, resolves the tag, and lists the
authored libraries recorded in the tagged tree. When an edition is supplied,
it also confirms the fetched integration commit descends from that tag.
Use the publication checks to verify the inventory's model dependencies and
generated contracts.

## Configure the branch and tag policy

1. The source owner records the approved baseline. A repository administrator
   configures protection for `main`, `next/*` and the edition tag convention.
   Set Architecture Committee review and the required check names on
   integration and promotion PRs as the respective checks become available.
2. The release manager creates `next/<edition>` at the verified baseline
   commit. The editor submits an issue-linked topic branch to that branch.
   Confirm a representative PR is subject to the expected review and checks.
3. The release manager opens a promotion PR to `main` and verifies that the
   final edition tag and artifacts match the approved candidate. The new
   published source tag becomes the starting point for the next edition.
   [GitHub rulesets](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets)

## Pilot and canonical rollout

Use fictional libraries for a public pilot. The Modeler tests exercise a
synthetic edition with a real Git tag and candidate ref, including a stale
tag, a missing integration ref, and unrelated history. Use a GitHub sandbox
with administrator approval to verify review and status-check enforcement.
Restrict real-source files, diffs, logs and artifacts to the approved
audience during a private pilot.

Publish the canonical authored source in the specifications repository after
the Board records the approved inventory and license. Perform the live
branch and tag setup with the source owner and repository administrators.
[Source publication decision](https://github.com/OpenTravel/opentravel-specifications/issues/4)
