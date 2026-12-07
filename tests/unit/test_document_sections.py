from chef.locations import PLUGIN_ROOT
from chef.mission import document_checks, document_sections


def test_marked_sections_ignore_examples_and_do_not_guess_by_title(tmp_path):
    report = """# Example
<!-- chef:document report -->
````md
## Example <!-- chef:section result -->
This is not the result.
```
## Still inside the example <!-- chef:section result -->
````
<!--
## Hidden <!-- chef:section result -->
-->
## Notes
Not the result.
## 結果 <!-- chef:section result -->
The verified result.
~~~text
## Inside a code block
~~~
## 무엇을 더 확인할까 <!-- chef:section remaining-checks -->
None.
## Próxima acción <!-- chef:section next-step -->
None.
"""
    path = tmp_path / "report.md"

    def issues(text):
        return document_checks.check(path.name, path, text.encode(), tmp_path, tmp_path, {})["issues"]

    assert issues(report) == []
    template = PLUGIN_ROOT / "skills/mission/references/templates/report.md"
    sections, explicit, errors = document_sections.read(template.read_text(encoding="utf-8"), "report")
    assert explicit and not errors and set(sections) == set(document_sections.SECTIONS["report"])
    assert document_sections.report_result(report) == "The verified result.\n~~~text\n## Inside a code block\n~~~"
    assert "expected one section: result" in issues(report.replace(" <!-- chef:section result -->", "")
                                                     .replace("## 結果", "## Current result"))
    assert any("unknown report section ID" in issue for issue in issues(report.replace("section next-step", "section nxt")))
    assert "empty section: next-step" in issues(report.rsplit("None.", 1)[0] + "<!-- Fill this in. -->\n")


def test_managed_detail_uses_the_same_section_contract(tmp_path):
    path = tmp_path / "detail.md"
    english = document_checks.draft("detail", "Sample")
    assert "## Scope <!-- chef:section scope -->" in english
    assert "## Evidence <!-- chef:section evidence -->" in english
    for text in (
        "# Sample\n<!-- chef:document detail -->\n## نطاق <!-- chef:section scope -->\nRead-only.\n"
        "## أدلة <!-- chef:section evidence -->\nObserved.\n",
        "# Sample\n<!-- chef:document detail -->\n## 범위\nRead-only.\n## 근거\nObserved.\n",
    ):
        assert document_checks.check(path.name, path, text.encode(), tmp_path, tmp_path, {})["issues"] == []
