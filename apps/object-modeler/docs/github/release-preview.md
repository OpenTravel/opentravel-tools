# Preview a release candidate

Open **Release preview** from the Modeler workflow configured with the published source baseline and the edition under preparation. A GitHub account with read access to the source and specifications repositories can inspect a candidate. For a synthetic pilot, pass its issue repository using `--github-preview-issue-repo`.

Start with the integrated edition, or select an open pull request targeting its future release branch. The integrated preview compares the branch tip with the published source tag. The pull request preview compares its pinned head with its merge base on the integration branch and shows the integration tip separately. Working-tree edits remain on the editor’s machine, outside the shared candidate.

To supply matching generated artifacts or publication history, launch the Modeler with `--github-assessment /path/to/assessment.json` or `--github-release-manifest /path/to/release-manifest.json`. Pass the candidate's `--profile` when available.

**Refresh candidate** reads the current GitHub refs. Model differences, checks and generated contracts display the exact commit they use. A check or assessment for a different revision is stale. If the Modeler has a matching assessment and its generated publication, the contract list links the added and changed files and identifies removed contracts. The publication manifest supplies the issues that shipped and any issues recorded as deferred.

The change plan links specifications issues to their pull requests and reviews. When a model or its issue record cannot be read, the view shows the error alongside the available plan and checks so reviewers can see what needs attention. [GitHub-native workflow design](https://github.com/OpenTravel/opentravel-tools/issues/17)
