"""Load and validate a law: its settings and its proposals, in order."""

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import yaml

OUTCOMES = {"approved", "rejected", "imposed", "pending"}
VERDICTS = {"approved", "rejected", "imposed", "unreviewed"}
TREES = {"patch", "replace", "restore"}
REFERENCE = re.compile(r"\{pr:([\w-]+)\}")


class LawError(Exception):
    pass


def require(condition, message):
    if not condition:
        raise LawError(message)


def slug(name):
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")


@dataclass
class Review:
    by: str
    verdict: str
    text: str


@dataclass
class Proposal:
    id: str
    number: int  # Pull request number. Zero for the root commit.
    title: str
    subject: str
    outcome: str
    author: str
    description: str
    files: dict
    via: str = ""
    ratification: str = ""
    voted: date | None = None
    authored: date | None = None  # Only for proposals without a vote.
    in_force: date | None = None
    yes_share: str = ""
    coauthors: list = field(default_factory=list)
    committer: str = ""
    base: str = ""
    milestone: str = ""
    labels: list = field(default_factory=list)
    tags: list = field(default_factory=list)
    release: str = ""
    sources: list = field(default_factory=list)
    tree: str = "patch"
    restore_from: str = ""
    restore: list = field(default_factory=list)
    keep: list = field(default_factory=list)
    delete: list = field(default_factory=list)
    reverts: list = field(default_factory=list)
    partially_reverts: list = field(default_factory=list)
    superseded_by: str = ""
    reviews: list = field(default_factory=list)

    @property
    def date(self):
        return self.voted or self.authored

    @property
    def branch(self):
        return f"{self.via}/{self.id}"

    @property
    def integrated(self):
        return self.outcome in ("approved", "imposed")

    @property
    def pr_title(self):
        return f"[{self.id[:4]}] {self.title}"


@dataclass
class Law:
    path: Path
    repo: str
    description: str
    email_domain: str
    utc_offset: str
    order: list
    milestones: dict  # Titles to "close" and to leave "open".
    labels: dict
    text: dict
    readme: str
    proposals: dict

    @property
    def root(self):
        return self.proposals[self.order[0]]

    @property
    def pull_requests(self):
        return [self.proposals[id] for id in self.order[1:]]

    def references(self, text):
        """Replace {pr:id} with the number the pull request will have."""
        return REFERENCE.sub(lambda m: f"#{self.proposals[m[1]].number}", text)


def load(path):
    path = Path(path)
    settings = yaml.safe_load((path / "law.yaml").read_text(encoding="utf-8"))
    proposals = {}
    for number, id in enumerate(settings["order"]):
        directory = path / "proposals" / id
        data = yaml.safe_load((directory / "proposal.yaml").read_text(encoding="utf-8"))
        reviews = [Review(**review) for review in data.pop("reviews", [])]
        root = directory / "files"
        files = {
            file.relative_to(root).as_posix(): file.read_text(encoding="utf-8")
            for file in sorted(root.rglob("*"))
            if file.is_file()
        }
        proposals[id] = Proposal(
            id=id,
            number=number,
            description=(directory / "description.md").read_text(encoding="utf-8"),
            files=files,
            reviews=reviews,
            **data,
        )
    law = Law(
        path=path,
        proposals=proposals,
        readme=(path / "README.md").read_text(encoding="utf-8"),
        **settings,
    )
    validate(law)
    return law


def validate(law):
    known = set(law.proposals)
    directories = {d.name for d in (law.path / "proposals").iterdir() if d.is_dir()}
    require(directories == known, f"order and proposals/ differ: {directories ^ known}")
    require(len(law.order) == len(known), "order has duplicates")
    require(set(law.milestones) == {"close", "open"}, "milestones needs close and open")
    milestones = law.milestones["close"] + law.milestones["open"]
    require(len(set(milestones)) == len(milestones), "milestones has duplicates")
    for proposal in law.proposals.values():
        id = proposal.id
        require(proposal.outcome in OUTCOMES, f"{id}: bad outcome")
        require(proposal.tree in TREES, f"{id}: bad tree")
        require(proposal.date, f"{id}: needs voted or authored")
        require(set(proposal.labels) <= set(law.labels), f"{id}: unknown label")
        require(
            not proposal.milestone or proposal.milestone in milestones,
            f"{id}: unknown milestone",
        )
        if proposal is not law.root:
            require(proposal.via, f"{id}: needs via")
            require(proposal.integrated != bool(proposal.base), f"{id}: only proposals outside main take a base")
        require(all(r.verdict in VERDICTS for r in proposal.reviews), f"{id}: bad verdict")
        texts = [proposal.description] + [review.text for review in proposal.reviews]
        references = {match for text in texts for match in REFERENCE.findall(text)}
        references |= {*proposal.reverts, *proposal.partially_reverts}
        references |= {x for x in (proposal.base, proposal.restore_from, proposal.superseded_by) if x}
        require(references <= known, f"{id}: unknown proposals {references - known}")
        for other in {*proposal.reverts, *proposal.partially_reverts, proposal.base, proposal.restore_from} - {""}:
            require(law.proposals[other].number < proposal.number, f"{id}: {other} comes later")
