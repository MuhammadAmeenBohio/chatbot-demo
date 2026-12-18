"""Knowledge base loader and the get_context seam (SDS, Data design).

The knowledge base is the markdown files in Docs/, each with YAML front matter
carrying doc_id, version and last_updated. Documents 01-07 hold the facts in
English; document 08 is the Roman Urdu style guide; 00 is the README for
humans.

`kb.version` is logged on every turn so a disputed answer can be traced to the
content that produced it. It combines the newest `last_updated` with a hash of
every file's bytes, so it changes on any edit, even one where nobody bumped
the document's own version.
"""

import hashlib
import os
import re
from pathlib import Path

import frontmatter
import yaml
from frontmatter.default_handlers import YAMLHandler
from pydantic import BaseModel

DEFAULT_KB_DIR = Path(__file__).resolve().parent.parent / "Docs"

# Above this, the whole-KB context stops being sensible and get_context
# should switch to retrieval (SDS, Non-functional requirements).
CONTEXT_LIMIT_BYTES = 20 * 1024

REQUIRED_KEYS = ("doc_id", "version", "last_updated")
README_ID = "readme"
PACKAGES_ID = "packages"
OFFICE_ID = "office-contact"
STYLE_GUIDE_ID = "roman-urdu-style"


class KBError(Exception):
    """The knowledge base is malformed. Callers keep serving the last good
    version (SDS, Failure modes)."""


class _StringYAML(YAMLHandler):
    """Parse front matter with every scalar as a string, so `version: 1.10`
    stays "1.10" instead of becoming the float 1.1."""

    def load(self, fm, **kwargs):
        return yaml.load(fm, Loader=yaml.BaseLoader)


class Doc(BaseModel):
    doc_id: str
    title: str
    version: str
    last_updated: str
    status: str
    filename: str
    body: str


class KnowledgeBase(BaseModel):
    version: str
    docs: dict[str, Doc]  # doc_id -> Doc, in filename order

    @property
    def is_dummy(self) -> bool:
        return any("DUMMY" in d.status.upper() for d in self.docs.values())

    @property
    def fact_docs(self) -> list[Doc]:
        """Documents 01-07: everything except the README and style guide."""
        return [d for d in self.docs.values() if d.doc_id not in (README_ID, STYLE_GUIDE_ID)]

    @property
    def style_guide(self) -> Doc:
        return self.docs[STYLE_GUIDE_ID]

    def doc_versions(self) -> dict[str, str]:
        return {d.doc_id: d.version for d in self.docs.values()}


def load_kb(kb_dir: str | Path | None = None) -> KnowledgeBase:
    kb_dir = Path(kb_dir or os.environ.get("KB_DIR") or DEFAULT_KB_DIR)
    files = sorted(kb_dir.glob("*.md"))
    if not files:
        raise KBError(f"no markdown files in {kb_dir}")

    handler = _StringYAML()
    digest = hashlib.sha256()
    docs: dict[str, Doc] = {}
    for path in files:
        raw = path.read_bytes()
        digest.update(path.name.encode() + b"\0" + raw)
        try:
            post = frontmatter.loads(raw.decode("utf-8"), handler=handler)
        except (UnicodeDecodeError, yaml.YAMLError) as e:
            raise KBError(f"{path.name}: unreadable front matter: {e}") from e

        missing = [k for k in REQUIRED_KEYS if not post.get(k)]
        if missing:
            raise KBError(f"{path.name}: missing front matter {missing}")
        doc_id = post["doc_id"]
        if doc_id in docs:
            raise KBError(f"{path.name}: duplicate doc_id {doc_id!r} (also in {docs[doc_id].filename})")

        docs[doc_id] = Doc(
            doc_id=doc_id,
            title=post.get("title", doc_id),
            version=post["version"],
            last_updated=post["last_updated"],
            status=post.get("status", ""),
            filename=path.name,
            body=post.content.strip(),
        )

    if STYLE_GUIDE_ID not in docs:
        raise KBError(f"style guide (doc_id {STYLE_GUIDE_ID!r}) not found")

    latest = max(d.last_updated for d in docs.values())
    return KnowledgeBase(version=f"{latest}+{digest.hexdigest()[:8]}", docs=docs)


def get_context(kb: KnowledgeBase, intent: str | None = None, slots: dict | None = None) -> str:
    """The retrieval seam. Today it returns every fact document regardless of
    intent and slots, because the corpus fits in the prompt. When it outgrows
    CONTEXT_LIMIT_BYTES, only this function's body changes."""
    parts = [
        f'<document id="{d.doc_id}" version="{d.version}">\n{d.body}\n</document>'
        for d in kb.fact_docs
    ]
    return "\n\n".join(parts)


_PACKAGE_SECTION = re.compile(r"^## (.+?)\n(?:(?!^## ).*\n)*?- \*\*Package ID:\*\* (\S+)", re.M)


def package_catalogue(kb: KnowledgeBase) -> dict[str, str]:
    """package_id -> package name, read from the packages document."""
    doc = kb.docs.get(PACKAGES_ID)
    if doc is None:
        return {}
    return {pid: name.strip() for name, pid in _PACKAGE_SECTION.findall(doc.body + "\n")}


_AGENCY_NAME = re.compile(r"^- \*\*Name:\*\* (.+)$", re.M)


def agency_name(kb: KnowledgeBase) -> str:
    doc = kb.docs.get(OFFICE_ID)
    m = _AGENCY_NAME.search(doc.body) if doc else None
    return m.group(1).strip() if m else "the agency"


def context_size_bytes(kb: KnowledgeBase) -> int:
    return len(get_context(kb).encode("utf-8"))
