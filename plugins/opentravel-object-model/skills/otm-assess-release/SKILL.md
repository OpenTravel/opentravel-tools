---
name: otm-assess-release
description: "Assess a pinned OpenTravel 2.0 candidate using specifications issues, model changes, generated contracts and fixture results. Report which acceptance scenarios are met, unmet or unverified, cite the evidence, and identify compatibility and migration risks for reviewers."
license: Apache-2.0
metadata:
  version: "0.1.0"
---

# Assess an OpenTravel release candidate

Use the supplied `assessment.json`, baseline and candidate revisions, issue requirements, semantic diff, generated artifacts and check results. If the evidence has yet to be built, ask for the exact inputs and use the [Modeler assessment instructions](https://github.com/OpenTravel/opentravel-tools/blob/main/apps/object-modeler/docs/release-assessment.md) to understand the expected evidence. Prefer reading supplied artifacts. A standalone skill can read an existing report without a Modeler installation.

1. Identify the published baseline, candidate commit, profile and included issues from the assessment. Verify that issue links, checks and publication evidence all refer to the selected candidate. Mark evidence from a different candidate as stale.
2. Read each issue's original acceptance scenarios. Match the expected behavior to the semantic diff, generated contracts, example results and documented reviewer evidence. Link each finding to the issue and the exact artifact path and relevant field, fixture, or line. Schema and example conformance establish technical results. Business acceptance also needs evidence for the requested behavior.
3. Report each scenario as **met**, **unmet** or **unverified**. State the observed behavior for unmet scenarios and the evidence needed for unverified scenarios. Flag missing or changed contracts, dependency or fixture failures, and compatibility or migration risks for the intended scope.
4. Summarize which findings would hold release review. Read and summarize human dispositions if supplied. Leave approval, PR and publication state to the authorized human workflow.
