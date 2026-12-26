"""Load and validate a law: its settings, its templates and its proposals."""

import re
import unicodedata
from dataclasses import dataclass, field, fields
from pathlib import Path

import jinja2
import yaml

from . import dates
from .dates import Date

TOPIC = re.compile(r"[a-z0-9][a-z0-9-]{0,49}")
STATES = {"merged", "closed", "open", "draft"}
TREES = {"patch", "replace", "restore"}
TEMPLATES = {"commit", "pull-request-title", "pull-request", "superseded", "release"}
WORDING = {"approximate": 1, "uncertain": 1, "between": 2, "bc": 1}  # Blanks in each.
RESERVED = {"type", "date", "by", "version", "law", "proposal"}  # Names that reviews cannot declare.
REFERENCE = re.compile(r"\{pr:([\w-]+)\}")


class LawError(Exception):
    pass


def require(condition, message):
    if not condition:
        raise LawError(message)


class Loader(yaml.SafeLoader):
    """YAML reads 0533 as an octal number. Here it is a year."""

    def construct_yaml_int(self, node):
        if re.fullmatch(r"-?0\d{3}", node.value):
            return node.value
        return super().construct_yaml_int(node)


Loader.add_constructor("tag:yaml.org,2002:int", Loader.construct_yaml_int)


def read(path):
    return yaml.load(path.read_text(encoding="utf-8"), Loader)


def read_files(root):
    return {
        file.relative_to(root).as_posix(): file.read_text(encoding="utf-8")
        for file in sorted(root.rglob("*"))
        if file.is_file()
    }


def slug(name):
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")


@dataclass
class ReviewType:
    """A kind of vote or decision that the law declares."""

    required: list = field(default_factory=list)
    optional: list = field(default_factory=list)
    by: str = ""  # Who always makes it. If empty, each review says it.


@dataclass
class Version:
    """An earlier text of a proposal, before it was amended."""

    id: str
    subject: str
    head: str  # The branch that keeps it.
    files: dict
    author: str
    date: Date | None = None  # The date of its first review, unless given.
    delete: list = field(default_factory=list)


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
    decided: Date | None = None  # The date of the last review, unless given.
    proposed: Date | None = None  # For drafts, which have no decision.
    in_force: Date | None = None
    coauthors: list = field(default_factory=list)
    committer: str = ""  # Who made the last review, unless given.
    base: str = ""
    branch: str = ""  # Where it is merged. The main one, unless given.
    merges: list = field(default_factory=list)  # Other branches that it brings in.
    merge_after: str = ""  # A later pull request that is merged before this one.
    versions: list = field(default_factory=list)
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
    def head(self):
        """The branch of its pull request."""
        return f"{self.procedure}/{self.id}"


@dataclass
class Repository:
    """The generated repository, as GitHub shows it."""

    name: str  # owner/repository
    description: str
    branch: str = "main"
    branches: dict = field(default_factory=dict)  # Name of any other -> where it starts: {"from": proposal}.
    homepage: str = ""
    topics: list = field(default_factory=list)
    visibility: str = "public"


@dataclass
class Law:
    path: Path
    repository: Repository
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
    dates: dict = field(default_factory=dict)  # How to word incomplete dates.

    @property
    def history(self):
        """Every proposal in the order in which it is built, which is that of its branch."""
        history = []

        def add(id):
            history.append(id)
            for other in self.order:
                if self.proposals[other].merge_after == id:
                    add(other)

        for id in self.order:
            if not self.proposals[id].merge_after:
                add(id)
        return history

    def merged_with(self, id):
        """The proposal whose merge brings this one: itself, unless it waits."""
        while self.proposals[id].merge_after:
            id = self.proposals[id].merge_after
        return self.proposals[id]

    def start(self, branch):
        """The proposal where a branch leaves another one. The main one has none."""
        return self.repository.branches.get(branch, {}).get("from", "")

    def merged_in(self, branch):
        return [
            id for id in self.history if self.proposals[id].state == "merged" and self.proposals[id].branch == branch
        ]

    def line(self, branch):
        """What a branch contains, oldest first, without what it got by merging others."""
        before = []
        if start := self.start(branch):
            before = self.line(self.proposals[start].branch)
            before = before[:before.index(start) + 1]
        return before + self.merged_in(branch)

    def tip(self, branch, number):
        """The last proposal of a branch when the pull request with that number is opened."""
        merged = [id for id in self.merged_in(branch) if self.merged_with(id).number < number]
        return merged[-1] if merged else self.start(branch)

    def opened_on(self, proposal):
        """What its branch contains when the pull request is opened."""
        return proposal.base or self.tip(proposal.branch, proposal.number)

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


def environment(path, numbers, wording):
    def finalize(value):
        return value.describe(wording) if wording and isinstance(value, Date) else value

    templates = jinja2.Environment(
        loader=jinja2.FileSystemLoader(path / "templates"),
        undefined=jinja2.StrictUndefined,
        finalize=finalize,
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


def parse_date(value, where):
    try:
        return None if value is None else dates.parse(value)
    except ValueError as error:
        raise LawError(f"{where}: {error}") from None


def load_versions(directory, data):
    """Read the versions of a proposal, oldest first."""
    versions = []
    for values in data.get("versions", []):
        where = f"{directory.name}: version {values.get('id')}"
        fill(values, ["id", "subject"], ["author", "date", "delete"], where)
        values = {"author": data["author"], **values, "date": parse_date(values.get("date"), where)}
        files = read_files(directory / "versions" / values["id"])
        versions.append(Version(head=f"{data['procedure']}/{directory.name}@{values['id']}", files=files, **values))
    folder = directory / "versions"
    folders = {d.name for d in folder.iterdir()} if folder.exists() else set()
    ids = [version.id for version in versions]
    require(len(set(ids)) == len(ids), f"{directory.name}: versions has duplicates")
    require(folders <= set(ids), f"{directory.name}: undeclared versions {sorted(folders - set(ids))}")
    return versions


def load_proposal(directory, number, procedures, types):
    id = directory.name
    data = read(directory / "proposal.yaml")
    unknown = set(data) - {f.name for f in fields(Proposal)}
    require(not unknown, f"{id}: unknown {sorted(unknown)}")
    for name in ("decided", "proposed", "in_force"):
        data[name] = parse_date(data.get(name), f"{id}: {name}")
    data["versions"] = load_versions(directory, data)
    description = (directory / "description.md").read_text(encoding="utf-8").strip()
    files = read_files(directory / "files")
    proposal = Proposal(id=id, number=number, description=description, files=files, **data)

    procedure = procedures.get(proposal.procedure) if number else {}
    require(procedure is not None, f"{id}: unknown procedure")
    proposal.values = fill(
        proposal.values, procedure.get("required", []), procedure.get("optional", []), f"{id}: values"
    )
    versions = {version.id: version for version in proposal.versions}
    steps = [*versions, None]  # A review without a version is about the final text.
    reviews = []
    for review in proposal.reviews:
        values = dict(review)
        name, version = values.pop("type", None), values.pop("version", None)
        require(name in procedure.get("reviews", []), f"{id}: {proposal.procedure} does not take a {name}")
        require(version in steps, f"{id}: {name}: unknown version {version}, or out of order")
        steps = steps[steps.index(version):]
        kind = types[name]
        fixed = ["date"] if kind.by else ["date", "by"]
        values = {"by": kind.by, **fill(values, [*fixed, *kind.required], kind.optional, f"{id}: {name}")}
        by, decided = values["by"], parse_date(values["date"], f"{id}: {name}")
        values["date"] = decided
        if version:
            versions[version].date = versions[version].date or decided
        reviews.append({"type": name, "version": versions.get(version), **values})
    proposal.reviews = reviews
    if reviews and proposal.state == "merged":
        proposal.committer = proposal.committer or by
    if reviews:
        proposal.decided = proposal.decided or decided
    for version in proposal.versions:
        version.date = version.date or proposal.date
    return proposal


def load(path):
    path = Path(path)
    settings = read(path / "law.yaml")
    types = {name: ReviewType(**kind) for name, kind in settings.pop("reviews").items()}
    wording = settings.get("dates", {})
    if wording:
        fill(wording, WORDING, [], "dates")
        for name, blanks in WORDING.items():
            require(wording[name].count("{}") == blanks, f"dates: {name} needs {blanks} {{}}")
    law = Law(
        path=path,
        reviews=types,
        repository=Repository(**settings.pop("repository")),
        readme=(path / "README.md").read_text(encoding="utf-8"),
        templates=environment(path, settings["numbers"], wording),
        proposals={
            id: load_proposal(path / "proposals" / id, number, settings["procedures"], types)
            for number, id in enumerate(settings["order"])
        },
        **settings,
    )
    for proposal in law.proposals.values():
        proposal.branch = proposal.branch or law.repository.branch
    validate(law)
    return law


def validate(law):
    known = set(law.proposals)
    directories = {d.name for d in (law.path / "proposals").iterdir() if d.is_dir()}
    require(directories == known, f"order and proposals/ differ: {directories ^ known}")
    require(len(law.order) == len(known), "order has duplicates")
    repository = law.repository
    require(repository.visibility in ("public", "private"), "repository: visibility is public or private")
    require(repository.branch not in repository.branches, f"repository: {repository.branch} is the main branch")
    branches = {repository.branch, *repository.branches}
    for name in branches:
        require(name not in law.procedures, f"repository: {name} is also a procedure")
    topics = [topic for topic in repository.topics if not TOPIC.fullmatch(topic)]
    require(not topics, f"repository: topics need lowercase letters, digits and hyphens: {topics}")
    require(set(law.milestones) == {"close", "open"}, "milestones needs close and open")
    milestones = law.milestones["close"] + law.milestones["open"]
    require(len(set(milestones)) == len(milestones), "milestones has duplicates")
    templates = set(law.templates.list_templates())
    missing = (TEMPLATES | {f"reviews/{name}" for name in law.reviews}) - {t.rsplit(".", 1)[0] for t in templates}
    require(not missing, f"missing templates: {sorted(missing)}")
    if any(proposal.versions for proposal in law.proposals.values()):
        require("version.txt" in templates, "missing templates: ['version']")
    for name, kind in law.reviews.items():
        declared = {*kind.required, *kind.optional}
        require(not declared & RESERVED, f"{name}: reserved names {sorted(declared & RESERVED)}")
    for name, procedure in law.procedures.items():
        require(set(procedure.get("reviews", [])) <= set(law.reviews), f"{name}: unknown review")
    for proposal in law.proposals.values():
        id, target = proposal.id, law.proposals.get(proposal.merge_after)
        if proposal.merge_after:
            require(target and proposal.state == target.state == "merged", f"{id}: merge_after needs merged proposals")
            require(target.number > proposal.number > 0, f"{id}: merge_after needs a later proposal")
            require(target.branch == proposal.branch, f"{id}: merge_after needs a proposal of the same branch")
    for name, values in repository.branches.items():
        fill(values or {}, ["from"], [], f"branch {name}")
        start = law.proposals.get(values["from"])
        require(start and start.state == "merged", f"branch {name}: from needs a merged proposal")
        seen = {name}
        while start.branch != repository.branch:
            require(start.branch in repository.branches and start.branch not in seen, f"branch {name}: starts nowhere")
            seen.add(start.branch)
            start = law.proposals.get(repository.branches[start.branch].get("from"))
            require(start, f"branch {name}: starts nowhere")
    position = {id: number for number, id in enumerate(law.history)}
    for proposal in law.proposals.values():
        id = proposal.id
        require(proposal.state in STATES, f"{id}: bad state")
        require(proposal.tree in TREES, f"{id}: bad tree")
        require(proposal.date, f"{id}: needs decided or proposed")
        require(set(proposal.labels) <= set(law.labels), f"{id}: unknown label")
        require(not proposal.milestone or proposal.milestone in milestones, f"{id}: unknown milestone")
        if proposal is law.root:
            require(proposal.state == "merged" and not proposal.versions, f"{id}: the first one is only a commit")
            in_main = proposal.branch == repository.branch
            require(in_main and not proposal.merges, f"{id}: the first one starts the main branch")
        else:
            merged = proposal.state == "merged"
            require(merged != bool(proposal.base), f"{id}: only proposals that are not merged take a base")
            for name in {proposal.branch, *proposal.merges}:
                require(name in branches, f"{id}: unknown branch {name}")
                start = law.start(name)
                require(
                    not start or law.merged_with(start).number < proposal.number, f"{id}: {name} starts later"
                )
            merges = {proposal.branch, *proposal.merges}
            require(len(merges) == len(proposal.merges) + 1, f"{id}: merges needs other branches, once each")
        references = set(REFERENCE.findall(proposal.description))
        references |= {*proposal.reverts, *proposal.partially_reverts}
        references |= {x for x in (proposal.base, proposal.restore_from, proposal.superseded_by) if x}
        require(references <= known, f"{id}: unknown proposals {references - known}")
        for other in {*proposal.reverts, *proposal.partially_reverts, proposal.base, proposal.restore_from} - {""}:
            require(position[other] < position[id], f"{id}: {other} comes later")
        base = proposal.base
        while base and law.proposals[base].state != "merged":
            base = law.proposals[base].base
        require(not base or base in law.line(proposal.branch), f"{id}: {proposal.base} is not in {proposal.branch}")
