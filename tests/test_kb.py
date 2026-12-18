import shutil

import pytest

from app.core import core
from app.kb import (
    CONTEXT_LIMIT_BYTES,
    DEFAULT_KB_DIR,
    KBError,
    agency_name,
    context_size_bytes,
    get_context,
    load_kb,
    package_catalogue,
)
from tests.fakes import heuristic


@pytest.fixture(scope="module")
def kb():
    return load_kb()


@pytest.fixture
def kb_copy(tmp_path):
    dst = tmp_path / "Docs"
    shutil.copytree(DEFAULT_KB_DIR, dst)
    return dst


# --- loading the real Docs/ folder -----------------------------------------


def test_loads_all_nine_documents_in_filename_order(kb):
    assert [d.filename[:2] for d in kb.docs.values()] == [f"{i:02d}" for i in range(9)]


def test_fact_docs_are_01_to_07(kb):
    assert [d.filename[:2] for d in kb.fact_docs] == [f"{i:02d}" for i in range(1, 8)]


def test_style_guide_is_separate(kb):
    assert kb.style_guide.filename.startswith("08")


def test_front_matter_values_stay_strings(kb):
    assert kb.docs["packages"].version == "1.0"
    assert kb.docs["packages"].last_updated == "2026-12-15"


def test_version_combines_date_and_content_hash(kb):
    date, digest = kb.version.split("+")
    assert date == "2026-12-15" and len(digest) == 8


def test_placeholder_content_is_flagged(kb):
    assert kb.is_dummy


def test_body_excludes_front_matter(kb):
    assert not kb.docs["packages"].body.startswith("---")
    assert "doc_id:" not in kb.docs["packages"].body


# --- version tracing -------------------------------------------------------


def test_version_is_stable_across_loads(kb):
    assert load_kb().version == kb.version


def test_version_changes_on_edit_even_without_bump(kb, kb_copy):
    f = kb_copy / "01-packages.md"
    f.write_text(f.read_text(encoding="utf-8").replace("PKR 285,000", "PKR 295,000"), encoding="utf-8")
    assert load_kb(kb_copy).version != kb.version


def test_version_of_1_10_is_not_read_as_1_1(kb_copy):
    f = kb_copy / "02-faq.md"
    f.write_text(f.read_text(encoding="utf-8").replace("version: 1.0", "version: 1.10"), encoding="utf-8")
    assert load_kb(kb_copy).docs["faq"].version == "1.10"


# --- malformed content fails loudly ----------------------------------------


def test_missing_front_matter_key_raises(kb_copy):
    f = kb_copy / "03-visa-and-documents.md"
    f.write_text(f.read_text(encoding="utf-8").replace("last_updated: 2026-12-15\n", ""), encoding="utf-8")
    with pytest.raises(KBError, match="last_updated"):
        load_kb(kb_copy)


def test_duplicate_doc_id_raises(kb_copy):
    shutil.copy(kb_copy / "02-faq.md", kb_copy / "09-faq-copy.md")
    with pytest.raises(KBError, match="duplicate"):
        load_kb(kb_copy)


def test_missing_style_guide_raises(kb_copy):
    (kb_copy / "08-roman-urdu-style-guide.md").unlink()
    with pytest.raises(KBError, match="style guide"):
        load_kb(kb_copy)


def test_empty_folder_raises(tmp_path):
    with pytest.raises(KBError):
        load_kb(tmp_path)


# --- get_context seam ------------------------------------------------------


def test_context_contains_every_fact_doc_with_version(kb):
    ctx = get_context(kb, "package_detail", {"package_id": "umrah-premium-12"})
    for d in kb.fact_docs:
        assert f'id="{d.doc_id}" version="{d.version}"' in ctx


def test_context_excludes_readme_and_style_guide(kb):
    ctx = get_context(kb)
    assert 'id="readme"' not in ctx
    assert 'id="roman-urdu-style"' not in ctx


def test_context_ignores_intent_today(kb):
    assert get_context(kb, "greeting") == get_context(kb, "compare", {"a": 1})


def test_context_holds_the_facts_the_bot_quotes(kb):
    ctx = get_context(kb)
    for fact in ("PKR 285,000", "PKR 625,000", "Swissotel Al Maqam", "021-3456 7890"):
        assert fact in ctx


def test_context_fits_under_retrieval_threshold(kb):
    assert context_size_bytes(kb) < CONTEXT_LIMIT_BYTES


# --- wired into core -------------------------------------------------------


def test_core_logs_the_loaded_kb_version(kb):
    s = core("hello", [], None, kb, understander=heuristic)
    assert s.kb_version == kb.version


# --- small lookups used by understand ---------------------------------------


def test_package_catalogue_lists_all_five(kb):
    assert package_catalogue(kb) == {
        "umrah-economy-14": "Economy Umrah",
        "umrah-standard-15": "Standard Umrah",
        "umrah-premium-12": "Premium Umrah",
        "umrah-ramadan-ashra": "Ramadan Last Ashra Special",
        "umrah-land-only-7": "Land Package, visa and hotel only",
    }


def test_agency_name_read_from_office_doc(kb):
    assert agency_name(kb) == "Al-Noor Travels & Tours"
