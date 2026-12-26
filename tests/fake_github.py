"""A small imitation of GitHub, with a local repository as the remote."""

import copy
import subprocess


class Interrupted(Exception):
    pass


class FakeGitHub:
    def __init__(self, path, branch="main"):
        self.branch = branch
        self.remote = str(path)
        subprocess.run(["git", "init", "-q", "--bare", "-b", branch, self.remote], check=True)
        self.budget = None  # Content that can be created before it stops.
        self.settings = None
        self.writes = 0  # Changes other than pushes.
        self.actions = True
        self.protection = {}  # Branch -> its rules.
        self.security = {"automated-security-fixes", "vulnerability-alerts", "private-vulnerability-reporting"}
        self.next = 0  # Last id given to a comment or a release.
        self.pulls, self.comments, self.merges = [], {}, []
        self.reopened = []
        self.labels, self.milestones, self.releases = [], [], []
        self.line_comments, self.commit_comments, self.reviews = [], [], {}

    def git(self, *args):
        return subprocess.run(["git", "-C", self.remote, *args], capture_output=True, text=True)

    def refresh(self):
        """Do what GitHub does after a push."""
        for pull in self.pulls:
            if pull["state"] == "closed":
                continue
            head = self.git("rev-parse", "-q", "--verify", f"refs/heads/{pull['head']['ref']}").stdout.strip()
            if not head:  # Deleting the branch closes it.
                pull["state"] = "closed"
                continue
            if head != pull["head"]["sha"]:
                pull["head"]["sha"] = head
                pull["heads"].append(head)
            if not self.git("merge-base", "--is-ancestor", head, pull["base"]["ref"]).returncode:
                pull |= {"state": "closed", "merged_at": "now"}
                self.merges.append(pull["number"])

    def state(self, pull):
        self.refresh()
        return "merged" if pull["merged_at"] else "draft" if pull["draft"] else pull["state"]

    def snapshot(self):
        """Everything that a reader can see."""
        self.refresh()
        refs = self.git("for-each-ref", "--format=%(refname) %(objectname)").stdout
        pulls = [
            (p["number"], self.state(p), p["head"], p["base"], p["title"], p["body"].strip(), p["labels"],
             (p["milestone"] or {}).get("title"), p["locked"], p["assignees"], [c["body"] for c in self.comments.get(p["number"], [])])
            for p in self.pulls
        ]
        releases = sorted((r["tag_name"], r["name"], r["body"], len(r["assets"])) for r in self.releases)
        milestones = sorted((m["title"], m["state"]) for m in self.milestones)
        comments = self.line_comments, self.commit_comments
        return copy.deepcopy((self.settings, self.protection, self.security, refs, pulls, milestones, releases, self.labels, comments))

    def spend(self):
        self.writes += 1
        if self.budget == 0:
            raise Interrupted
        if self.budget:
            self.budget -= 1

    def call(self, method, path, data=None, missing_ok=False):
        if method == "GET":
            return self.settings
        self.spend()
        if path == "graphql":
            pull = self.pulls[data["variables"]["id"] - 1]
            pull["draft"] = "convertPullRequestToDraft" in data["query"]
        else:
            self.settings = {"delete_branch_on_merge": False, **data}
        return self.settings

    def every(self, path):
        self.refresh()
        match path.split("?")[0].split("/"):
            case "issues", "comments":
                items = [
                    {**comment, "issue_url": f"https://github.invalid/issues/{number}"}
                    for number, comments in self.comments.items() for comment in comments
                ]
            case "pulls", "comments":
                items = self.line_comments
            case "pulls", number, "reviews":
                items = self.reviews.get(int(number), [])
            case ("comments",):
                items = self.commit_comments
            case (kind,):
                items = getattr(self, kind)
        return copy.deepcopy(items)

    def repository(self, method, path, data=None, missing_ok=False):
        self.refresh()
        if method != "GET":
            self.spend()
        return copy.deepcopy(self.answer(method, path.split("/"), data))

    def find(self, kind, key, value):
        items = [item for item in getattr(self, kind) if str(item[key]) == value]
        assert items, f"no {kind} {value}"
        return items[0]

    def answer(self, method, path, data):
        match method, *path:
            case "GET", "actions", _:
                return {"enabled": self.actions}
            case "PUT", "actions", _:
                self.actions = data["enabled"]
            case "GET", "vulnerability-alerts":
                return {} if "vulnerability-alerts" in self.security else None
            case "GET", ("automated-security-fixes" | "private-vulnerability-reporting") as name:
                return {"enabled": name in self.security}
            case "DELETE", ("automated-security-fixes" | "vulnerability-alerts" | "private-vulnerability-reporting") as name:
                assert name != "private-vulnerability-reporting" or self.settings["visibility"] == "public"
                self.security.remove(name)
            case "GET", "branches", branch, "protection":
                return self.protection.get(branch)
            case "PUT", "branches", branch, "protection":
                assert self.settings["visibility"] == "public"
                assert not self.git("rev-parse", "-q", "--verify", f"refs/heads/{branch}").returncode
                self.protection[branch] = {
                    name: {"enabled": rule} if isinstance(rule, bool) else rule
                    for name, rule in data.items() if rule is not None
                }
            case "PATCH", "":
                self.settings |= data
            case "PUT", "topics":
                self.settings["topics"] = data["names"]
            case "GET", "pulls", number:
                return self.pulls[int(number) - 1]
            case "POST", "pulls":
                head = self.git("rev-parse", f"refs/heads/{data['head']}").stdout.strip()
                assert self.git("merge-base", head, data["base"]).stdout, "unknown base"
                assert self.git("merge-base", "--is-ancestor", head, data["base"]).returncode, "nothing to merge"
                number = len(self.pulls) + 1
                self.pulls.append({
                    "number": number, "node_id": number, "state": "open", "merged_at": None, "draft": data["draft"],
                    "head": {"ref": data["head"], "sha": head}, "heads": [head],
                    "base": {"ref": data["base"]}, "locked": False,
                    "title": data["title"], "body": data["body"], "labels": [], "milestone": None,
                    "assignees": [],
                })
                return self.pulls[-1]
            case "PATCH", "pulls", number:
                pull = self.pulls[int(number) - 1]
                if data.get("state") == "open" and pull["state"] == "closed":
                    assert not pull["merged_at"]
                    assert not self.git("rev-parse", "-q", "--verify", f"refs/heads/{pull['head']['ref']}").returncode
                    self.reopened.append(int(number))
                pull |= data
                return pull
            case "PATCH", "issues", "comments", id:
                self.comment(id)[0]["body"] = data["body"]
            case "DELETE", "issues", "comments", id:
                comment, comments = self.comment(id)
                comments.remove(comment)
            case "POST", "issues", number, "comments":
                self.next += 1
                head = self.pulls[int(number) - 1]["head"]["sha"]
                self.comments.setdefault(int(number), []).append({"id": self.next, "head": head, **data})
            case "DELETE", "pulls", "comments", id:
                self.line_comments.remove(self.find("line_comments", "id", id))
            case "DELETE", "comments", id:
                self.commit_comments.remove(self.find("commit_comments", "id", id))
            case "DELETE", "releases", "assets", id:
                for release in self.releases:
                    release["assets"] = [asset for asset in release["assets"] if str(asset["id"]) != id]
            case "PATCH", "issues", number if "assignees" in data:
                self.pulls[int(number) - 1]["assignees"] = data["assignees"]
            case "PATCH", "issues", number:
                milestone = data["milestone"] and self.find("milestones", "number", str(data["milestone"]))
                self.pulls[int(number) - 1] |= {
                    "labels": [{"name": name} for name in data["labels"]], "milestone": milestone,
                }
            case "PUT", "issues", number, "lock":
                self.pulls[int(number) - 1]["locked"] = True
            case "POST", ("labels" | "milestones" | "releases") as kind:
                self.next += 1
                item = {**data, "number": self.next, "id": self.next, "state": "open", "assets": []} if kind != "labels" else data
                getattr(self, kind).append(item)
                return item
            case ("PATCH" | "DELETE"), ("labels" | "milestones" | "releases") as kind, value:
                item = self.find(kind, {"labels": "name", "milestones": "number", "releases": "id"}[kind], value)
                if method == "PATCH":
                    item |= data
                else:
                    getattr(self, kind).remove(item)
            case _:
                raise AssertionError(f"unexpected {method} {path}")

    def comment(self, id):
        return next((c, comments) for comments in self.comments.values() for c in comments if str(c["id"]) == id)
