"""Read regular files from exact local Git commit trees."""
import os
from pathlib import Path, PurePosixPath
import re
from subprocess import DEVNULL, PIPE, Popen, run
from tempfile import TemporaryDirectory

COMMIT = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")


def command(repository, *args):
    return ["git", "--no-replace-objects", "--literal-pathspecs", "-C", str(repository), *args]


def git_environment():
    return {**os.environ, "GIT_GRAFT_FILE": os.devnull, "GIT_NO_LAZY_FETCH": "1"}


def run_git(repository, *args):
    result = run(command(repository, *args), stdout=PIPE, stderr=PIPE, env=git_environment())
    if result.returncode:
        raise ValueError(result.stderr.decode("utf-8", errors="replace").strip()
                         or "Could not read the pinned Git inputs")
    return result.stdout


def require_commit(repository, sha):
    if (not isinstance(sha, str) or not COMMIT.fullmatch(sha)
            or run_git(repository, "rev-parse", "--verify", sha + "^{commit}").decode().strip() != sha):
        raise ValueError(f"Choose the full SHA of a committed revision: {sha}")
    return sha


def require_ancestor(repository, baseline, candidate):
    baseline = require_commit(repository, baseline)
    candidate = require_commit(repository, candidate)
    result = run(command(repository, "merge-base", "--is-ancestor", baseline, candidate),
                 stdout=PIPE, stderr=PIPE, env=git_environment())
    if result.returncode == 1:
        raise ValueError("The candidate must descend from the published baseline")
    if result.returncode:
        raise ValueError(result.stderr.decode("utf-8", errors="replace").strip()
                         or "Could not verify candidate ancestry")


def repo_path(value):
    relative = PurePosixPath(value)
    if relative.is_absolute() or any(part.casefold() in {"..", ".git"} or "\\" in part for part in relative.parts):
        raise ValueError(f"Choose a repository-relative path: {value}")
    return relative


def tree_files(repository, commit, root):
    paths = [] if root == PurePosixPath(".") else [root.as_posix()]
    listing = run_git(repository, "ls-tree", "-rz", "--full-tree", commit, "--", *paths)
    files = {}
    for line in listing.split(b"\0")[:-1]:
        meta, name = line.split(b"\t", 1)
        mode, kind, object_id = meta.split()
        path = repo_path(name.decode("utf-8"))
        if mode not in {b"100644", b"100755"} or kind != b"blob":
            raise ValueError(f"Committed entry is not a regular file: {path}")
        files[path] = object_id
    return files


def tracked_blob(repository, commit, path):
    """Read one regular file by its full repository-relative path."""
    commit = require_commit(repository, commit)
    path = repo_path(path)
    files = tree_files(repository, commit, path)
    if path not in files:
        raise ValueError(f"No committed file at {path}")
    return run_git(repository, "cat-file", "blob", files[path].decode())


def materialize_tree(repository, commit, destination, *, root="."):
    """Create a directory of exact committed bytes under the selected root."""
    commit = require_commit(repository, commit)
    root = repo_path(root)
    files = tree_files(repository, commit, root)
    if not files or root in files:
        raise ValueError(f"No committed source directory at {root}")
    destination = Path(destination)
    if destination.exists() or destination.is_symlink():
        raise ValueError(f"Choose a new snapshot directory: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".modeler-tree-", dir=destination.parent) as scratch:
        stage = Path(scratch) / "snapshot"
        stage.mkdir()
        with Popen(command(repository, "cat-file", "--batch"), env=git_environment(),
                   stdin=PIPE, stdout=PIPE, stderr=DEVNULL) as process:
            try:
                for path, object_id in files.items():
                    process.stdin.write(object_id + b"\n")
                    process.stdin.flush()
                    header = process.stdout.readline().split()
                    if len(header) != 3 or header[:2] != [object_id, b"blob"]:
                        raise ValueError(f"Could not read committed data for {path}")
                    size = int(header[2])
                    data = process.stdout.read(size)
                    if len(data) != size or process.stdout.read(1) != b"\n":
                        raise ValueError(f"Incomplete committed data for {path}")
                    target = stage / path.relative_to(root)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    try:
                        with target.open("xb") as output:
                            output.write(data)
                    except FileExistsError as exc:
                        raise ValueError(f"Committed path collides on this filesystem: {path}") from exc
            except BaseException:
                process.terminate()
                raise
            finally:
                process.stdin.close()
            if process.wait():
                raise ValueError("Could not materialize the committed Git tree")
        expected = {path.relative_to(root) for path in files}
        actual = {path.relative_to(stage) for path in stage.rglob("*") if path.is_file()}
        if actual != expected:
            raise ValueError("Committed paths collide or change spelling on this filesystem")
        if destination.exists() or destination.is_symlink():
            raise ValueError(f"Snapshot directory appeared during extraction: {destination}")
        stage.rename(destination)
    return destination
