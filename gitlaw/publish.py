"""Publish a law on GitHub: branches, pull requests, reviews and releases.

Creates the repository if it does not exist. Never deletes one: to regenerate a
repository, delete it by hand first. An interrupted run can be started again.
"""

import argparse
import json
import subprocess
import tempfile
import time

from .build import Git, build
from .law import REFERENCE, load, require

PAUSE = 1  # Seconds between requests that create content.

# Outsiders can only read. GitHub does not let a public repository block forks.
SETTINGS = {
    "has_issues": False,
    "has_wiki": False,
    "has_projects": False,
    "has_discussions": False,
    "pull_request_creation_policy": "collaborators_only",
}


def render_reviews(law, proposal):
    """One comment for each review, plus one if another proposal won."""
    text = law.text
    comments = []
    for review in proposal.reviews:
        if review.verdict == "unreviewed":
            heading = f"**{text['unreviewed']}**"
        else:
            heading = f"**{review.by}: {text[review.verdict]}**"
        comments.append(law.references(f"{heading}\n\n{review.text.strip()}").strip())
    if proposal.superseded_by:
        comments.append(text["superseded"].format(pr=f"#{law.proposals[proposal.superseded_by].number}"))
    return comments


def render_body(law, proposal):
    text = law.text
    lines = []
    for ids, template in ((proposal.reverts, "reverts_pr"), (proposal.partially_reverts, "partially_reverts_pr")):
        if ids:
            prs = ", ".join(f"#{law.proposals[id].number}" for id in ids)
            lines.append(text[template].format(prs=prs))
    body = law.references(proposal.description).strip()
    if lines:
        body += f"\n\n## {text['reverts_heading']}\n\n" + "\n\n".join(lines)
    return body


def render_releases(law):
    """Release name, tag and notes for each version, oldest first."""
    releases, changes, last = [], [], None
    for id in law.order:
        proposal = law.proposals[id]
        if not proposal.integrated:
            continue
        if proposal is not law.root:
            changes.append(f"- {proposal.title} (#{proposal.number})")
        if not proposal.release:
            continue
        tag = proposal.tags[0]
        if last:
            compare = law.text["release_compare"].format(tag=last)
            notes = (
                f"## {law.text['release_changes']}\n\n"
                + "\n".join(changes)
                + f"\n\n[{compare}](https://github.com/{law.repo}/compare/{last}...{tag})"
            )
        else:
            notes = law.references(proposal.description).strip()
        releases.append((proposal.release, tag, notes))
        changes, last = [], tag
    return releases


class GitHub:
    def __init__(self, repo):
        self.repo = repo

    def call(self, method, path, data=None, missing_ok=False):
        command = ["gh", "api", "-X", method, path]
        if data is not None:
            command += ["--input", "-"]
        for wait in (15, 60, 180, None):
            result = subprocess.run(
                command, input=None if data is None else json.dumps(data), capture_output=True, text=True
            )
            if not result.returncode:
                return json.loads(result.stdout) if result.stdout.strip() else None
            if missing_ok and "HTTP 404" in result.stderr:
                return None
            retry = any(s in result.stderr for s in ("rate limit", "HTTP 429", "HTTP 50"))
            if not retry or wait is None:
                raise RuntimeError(f"{method} {path}: {result.stderr.strip()}")
            time.sleep(wait)

    def repository(self, method, path, data=None):
        return self.call(method, f"repos/{self.repo}/{path}".rstrip("/"), data)

    def every(self, path):
        items, page = [], 1
        while batch := self.repository("GET", f"{path}{'&' if '?' in path else '?'}per_page=100&page={page}"):
            items += batch
            page += 1
        return items


def publish(law, result):
    github = GitHub(law.repo)
    git = Git(result.path)
    remote = f"git@github.com:{law.repo}.git"

    def push(*refs):
        git("push", "-q", remote, *refs)

    def change(method, path, data=None):
        time.sleep(PAUSE)
        return github.repository(method, path, data)

    if github.call("GET", f"repos/{law.repo}", missing_ok=True) is None:
        name = law.repo.split("/")[1]
        github.call("POST", "user/repos", {"name": name, "description": law.description, "private": False})
        time.sleep(3)
    github.repository("PATCH", "", SETTINGS)
    github.repository("PUT", "actions/permissions", {"enabled": False})

    # Refuse to touch a repository built from anything else.
    ours = set(git("rev-list", "--all").split())
    remote_main = git("ls-remote", remote, "refs/heads/main").split("\t")[0]
    require(not remote_main or remote_main in ours, f"{law.repo} has another history: delete it first")
    pulls = {pull["number"]: pull for pull in github.every("pulls?state=all")}
    for number, pull in pulls.items():
        expected = law.pull_requests[number - 1] if number < len(law.order) else None
        require(
            expected and pull["head"]["sha"] == result.commits[expected.id],
            f"{law.repo} has a different pull request #{number}: delete the repository first",
        )

    if not remote_main:
        push(f"{result.commits[law.root.id]}:refs/heads/main")
        remote_main = result.commits[law.root.id]
    labels = {label["name"] for label in github.every("labels")}
    for name in sorted(labels - set(law.labels)):
        github.repository("DELETE", f"labels/{name.replace(' ', '%20')}")
    for name in sorted(set(law.labels) - labels):
        github.repository("POST", "labels", {"name": name, **law.labels[name]})
    milestones = {m["title"]: m["number"] for m in github.every("milestones?state=all")}
    for title in law.milestones:
        if title not in milestones:
            milestones[title] = change("POST", "milestones", {"title": title})["number"]

    waiting = []  # Open pull requests whose result is still pending.

    def resolve():
        nonlocal remote_main
        for proposal in waiting:
            pull = pulls[proposal.number]
            done = github.repository("GET", f"issues/{proposal.number}/comments?per_page=100")
            for comment in render_reviews(law, proposal)[len(done):]:
                change("POST", f"issues/{proposal.number}/comments", {"body": comment})
            if proposal.integrated and not pull.get("merged_at"):
                # Moving main to the same commit marks the pull request as merged.
                push(f"{result.commits[proposal.id]}:refs/heads/main")
            elif proposal.outcome == "rejected" and pull["state"] == "open":
                github.repository("PATCH", f"pulls/{proposal.number}", {"state": "closed"})
        waiting.clear()

    for proposal in law.pull_requests:
        # Proposals voted on the same day stay open together, unless one
        # starts from another.
        if waiting and (
            waiting[0].date != proposal.date
            or result.parents[proposal.id] in {other.id for other in waiting}
        ):
            resolve()
        if proposal.number not in pulls:
            push(f"{result.commits[proposal.id]}:refs/heads/{proposal.branch}")
            pull = change("POST", "pulls", {
                "title": proposal.pr_title,
                "head": proposal.branch,
                "base": "main",
                "body": render_body(law, proposal),
                "draft": proposal.outcome == "pending",
            })
            require(pull["number"] == proposal.number, f"{proposal.id} got number {pull['number']}")
            pulls[proposal.number] = pull
            print(f"#{proposal.number} {proposal.pr_title}", flush=True)
        details = {"labels": proposal.labels}
        if proposal.milestone:
            details["milestone"] = milestones[proposal.milestone]
        github.repository("PATCH", f"issues/{proposal.number}", details)
        waiting.append(proposal)
    resolve()

    # References to later pull requests only become links once those exist.
    for proposal in law.pull_requests:
        numbers = [law.proposals[id].number for id in REFERENCE.findall(proposal.description)]
        if any(number > proposal.number for number in numbers):
            body = render_body(law, proposal)
            github.repository("PATCH", f"pulls/{proposal.number}", {"body": body + "\n"})
    for title in law.milestones:
        if title not in law.open_milestones:
            github.repository("PATCH", f"milestones/{milestones[title]}", {"state": "closed"})

    push("--tags")
    published = {release["tag_name"] for release in github.every("releases")}
    releases = render_releases(law)
    for name, tag, notes in releases:
        if tag not in published:
            latest = "true" if tag == releases[-1][1] else "false"
            change("POST", "releases", {"tag_name": tag, "name": name, "body": notes, "make_latest": latest})
    for proposal in law.pull_requests:
        github.repository("PUT", f"issues/{proposal.number}/lock", {})


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("law", help="for example, laws/constitucion-uy")
    args = parser.parse_args()
    law = load(args.law)
    with tempfile.TemporaryDirectory() as directory:
        publish(law, build(law, directory))
    print(f"https://github.com/{law.repo}")


if __name__ == "__main__":
    main()
