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


def render_title(law, proposal):
    return law.render("pull-request-title.txt", proposal=proposal)


def render_body(law, proposal):
    return law.render("pull-request.md", proposal=proposal)


def render_reviews(law, proposal):
    """One comment for each review, plus one if another proposal won."""
    comments = [
        law.render(f"reviews/{review['type']}.md", proposal=proposal, **review) for review in proposal.reviews
    ]
    if proposal.superseded_by:
        comments.append(law.render("superseded.md", proposal=proposal))
    return comments


def render_releases(law):
    """Name, tag and notes of each release, oldest first."""
    releases, changes, previous = [], [], None
    for id in law.history:
        proposal = law.proposals[id]
        if proposal.state != "merged":
            continue
        if proposal is not law.root:
            changes.append(proposal)
        if proposal.release:
            tag = proposal.tags[0]
            notes = law.render("release.md", proposal=proposal, changes=changes, previous=previous, tag=tag)
            releases.append((proposal.release, tag, notes))
            changes, previous = [], tag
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


def publish(law, result, github=None, remote=""):
    github = github or GitHub(law.repo)
    git = Git(result.path)
    remote = remote or f"git@github.com:{law.repo}.git"

    def push(*refs):
        git("push", "-q", remote, *refs)

    def change(method, path, data=None):
        time.sleep(PAUSE)
        return github.repository(method, path, data)

    def known(proposal):
        return {result.commits[proposal.id], result.heads[proposal.id], *result.versions[proposal.id].values()}

    def opening(proposal):
        """The commit a pull request starts with: its first version."""
        return next(iter(result.versions[proposal.id].values()), result.heads[proposal.id])

    def move(proposal, commit):
        """Point the branch of an open pull request to another commit."""
        pull = pulls[proposal.number]
        if pull["head"]["sha"] == commit:
            return
        push(f"+{commit}:refs/heads/{proposal.branch}")
        for _ in range(30):
            pull = pulls[proposal.number] = github.repository("GET", f"pulls/{proposal.number}")
            if pull["head"]["sha"] == commit:
                return
            time.sleep(PAUSE)
        raise RuntimeError(f"#{proposal.number} did not move to {commit}")

    def merge(proposal):
        """Moving main to the same commit marks the pull request as merged."""
        if not pulls[proposal.number].get("merged_at"):
            move(proposal, result.commits[proposal.id])
            push(f"{result.commits[proposal.id]}:refs/heads/main")
        for other in law.pull_requests:
            if other.merge_after == proposal.id:
                merge(other)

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
            expected and pull["head"]["sha"] in known(expected),
            f"{law.repo} has a different pull request #{number}: delete the repository first",
        )

    if not remote_main:
        push(f"{result.commits[law.root.id]}:refs/heads/main")
    labels = {label["name"] for label in github.every("labels")}
    for name in sorted(labels - set(law.labels)):
        github.repository("DELETE", f"labels/{name.replace(' ', '%20')}")
    for name in sorted(set(law.labels) - labels):
        github.repository("POST", "labels", {"name": name, **law.labels[name]})
    milestones = {m["title"]: m["number"] for m in github.every("milestones?state=all")}
    for title in law.milestones["close"] + law.milestones["open"]:
        if title not in milestones:
            milestones[title] = change("POST", "milestones", {"title": title})["number"]

    waiting = []  # Open pull requests whose result is still pending.

    def resolve():
        for proposal in waiting:
            pull = pulls[proposal.number]
            settled = pull.get("merged_at") or pull["state"] == "closed"
            done = len(github.repository("GET", f"issues/{proposal.number}/comments?per_page=100"))
            comments = render_reviews(law, proposal)
            for number in range(done, len(comments)):
                version = proposal.reviews[number]["version"] if number < len(proposal.reviews) else None
                if not settled:
                    commits = result.versions[proposal.id]
                    move(proposal, commits[version.id] if version else result.heads[proposal.id])
                change("POST", f"issues/{proposal.number}/comments", {"body": comments[number]})
            if not settled:
                move(proposal, result.heads[proposal.id])
            if proposal.state == "merged" and not proposal.merge_after:
                merge(proposal)
            elif proposal.state == "closed" and not settled:
                github.repository("PATCH", f"pulls/{proposal.number}", {"state": "closed"})
        waiting.clear()

    for proposal in law.pull_requests:
        # Proposals voted on the same day stay open together, unless one
        # starts from another.
        if waiting and (
            not proposal.date.exact
            or waiting[0].date != proposal.date
            or law.merged_with(law.opened_on(proposal)) in waiting
        ):
            resolve()
        if proposal.number not in pulls:
            push(f"{opening(proposal)}:refs/heads/{proposal.branch}")
            title = render_title(law, proposal)
            pull = change("POST", "pulls", {
                "title": title,
                "head": proposal.branch,
                "base": "main",
                "body": render_body(law, proposal),
                "draft": proposal.state == "draft",
            })
            require(pull["number"] == proposal.number, f"{proposal.id} got number {pull['number']}")
            pulls[proposal.number] = pull
            print(f"#{proposal.number} {title}", flush=True)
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
    for title in law.milestones["close"]:
        github.repository("PATCH", f"milestones/{milestones[title]}", {"state": "closed"})

    for proposal in law.pull_requests:
        for version in proposal.versions:
            push(f"{result.versions[proposal.id][version.id]}:refs/heads/{version.branch}")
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
    parser.add_argument("law", help="for example, laws/constitucion-uruguay")
    args = parser.parse_args()
    law = load(args.law)
    with tempfile.TemporaryDirectory() as directory:
        publish(law, build(law, directory))
    print(f"https://github.com/{law.repo}")


if __name__ == "__main__":
    main()
