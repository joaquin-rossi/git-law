"""Load and validate a law: its settings, its templates and its proposals."""

import datetime
import re
import unicodedata
from dataclasses import dataclass, field, fields
from pathlib import Path

import jinja2
import yaml

STATES = {"merged", "closed", "draft"}
TREES = {"patch", "replace", "restore"}
TEMPLATES = {"commit", "pull-request-title", "pull-request", "superseded", "release"}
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
class ReviewType:
    """A kind of vote or decision that the law declares."""

    required: list = field(default_factory=list)
    optional: list = field(default_factory=list)
    by: str = ""  # Who always makes it...
    by_field: str = ""  # ...or the field that says who.
    date_field: str = ""


@dataclass
class Proposal:
    id: str
    number: int  # Pull request number. Zero for the root commit.
    title: str
    subject: str
    state: str  # What happens to the pull request.
    author: str
    description: str
    files: dict
    procedure: str = ""
    decided: datetime.date | None = None  # The date of the last review, unless given.
    proposed: datetime.date | None = None  # For drafts, which have no decision.
    in_force: datetime.date | None = None
    coauthors: list = field(default_factory=list)
    committer: str = ""  # Who made the last review, unless given.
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
    values: dict = field(default_factory=dict)  # Whatever the procedure declares.
    reviews: list = field(default_factory=list)

    @property
    def date(self):
        return self.decided or self.proposed

    @property
    def branch(self):
        return f"{self.procedure}/{self.id}"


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
    numbers: dict
    procedures: dict
    reviews: dict
    readme: str
    proposals: dict
    templates: jinja2.Environment

    @property
    def root(self):
        return self.proposals[self.order[0]]

    @property
    def pull_requests(self):
        return [self.proposals[id] for id in self.order[1:]]

    def email(self, name):
        return f"{slug(name)}@{self.email_domain}"

    def render(self, template, **context):
        """Fill in a template. {pr:id} becomes the number of that pull request."""
        text = self.templates.get_template(template).render(law=self, **context)
        return REFERENCE.sub(lambda m: f"#{self.proposals[m[1]].number}", text).strip()


def environment(path, numbers):
    templates = jinja2.Environment(
        loader=jinja2.FileSystemLoader(path / "templates"),
        undefined=jinja2.StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )

    def number(value):
        return f"{value:,}".replace(",", numbers["thousands"])

    def percent(value, total, decimal=None):
        return f"{100 * value / total:.1f}".replace(".", decimal or numbers["decimal"])

    templates.filters |= {"number": number, "percent": percent}
    return templates


def fill(values, required, optional, where):
    """Check values against their declaration. Missing optional ones are None."""
    missing, unknown = set(required) - set(values), set(values) - {*required, *optional}
    require(not missing, f"{where}: missing {sorted(missing)}")
    require(not unknown, f"{where}: unknown {sorted(unknown)}")
    return {name: values.get(name) for name in [*required, *optional]}


def load_proposal(directory, number, procedures, types):
    id = directory.name
    data = yaml.safe_load((directory / "proposal.yaml").read_text(encoding="utf-8"))
    unknown = set(data) - {f.name for f in fields(Proposal)}
    require(not unknown, f"{id}: unknown {sorted(unknown)}")
    root = directory / "files"
    files = {
        file.relative_to(root).as_posix(): file.read_text(encoding="utf-8")
        for file in sorted(root.rglob("*"))
        if file.is_file()
    }
    description = (directory / "description.md").read_text(encoding="utf-8").strip()
    proposal = Proposal(id=id, number=number, description=description, files=files, **data)

    procedure = procedures.get(proposal.procedure) if number else {}
    require(procedure is not None, f"{id}: unknown procedure")
    proposal.values = fill(
        proposal.values, procedure.get("required", []), procedure.get("optional", []), f"{id}: values"
    )
    reviews = []
    for review in proposal.reviews:
        values = dict(review)
        name = values.pop("type", None)
        require(name in procedure.get("reviews", []), f"{id}: {proposal.procedure} does not take a {name}")
        kind = types[name]
        values = fill(values, kind.required, kind.optional, f"{id}: {name}")
        reviews.append({"type": name, **values})
        by, decided = kind.by or values.get(kind.by_field), values.get(kind.date_field)
    proposal.reviews = reviews
    if reviews and proposal.state == "merged":
        proposal.committer = proposal.committer or by or ""
    if reviews:
        proposal.decided = proposal.decided or decided
    return proposal


def load(path):
    path = Path(path)
    settings = yaml.safe_load((path / "law.yaml").read_text(encoding="utf-8"))
    types = {name: ReviewType(**kind) for name, kind in settings.pop("reviews").items()}
    law = Law(
        path=path,
        reviews=types,
        readme=(path / "README.md").read_text(encoding="utf-8"),
        templates=environment(path, settings["numbers"]),
        proposals={
            id: load_proposal(path / "proposals" / id, number, settings["procedures"], types)
            for number, id in enumerate(settings["order"])
        },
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
    templates = set(law.templates.list_templates())
    missing = (TEMPLATES | {f"reviews/{name}" for name in law.reviews}) - {t.rsplit(".", 1)[0] for t in templates}
    require(not missing, f"missing templates: {sorted(missing)}")
    for name, procedure in law.procedures.items():
        require(set(procedure.get("reviews", [])) <= set(law.reviews), f"{name}: unknown review")
    for proposal in law.proposals.values():
        id = proposal.id
        require(proposal.state in STATES, f"{id}: bad state")
        require(proposal.tree in TREES, f"{id}: bad tree")
        require(proposal.date, f"{id}: needs decided or proposed")
        require(set(proposal.labels) <= set(law.labels), f"{id}: unknown label")
        require(not proposal.milestone or proposal.milestone in milestones, f"{id}: unknown milestone")
        if proposal is not law.root:
            in_main = proposal.state == "merged"
            require(in_main != bool(proposal.base), f"{id}: only proposals outside main take a base")
        references = set(REFERENCE.findall(proposal.description))
        references |= {*proposal.reverts, *proposal.partially_reverts}
        references |= {x for x in (proposal.base, proposal.restore_from, proposal.superseded_by) if x}
        require(references <= known, f"{id}: unknown proposals {references - known}")
        for other in {*proposal.reverts, *proposal.partially_reverts, proposal.base, proposal.restore_from} - {""}:
            require(law.proposals[other].number < proposal.number, f"{id}: {other} comes later")
