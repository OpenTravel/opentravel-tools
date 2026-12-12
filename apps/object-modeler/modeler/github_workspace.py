"""Open a local workspace and sync its authored changes to an issue PR."""
import json
from pathlib import Path, PurePosixPath
from secrets import token_urlsafe
import subprocess
from tempfile import TemporaryDirectory
from threading import RLock

from .github_source import git, github_repository, integration_branch, verify_baseline
from .git_snapshot import materialize_tree
from .model import META, Workspace, compare, json_bytes, validate, write_atomic
from .traceability import (SPECIFICATIONS_REPOSITORY, linked_issues, pack_change_record,
                           parse_change_record, record_path)


def gh(*arguments, payload=None):
    result = subprocess.run(
        ["gh", *arguments], input=json.dumps(payload) if payload is not None else "",
        capture_output=True, text=True, check=False,
    )
    if result.returncode:
        raise ValueError(result.stderr.strip() or "GitHub CLI request failed")
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise ValueError("GitHub CLI did not return the expected JSON") from exc


class GitHubWorkspace:
    def __init__(self, checkout, baseline, edition, work, schemas, remote="origin"):
        self.checkout = Path(checkout).resolve()
        self.baseline = baseline
        self.edition = edition
        self.branch = integration_branch(edition)
        self.remote = remote
        self.directory = Path(work).resolve() / "github" / edition
        self.schemas = schemas
        self.lock = RLock()
        self.workspace = None
        self.state = None
        self.state_path = None
        self.token = None

    def git_remote(self, *arguments):
        return git(self.checkout, "-c", "credential.helper=", "-c",
                   "credential.helper=!gh auth git-credential", *arguments)

    def check_push_destination(self):
        url = git(self.checkout, "remote", "get-url", "--push", "--", self.remote).strip()
        repository = github_repository(url)
        if repository is None or repository.casefold() != self.baseline.repository.casefold():
            raise ValueError("The Git push remote must point to the canonical GitHub model repository")

    def status(self):
        info = {"edition": self.edition, "branch": self.branch, "repository": self.baseline.repository}
        if self.state is None:
            return info
        return {**info, **{key: self.state.get(key) for key in ("issue", "title", "base", "head", "pr")},
                "token": self.token,
                **(self.state.get("last_submission") or {})}

    def assigned_issues(self):
        values = gh("issue", "list", "--repo", SPECIFICATIONS_REPOSITORY, "--assignee", "@me",
                    "--milestone", self.edition, "--state", "open", "--limit", "100",
                    "--json", "number,title,url")
        return values

    def user_and_issue(self, number):
        user = gh("api", "user")
        issue = gh("api", f"repos/{SPECIFICATIONS_REPOSITORY}/issues/{number}")
        if ("pull_request" in issue or issue["state"] != "open"
                or user["login"].casefold() not in {person["login"].casefold()
                                                  for person in issue["assignees"]}
                or (issue.get("milestone") or {}).get("title") != self.edition):
            raise ValueError(f"Issue #{number} must be open, assigned to {user['login']}, "
                             f"and part of the {self.edition} milestone")
        return user, issue

    def refs(self, topic):
        refs = [f"refs/heads/{branch}" for branch in (self.branch, topic)]
        output = self.git_remote("ls-remote", "--refs", "--", self.remote, *refs)
        values = dict(reversed(line.split("\t", 1)) for line in output.splitlines() if line)
        return values.get(refs[0]), values.get(refs[1])

    def fetch(self, branch, expected):
        self.git_remote("fetch", "--no-tags", "--", self.remote, f"refs/heads/{branch}")
        fetched = git(self.checkout, "rev-parse", "--verify", "FETCH_HEAD").strip()
        if fetched != expected:
            raise ValueError(f"{branch} advanced while it was fetched. Try opening the issue again.")

    def open(self, number):
        if type(number) is not int or number <= 0:
            raise ValueError("Select an assigned specifications issue")
        _, issue = self.user_and_issue(number)
        topic = f"modeler/{self.edition}/issue-{number}"
        verify_baseline(self.checkout, self.baseline, self.remote)
        root = self.directory / str(number)
        root.mkdir(parents=True, exist_ok=True)
        state_path = root / "session.json"
        if state_path.is_file():
            state = json.loads(state_path.read_text(encoding="utf-8"))
            if (state["issue"] != number or state["topic"] != topic
                    or state["baseline"] != self.baseline.commit):
                raise ValueError("This workspace was opened against a different source or edition")
        else:
            base, head = self.refs(topic)
            if base is None:
                raise ValueError(f"No {self.branch} branch found on {self.remote}")
            self.fetch(self.branch, base)
            git(self.checkout, "merge-base", "--is-ancestor", self.baseline.commit, base)
            if head:
                self.fetch(topic, head)
                try:
                    git(self.checkout, "merge-base", "--is-ancestor", base, head)
                except ValueError:
                    raise ValueError(f"Merge {self.branch} into {topic} in Git before resuming") from None
            source_head = head or base
            state = {"issue": number, "title": issue["title"], "url": issue["html_url"],
                     "base": base, "topic": topic, "head": head,
                     "baseline": self.baseline.commit, "source_head": source_head}
        workspace = self.open_snapshot(root, state["source_head"])
        if not state_path.is_file():
            write_atomic(state_path, json_bytes(state))
        self.state, self.state_path, self.workspace = state, state_path, workspace
        self.token = token_urlsafe(18)
        return self.status()

    def open_snapshot(self, root, commit):
        snapshots = root / "source"
        snapshots.mkdir(exist_ok=True)
        snapshot = snapshots / commit
        if not snapshot.exists():
            with TemporaryDirectory(prefix=".snapshot-", dir=snapshots) as directory:
                tree = materialize_tree(self.checkout, commit, Path(directory) / "tree",
                                        root=self.baseline.path)
                tree.rename(snapshot)
        return Workspace(snapshot, root / "draft", self.schemas)

    def _stale(self, base, head, state):
        if base != state["base"] or head != state["head"]:
            raise ValueError(
                f"{self.branch} or {state['topic']} changed on GitHub. Local edits are saved. "
                "Export the review patch and refresh the issue branch in Git before syncing."
            )

    def _candidate(self, user, state, summary, compatibility, evidence):
        workspace = self.workspace
        keys = workspace.edited()
        previous = state["head"] or state["base"]
        with TemporaryDirectory(prefix="modeler-sync-") as directory:
            stage = (Path(directory) / "source").resolve()
            git(self.checkout, "worktree", "add", "--detach", "--", stage, previous)
            try:
                base = stage / self.baseline.path
                record = record_path(state["issue"])
                file = stage / record
                if not file.resolve().is_relative_to(stage) or file.is_symlink():
                    raise ValueError("The issue record path in the branch is unsafe")
                if file.is_file():
                    stored = parse_change_record(file.read_bytes())
                    entries = {item["path"]: set(item["objects"]) for item in stored["libraries"]}
                else:
                    entries = {}
                for key in keys:
                    root = workspace.read(key)
                    validate(root, workspace.schemas)
                    target = workspace.get_path(base.resolve(), key)
                    if not target.is_relative_to(stage):
                        raise ValueError("The model source path in the branch is unsafe")
                    content = workspace.data(key)
                    if target.is_file() and target.read_bytes() == content:
                        continue
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(content)
                    path = (PurePosixPath(self.baseline.path) / key).as_posix()
                    old = workspace.get_path(workspace.source, key)
                    if old.is_file():
                        identities = (change["path"][0][:2] for change in compare(workspace.read(key, baseline=True), root)
                                      if change["path"] and change["path"][0][0] not in META)
                    else:
                        identities = ((member["kind"], member["name"])
                                      for member in workspace.metadata(key, root)["members"])
                    entries.setdefault(path, set()).update(f"{kind}:{name}" for kind, name in identities if name)
                if not entries:
                    raise ValueError("Save a model change before syncing")
                paths = [(PurePosixPath(self.baseline.path) / key).as_posix() for key in keys]
                draft_notes = workspace.work / "modeler-changes.json"
                if draft_notes.is_file():
                    relative_notes = PurePosixPath(self.baseline.path) / draft_notes.name
                    notes = stage / relative_notes
                    if not notes.resolve().is_relative_to(stage) or notes.is_symlink():
                        raise ValueError("The publication examples path in the branch is unsafe")
                    notes.write_bytes(draft_notes.read_bytes())
                    paths.append(relative_notes.as_posix())
                    if any(note.get("examples") for note in workspace.notes()):
                        evidence = sorted(set(evidence + [relative_notes.as_posix()]))
                libraries = [{"path": path, "objects": sorted(objects)} for path, objects in sorted(entries.items())]
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(pack_change_record(state["url"], libraries, summary, compatibility, evidence))
                paths.append(record.as_posix())
                git(stage, "add", "--", *(f":(literal){path}" for path in paths))
                if not git(stage, "diff", "--cached", "--name-only").strip():
                    return previous
                email = f"{user['id']}+{user['login']}@users.noreply.github.com"
                git(stage, "-c", f"user.name={user['login']}", "-c", f"user.email={email}",
                    "commit", "-m", f"Update model for specifications issue #{state['issue']}")
                commit = git(stage, "rev-parse", "--verify", "HEAD").strip()
                git(self.checkout, "update-ref", f"refs/modeler/{self.edition}/{state['issue']}", commit)
                return commit
            finally:
                git(self.checkout, "worktree", "remove", "--force", "--", stage)

    def _find_pr(self, topic):
        repo = self.baseline.repository
        owner = repo.split("/", 1)[0]
        return gh("api", "--method", "GET", f"repos/{repo}/pulls", "-f", "state=open",
                  "-f", f"head={owner}:{topic}", "-f", f"base={self.branch}")

    def _link_pr(self, state, issue, summary, user):
        repo = self.baseline.repository
        prs = self._find_pr(state["topic"])
        if prs:
            pr = prs[0]
            if state["issue"] not in linked_issues(pr.get("body") or ""):
                raise ValueError("The existing pull request must link to this specifications issue.")
        else:
            pr = gh("api", "--method", "POST", f"repos/{repo}/pulls", "--input", "-", payload={
                "title": issue["title"], "head": state["topic"], "base": self.branch, "draft": True,
                "body": f"Model change issue: <{state['url']}>\n\n{summary}",
            })
        comment = f"Object Modeler PR for {self.edition}: {pr['html_url']}"
        endpoint = f"repos/{SPECIFICATIONS_REPOSITORY}/issues/{state['issue']}/comments"
        pages = gh("api", "--paginate", "--slurp", endpoint)
        if not any(record.get("body") == comment and record.get("user", {}).get("login") == user["login"]
                   for page in pages for record in page):
            gh("api", "--method", "POST", endpoint, "--input", "-", payload={"body": comment})
        return pr["html_url"]

    def sync(self, summary, compatibility, evidence):
        if self.state is None:
            raise ValueError("Open an assigned issue first")
        if not isinstance(evidence, list):
            raise ValueError("Supply evidence as a list of repository-relative paths")
        self.check_push_destination()
        state = self.state
        user, issue = self.user_and_issue(state["issue"])
        base, head = self.refs(state["topic"])
        pending = state.get("pending")
        if not pending:
            self._stale(base, head, state)
            with self.workspace.editing():
                commit = self._candidate(user, state, summary, compatibility, evidence)
            if commit == state["base"] and state["head"] is None:
                raise ValueError("Save a model change before syncing")
            pending = {"commit": commit, "summary": summary, "compatibility": compatibility,
                       "evidence": evidence}
            self.save_state({**state, "pending": pending})
        commit = pending["commit"]
        if head != commit:
            self._stale(base, head, state)
            ref = f"refs/heads/{state['topic']}"
            git(self.checkout, "merge-base", "--is-ancestor", state["head"] or state["base"], commit)
            self.git_remote("push", f"--force-with-lease={ref}:{state['head'] or ''}", "--",
                            self.remote, f"{commit}:{ref}")
        url = self._link_pr(state, issue, pending["summary"], user)
        finished = {**state, "head": commit, "source_head": commit, "pr": url,
                    "last_submission": {key: pending[key]
                                        for key in ("summary", "compatibility", "evidence")}}
        finished.pop("pending", None)
        workspace = self.open_snapshot(self.state_path.parent, commit)
        with workspace.editing():
            self.save_state(finished)
            self.workspace = workspace
            for key in [*workspace.edited(), "modeler-changes.json"]:
                draft, source = workspace.work / key, workspace.source / key
                if (draft.is_file() and not draft.is_symlink() and source.is_file()
                        and draft.read_bytes() == source.read_bytes()):
                    draft.unlink()
        return self.status()

    def save_state(self, state):
        write_atomic(self.state_path, json_bytes(state))
        self.state = state
