"""Tests for the direct-edit engine: text patches preserve formatting."""

import pytest

from writer_assistant.editing.docx_patch import apply_edits

docx = pytest.importorskip("docx")
from docx import Document  # noqa: E402


def _make(tmp_path):
    d = Document()
    p = d.add_paragraph()
    p.add_run("Las ventas fueron ")
    p.add_run("excelentes").bold = True
    p.add_run(" este año en Bogota.")
    path = tmp_path / "doc.docx"
    d.save(str(path))
    return path


def test_replace_in_single_run(tmp_path):
    path = _make(tmp_path)
    report = apply_edits(path, [{"find": "Bogota", "replace": "Medellín"}])
    assert report.total_changes == 1
    p = Document(str(path)).paragraphs[0]
    assert "Medellín" in p.text and "Bogota" not in p.text


def test_formatting_outside_match_is_preserved(tmp_path):
    path = _make(tmp_path)
    apply_edits(path, [{"find": "ventas", "replace": "VENTAS"}])
    runs = [r for r in Document(str(path)).paragraphs[0].runs if r.text]
    bold = [r.text for r in runs if r.bold]
    assert "excelentes" in bold  # the bold word survived a replace elsewhere


def test_cross_run_match(tmp_path):
    # "fueron excelentes" spans the plain run and the bold run.
    path = _make(tmp_path)
    report = apply_edits(path, [{"find": "fueron excelentes", "replace": "resultaron buenas"}])
    assert report.total_changes == 1
    assert "resultaron buenas" in Document(str(path)).paragraphs[0].text


def test_not_found_is_reported(tmp_path):
    path = _make(tmp_path)
    report = apply_edits(path, [{"find": "no existe", "replace": "x"}])
    assert report.total_changes == 0
    assert [r.find for r in report.not_found] == ["no existe"]


def test_delete_via_empty_replace(tmp_path):
    path = _make(tmp_path)
    apply_edits(path, [{"find": " en Bogota", "replace": ""}])
    assert "Bogota" not in Document(str(path)).paragraphs[0].text
