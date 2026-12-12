"""Verify the edition-tagged authored source used for GitHub model changes."""
from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
from urllib.parse import urlsplit


_REPOSITORY = re.compile(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+")
_COMMIT = re.compile(r"[0-9a-f]{40}")
_EDITION = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


@dataclass(frozen=True)
class SourceBaseline:
    version: int
    repository: str
    path: str
    tag: str
    commit: str
    publication: str
    scope: str

    @classmethod
    def read(cls, filename):
        data = json.loads(Path(filename).read_text(encoding="utf-8"))
        fields = {"version", "repository", "path", "tag", "commit", "publication", "scope"}
        if not isinstance(data, dict) or data.keys() != fields:
            raise ValueError(f"Baseline JSON must contain exactly these fields: {', '.join(sorted(fields))}")
        if type(data["version"]) is not int or data["version"] != 1:
            raise ValueError("Unsupported source baseline version")
        for name in fields - {"version"}:
            value = data[name]
            if (not isinstance(value, str) or not value or value != value.strip()
                    or any(ord(character) < 32 or ord(character) == 127 for character in value)):
                raise ValueError(f"Baseline {name} must be a nonempty string")
        if not _REPOSITORY.fullmatch(data["repository"]):
            raise ValueError("Baseline repository must be a GitHub owner/repository")
        if not _COMMIT.fullmatch(data["commit"]):
            raise ValueError("Baseline commit must be a full lowercase GitHub commit SHA")
        path = PurePosixPath(data["path"])
        if (path.is_absolute() or ".." in path.parts or "\\" in data["path"]
                or path.as_posix() != data["path"]):
            raise ValueError("Baseline path must be a repository-relative POSIX path")
        if data["scope"] not in {"full", "incremental"}:
            raise ValueError("Baseline scope must be full or incremental")
        return cls(**data)


def git(checkout, *arguments):
    """Run a non-interactive local Git operation in the supplied checkout."""
    result = subprocess.run(
        ["git", "--no-replace-objects", "-C", str(checkout), *arguments], stdin=subprocess.DEVNULL,
        env={**os.environ, "GIT_GRAFT_FILE": os.devnull}, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
    )
    if result.returncode:
        detail = result.stderr.decode("utf-8", "replace").strip()
        raise ValueError(detail or f"Git {arguments[0]} failed ({result.returncode})")
    return result.stdout.decode("utf-8", "surrogateescape")


def github_repository(url):
    """Extract the GitHub slug from a supported HTTPS or SSH remote URL."""
    if url.startswith("git@github.com:"):
        slug = url.removeprefix("git@github.com:")
    else:
        try:
            parsed = urlsplit(url)
            port = parsed.port
        except ValueError:
            return None
        if parsed.hostname != "github.com" or parsed.query or parsed.fragment:
            return None
        if parsed.scheme == "https" and not (parsed.username or parsed.password) and port in {None, 443}:
            slug = parsed.path.removeprefix("/")
        elif (parsed.scheme == "ssh" and parsed.username == "git"
              and not parsed.password and port in {None, 22}):
            slug = parsed.path.removeprefix("/")
        else:
            return None
    slug = slug.removesuffix("/").removesuffix(".git")
    return slug if _REPOSITORY.fullmatch(slug) else None


def integration_branch(edition):
    if not isinstance(edition, str) or not _EDITION.fullmatch(edition):
        raise ValueError("Edition must contain only letters, digits, periods, underscores or hyphens")
    if ".." in edition or edition.endswith(".") or edition.endswith(".lock"):
        raise ValueError(f"Invalid Git integration branch for edition {edition}")
    return f"next/{edition}"


def resolve_commit(checkout, ref):
    """Resolve an exact ref and peel an annotated tag to its commit."""
    object_id = git(checkout, "show-ref", "--verify", "--hash", "--", ref).strip()
    return git(checkout, "rev-parse", "--verify", "--end-of-options", f"{object_id}^{{commit}}").strip()


def verify_baseline(checkout, baseline, remote="origin", edition=None):
    """Check the remote identity, tagged commit, source inventory and optional release branch."""
    url = git(checkout, "remote", "get-url", "--", remote).strip()
    actual_repository = github_repository(url)
    if actual_repository is None or actual_repository.casefold() != baseline.repository.casefold():
        raise ValueError(f"Remote {remote} must point to {baseline.repository}")
    ref = f"refs/tags/{baseline.tag}"
    git(checkout, "check-ref-format", ref)
    try:
        commit = resolve_commit(checkout, ref)
    except ValueError:
        raise ValueError(f"Tag {baseline.tag} is unavailable as a commit in this checkout") from None
    if commit != baseline.commit:
        raise ValueError(f"Tag {baseline.tag} points to {commit}, expected {baseline.commit}")

    source_path = PurePosixPath(baseline.path)
    options = ()
    if source_path != PurePosixPath("."):
        try:
            kind = git(checkout, "cat-file", "-t", f"{commit}:{baseline.path}").strip()
        except ValueError:
            kind = None
        if kind != "tree":
            raise ValueError(f"Source path {baseline.path} is not a directory at tag {baseline.tag}")
        options = ("--", f":(literal){baseline.path}")
    inventory = git(checkout, "ls-tree", "-r", "-z", "--full-tree", commit, *options)
    libraries = []
    for entry in inventory.split("\0"):
        if not entry:
            continue
        metadata, _, filename = entry.partition("\t")
        mode, kind, _ = metadata.split()
        if filename.endswith(".otm") and kind == "blob" and mode in {"100644", "100755"}:
            libraries.append(PurePosixPath(filename).relative_to(source_path).as_posix())
    if not libraries:
        raise ValueError(f"No authored .otm libraries in {baseline.path} at tag {baseline.tag}")

    result = {"baseline": asdict(baseline), "libraries": sorted(libraries)}
    if edition is not None:
        branch = integration_branch(edition)
        remote_ref = f"refs/remotes/{remote}/{branch}"
        try:
            candidate = resolve_commit(checkout, remote_ref)
        except ValueError:
            raise ValueError(f"Fetch {branch} from {remote} before verifying the edition") from None
        try:
            git(checkout, "merge-base", "--is-ancestor", commit, candidate)
        except ValueError:
            raise ValueError(f"{remote_ref} does not descend from baseline {baseline.tag}") from None
        result["integration"] = {"branch": branch, "commit": candidate}
    return result
