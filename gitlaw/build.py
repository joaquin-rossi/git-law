"""Build the repository of a law. The same input always gives the same commits."""

import argparse
import os
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .law import load, require, slug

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
    text = law.text
    via = proposal.via or text["root_via"]
    scope = proposal.id if proposal.via else proposal.id[:4]
    parts = [f"{via}({scope}): {proposal.subject}"]
    reverted = [text["reverts"].format(sha=commits[id]) for id in proposal.reverts]
    reverted += [text["partially_reverts"].format(sha=commits[id]) for id in proposal.partially_reverts]
    if reverted:
        parts.append("\n".join(reverted))
    trailers = [
        (text["trailer_via"], proposal.via),
        (text["trailer_ratification"], proposal.ratification),
        (text["trailer_outcome"], text[proposal.outcome]),
        (text["trailer_voted"], proposal.voted),
        (text["trailer_in_force"], proposal.in_force),
        (text["trailer_yes_share"], proposal.yes_share and f"{proposal.yes_share}%"),
        (text["trailer_author"], proposal.author),
        *((text["trailer_source"], source) for source in proposal.sources),
        *(("Co-authored-by", f"{name} <{slug(name)}@{law.email_domain}>") for name in proposal.coauthors),
    ]
    parts.append("\n".join(f"{key}: {value}" for key, value in trailers if value))
    return "\n\n".join(parts) + "\n"


def signature(law, proposal, tick):
    author = proposal.author
    committer = proposal.committer or author
    if proposal.date.year < EPOCH_YEAR:
        authored = committed = f"@{tick} +0000"
    else:
        authored = f"{proposal.date}T12:00:00{law.utc_offset}"
        committed = f"{proposal.in_force or proposal.date}T12:00:00{law.utc_offset}"
    return {
        "GIT_AUTHOR_NAME": author,
        "GIT_AUTHOR_EMAIL": f"{slug(author)}@{law.email_domain}",
        "GIT_AUTHOR_DATE": authored,
        "GIT_COMMITTER_NAME": committer,
        "GIT_COMMITTER_EMAIL": f"{slug(committer)}@{law.email_domain}",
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
    git("init", "-q", "-b", "main")
    index = {"GIT_INDEX_FILE": str(path.resolve() / ".git" / "build-index")}
    blobs, commits, trees, parents = {}, {}, {}, {}
    previous = ""  # Last proposal integrated in main.
    tick = 0

    for id in law.order:
        proposal = law.proposals[id]
        parent = proposal.base or previous
        base = trees.get(parent, {"README.md": law.readme})
        tree = apply(proposal, base, trees)
        tree["README.md"] = law.readme
        require(not parent or tree != base, f"{id}: changes nothing")
        check_revert(proposal, tree, trees, parents)

        write_blobs(git, blobs, tree.values())
        git("read-tree", "--empty", env=index)
        entries = "".join(f"100644 {blobs[tree[file]]}\t{file}\n" for file in sorted(tree))
        git("update-index", "--index-info", input=entries, env=index)

        if proposal.date.year < EPOCH_YEAR:
            tick += 1
        commits[id] = git(
            "commit-tree",
            git("write-tree", env=index),
            *(["-p", commits[parent]] if parent else []),
            input=message(law, proposal, commits),
            env=signature(law, proposal, tick),
        )
        trees[id], parents[id] = tree, parent
        if parent:
            git("update-ref", f"refs/heads/{proposal.branch}", commits[id])
        for tag in proposal.tags:
            git("tag", tag, commits[id])
        if proposal.integrated:
            previous = id

    git("update-ref", "refs/heads/main", commits[previous])
    (path / ".git" / "build-index").unlink()
    git("reset", "-q", "--hard", "main")
    return Build(path, commits, trees, parents, commits[previous])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("law", help="for example, laws/constitucion-uy")
    parser.add_argument("output", help="an empty or new directory")
    args = parser.parse_args()
    result = build(load(args.law), args.output)
    print(f"{len(result.commits)} commits, main is {result.main}")


if __name__ == "__main__":
    main()
