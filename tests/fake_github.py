"""A small imitation of GitHub, with a local repository as the remote."""

import copy
import subprocess


class Interrupted(Exception):
    pass


class FakeGitHub:
    def __init__(self, path):
        self.remote = str(path)
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", self.remote], check=True)
        self.budget = None  # Content that can be created before it stops.
        self.exists = False
        self.pulls, self.comments, self.merges = [], {}, []
        self.labels, self.milestones, self.releases, self.locks = [], [], [], set()

    def git(self, *args):
        return subprocess.run(["git", "-C", self.remote, *args], capture_output=True, text=True)

    def refresh(self):
        """Do what GitHub does after a push."""
        for pull in self.pulls:
            if pull["state"] == "closed":
                continue
            head = self.git("rev-parse", f"refs/heads/{pull['branch']}").stdout.strip()
            if head != pull["head"]["sha"]:
                pull["head"]["sha"] = head
                pull["heads"].append(head)
            if not self.git("merge-base", "--is-ancestor", head, "main").returncode:
                pull |= {"state": "closed", "merged_at": "now"}
                self.merges.append(pull["number"])

    def state(self, pull):
        self.refresh()
        return "merged" if pull["merged_at"] else "draft" if pull["draft"] else pull["state"]

    def snapshot(self):
        self.refresh()
        refs = self.git("for-each-ref", "--format=%(refname) %(objectname)").stdout
        return refs, self.pulls, self.comments, self.merges, self.milestones, self.releases, self.locks

    def call(self, method, path, data=None, missing_ok=False):
        if method == "GET":
            return {} if self.exists else None
        self.exists = True

    def every(self, path):
        self.refresh()
        return copy.deepcopy(getattr(self, path.split("?")[0]))

    def repository(self, method, path, data=None):
        self.refresh()
        if method == "POST":
            if self.budget == 0:
                raise Interrupted
            if self.budget:
                self.budget -= 1
        result = self.answer(method, path.split("?")[0].split("/"), data)
        return copy.deepcopy(result)

    def answer(self, method, path, data):
        match method, *path:
            case "GET", "pulls", number:
                return self.pulls[int(number) - 1]
            case "POST", "pulls":
                head = self.git("rev-parse", f"refs/heads/{data['head']}").stdout.strip()
                assert self.git("merge-base", "--is-ancestor", head, "main").returncode, "nothing to merge"
                self.pulls.append({
                    "number": len(self.pulls) + 1, "state": "open", "merged_at": None, "draft": data["draft"],
                    "branch": data["head"], "head": {"sha": head}, "heads": [head],
                    "title": data["title"], "body": data["body"],
                })
                return self.pulls[-1]
            case "PATCH", "pulls", number:
                self.pulls[int(number) - 1] |= data
            case "GET", "issues", number, "comments":
                return self.comments.get(int(number), [])
            case "POST", "issues", number, "comments":
                head = self.pulls[int(number) - 1]["head"]["sha"]
                self.comments.setdefault(int(number), []).append((head, data["body"]))
            case "PUT", "issues", number, "lock":
                self.locks.add(number)
            case "POST", ("labels" | "milestones" | "releases") as kind:
                items = getattr(self, kind)
                items.append({**data, "number": len(items) + 1})
                return items[-1]
            case "PATCH", "milestones", number:
                self.milestones[int(number) - 1] |= data
            case ("PATCH", "") | ("PATCH", "issues", _) | ("PUT", "actions", _):
                pass
            case _:
                raise AssertionError(f"unexpected {method} {path}")
