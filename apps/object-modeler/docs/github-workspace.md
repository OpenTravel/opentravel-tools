# Edit a GitHub model-change issue locally

Create a local clone of the canonical GitHub source. Fetch the published
edition tag and prepare its baseline descriptor. Sign in with `gh auth login`
and use the same GitHub identity assigned to the model-change issue.
[Set up a source baseline](source-baselines.md)

```sh
python -m modeler --model-schemas /path/to/compiler/schemas --work /path/to/local-drafts serve \
  --github-checkout /path/to/source-clone \
  --github-baseline /path/to/baseline.json --github-edition pilot-2
```

1. Open **Open assigned issue** and select the specs issue for the configured
   edition. The Modeler opens a local draft from the future release branch or
   the existing issue branch. The original source checkout stays on its
   current branch.
2. Edit and validate model libraries. Use **Review** to inspect edited files
   and examples. Choose **Sync to GitHub**, enter the release-note summary
   and compatibility impact, and confirm. The Modeler pushes the issue
   branch, creates or reuses its draft PR, and links it to the issue.
3. If the remote changes, export the review patch before refreshing the
   issue branch with standard Git tools. To work from the refreshed branch,
   use a new `--work` directory and reapply the intended changes. The prior
   directory retains the local draft. If a push succeeded but the PR or
   issue link failed, use the same workspace and retry **Sync to GitHub**.
4. To hand off, sync the draft and record the next step on the specs issue.
   After reassignment, the successor opens that issue to load the pushed
   branch into their own local workspace.

The GitHub mode submits issue branches to the configured canonical repository.
Workgroups using DEx can continue to prepare the same issue-linked PRs with
their normal Git tools. [Using GitHub with DEx](https://opentravel.org/using-github-with-dex/)

The local **Revert** operation removes a draft overlay. To undo a change
already on GitHub, submit the reversal as a new model edit or Git commit.
