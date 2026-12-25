"""Build the repository of a law. The same input always gives the same commits."""

import argparse
import os
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .law import load, require

EPOCH_YEAR = 1970  # Git hosts reject earlier dates.


class Git:
    def __init__(self, path):
        self.path = path
        # Ignore the configuration of the machine, so that hashes never change.
        self.env = {
            **{k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
        }

    def __call__(self, *args, input=None, env=None):
        result = subprocess.run(
            ["git", "-C", str(self.path), *args],
            input=None if input is None else input.encode(),
            capture_output=True,
            env={**self.env, **(env or {})},
        )
        if result.returncode:
            raise RuntimeError(f"git {' '.join(args[:3])}: {result.stderr.decode()}")
        return result.stdout.decode().strip()


@dataclass
class Build:
    path: Path
    commits: dict  # Proposal id -> commit hash.
    heads: dict  # Proposal id -> commit that its branch has before it is merged.
    versions: dict  # Proposal id -> {version id: commit hash}.
    trees: dict  # Proposal id -> {path: content}.
    parents: dict  # Proposal id -> id of the proposal it starts from.
    main: str


def apply(proposal, base, trees):
    """Return the files that a proposal leaves in place."""
    if proposal.tree == "replace":
        tree = {}
    elif proposal.tree == "restore":
        tree = dict(trees[proposal.restore_from])
        tree |= {path: base[path] for path in proposal.keep}
    else:
        tree = dict(base)
        for path in proposal.restore:
            tree[path] = trees[proposal.restore_from][path]
    for path in proposal.delete:
        require(path in tree, f"{proposal.id}: cannot delete {path}")
        del tree[path]
    return tree | proposal.files


def check_revert(proposal, tree, trees, parents):
    """A full revert leaves none of the files that the other proposal added."""
    for id in proposal.reverts:
        added = set(trees[id]) - set(trees[parents[id]])
        left = {path for path in added & set(tree) if tree[path] == trees[id][path]}
        require(not left, f"{proposal.id}: reverting {id} leaves {sorted(left)[:3]}")


def message(law, proposal, commits):
    return law.render(
        "commit.txt",
        proposal=proposal,
        coauthors=[{"name": name, "email": law.email(name)} for name in proposal.coauthors],
        commits=commits,
    ) + "\n"


def git_date(law, date):
    """Incomplete dates become the first day they can be."""
    year, month, day = date.first
    return f"{year:04}-{month:02}-{day:02}T12:00:00{law.utc_offset}"


def signature(law, author, committer, date, in_force, tick):
    if date.year < EPOCH_YEAR:
        authored = committed = f"@{tick} +0000"
    else:
        authored, committed = git_date(law, date), git_date(law, in_force or date)
    return {
        "GIT_AUTHOR_NAME": author,
        "GIT_AUTHOR_EMAIL": law.email(author),
        "GIT_AUTHOR_DATE": authored,
        "GIT_COMMITTER_NAME": committer,
        "GIT_COMMITTER_EMAIL": law.email(committer),
        "GIT_COMMITTER_DATE": committed,
    }


def write_blobs(git, blobs, contents):
    """Store new contents, all in one call because there are thousands."""
    new = [content for content in dict.fromkeys(contents) if content not in blobs]
    with tempfile.TemporaryDirectory() as directory:
        files = [Path(directory, str(number)) for number in range(len(new))]
        for file, content in zip(files, new):
            file.write_text(content, encoding="utf-8", newline="")
        paths = "".join(f"{file}\n" for file in files)
        hashes = git("hash-object", "-w", "--no-filters", "--stdin-paths", input=paths).split()
    blobs.update(zip(new, hashes))


def build(law, path):
    path = Path(path)
    require(not path.exists() or not any(path.iterdir()), f"{path} is not empty")
    path.mkdir(parents=True, exist_ok=True)
    git = Git(path)
    git("init", "-q", "-b", law.repository.branch)
    index = {"GIT_INDEX_FILE": str(path.resolve() / ".git" / "build-index")}
    blobs, commits, heads, versions, trees, parents = {}, {}, {}, {}, {}, {}
    previous = ""  # Last proposal integrated in main.
    tick = 0

    def commit(tree, parent, text, *signed):
        nonlocal tick
        write_blobs(git, blobs, tree.values())
        git("read-tree", "--empty", env=index)
        entries = "".join(f"100644 {blobs[tree[file]]}\t{file}\n" for file in sorted(tree))
        git("update-index", "--index-info", input=entries, env=index)
        if signed[2].year < EPOCH_YEAR:
            tick += 1
        parent = ["-p", parent] if parent else []
        env = signature(law, *signed, tick)
        return git("commit-tree", git("write-tree", env=index), *parent, input=text, env=env)

    def text_after(proposal, parent):
        base = trees.get(parent, {"README.md": law.readme})
        tree = apply(proposal, base, trees)
        # A proposal can bring a new README. Otherwise it stays the same.
        tree["README.md"] = proposal.files.get("README.md", base["README.md"])
        require(not parent or tree != base, f"{proposal.id}: changes nothing")
        return tree

    for id in law.history:
        proposal = law.proposals[id]
        signed = proposal.author, proposal.committer or proposal.author, proposal.date, proposal.in_force
        opened_on = law.opened_on(proposal)
        head, tree, versions[id] = commits.get(opened_on), trees.get(opened_on), {}
        for version in proposal.versions:
            missing = set(version.delete) - set(tree)
            require(not missing, f"{id}: version {version.id} cannot delete {sorted(missing)}")
            amended = {file: tree[file] for file in tree if file not in version.delete} | version.files
            require(amended != tree, f"{id}: version {version.id} changes nothing")
            text = law.render("version.txt", proposal=proposal, version=version) + "\n"
            head = commit(amended, head, text, version.author, version.author, version.date, None)
            tree, versions[id][version.id] = amended, head
            git("update-ref", f"refs/heads/{version.branch}", head)

        # The branch keeps every version. Main gets a single commit.
        text = message(law, proposal, commits)
        merged = proposal.state == "merged"
        if proposal.versions or proposal.merge_after:
            final = text_after(proposal, opened_on)
            if final != tree:
                head = commit(final, head, text, *signed)
            heads[id], trees[id], parents[id] = head, final, opened_on
        if merged or id not in heads:
            parent = previous if merged else opened_on
            trees[id], parents[id] = text_after(proposal, parent), parent
            commits[id] = commit(trees[id], commits.get(parent), text, *signed)
            heads.setdefault(id, commits[id])
        else:
            commits[id] = heads[id]
        check_revert(proposal, trees[id], trees, parents)
        if proposal is not law.root:
            git("update-ref", f"refs/heads/{proposal.branch}", commits[id])
        for tag in proposal.tags:
            git("tag", tag, commits[id])
        if merged:
            previous = id

    git("update-ref", f"refs/heads/{law.repository.branch}", commits[previous])
    (path / ".git" / "build-index").unlink()
    git("reset", "-q", "--hard", law.repository.branch)
    return Build(path, commits, heads, versions, trees, parents, commits[previous])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("law", help="for example, laws/constitucion-uruguay")
    parser.add_argument("output", help="an empty or new directory")
    args = parser.parse_args()
    result = build(load(args.law), args.output)
    print(f"{len(result.commits)} commits, main is {result.main}")


if __name__ == "__main__":
    main()
