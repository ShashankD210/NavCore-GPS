#!/usr/bin/env python3
"""Validate NavCore's HTML structure and inline JavaScript."""

import ast
import os
import shutil
import subprocess
import tempfile
from html.parser import HTMLParser

BASE = os.path.dirname(os.path.abspath(__file__))
HTML_FILE = os.path.join(BASE, "navcore.html")
PYTHON_FILE = os.path.join(BASE, "validate.py")


class NavCoreHTMLParser(HTMLParser):
    """Collect document structure, IDs, images, and inline scripts."""

    VOID_TAGS = {
        "area", "base", "br", "col", "embed", "hr", "img", "input",
        "link", "meta", "param", "source", "track", "wbr",
    }

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ids = set()
        self.duplicates = set()
        self.images_without_alt = 0
        self.tags = set()
        self.inline_scripts = []
        self._script_chunks = None

    def handle_starttag(self, tag, attrs):
        self.tags.add(tag)
        attrs = dict(attrs)
        element_id = attrs.get("id")
        if element_id:
            if element_id in self.ids:
                self.duplicates.add(element_id)
            self.ids.add(element_id)
        if tag == "img" and "alt" not in attrs:
            self.images_without_alt += 1
        if tag == "script":
            script_type = attrs.get("type", "").lower()
            is_javascript = not script_type or script_type in {
                "text/javascript", "application/javascript", "module"
            }
            self._script_chunks = [] if is_javascript and "src" not in attrs else None

    def handle_data(self, data):
        if self._script_chunks is not None:
            self._script_chunks.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self._script_chunks is not None:
            self.inline_scripts.append("".join(self._script_chunks))
            self._script_chunks = None


def main():
    errors = []
    warnings = []

    if not os.path.isfile(HTML_FILE):
        print("ERROR: navcore.html is missing")
        return 1

    with open(HTML_FILE, encoding="utf-8") as source:
        html = source.read()

    parser = NavCoreHTMLParser()
    try:
        parser.feed(html)
        parser.close()
    except Exception as exc:  # HTMLParser should be tolerant, but report failures.
        errors.append(f"HTML parsing failed: {exc}")

    if not html.lstrip().lower().startswith("<!doctype html>"):
        errors.append("Missing HTML5 doctype")

    for required in ("html", "head", "body"):
        if required not in parser.tags:
            errors.append(f"Missing <{required}> element")

    if parser.duplicates:
        errors.append("Duplicate element IDs: " + ", ".join(sorted(parser.duplicates)))

    if parser.images_without_alt:
        warnings.append(
            f"{parser.images_without_alt} image element(s) are missing alt attributes"
        )

    try:
        with open(PYTHON_FILE, encoding="utf-8") as source:
            ast.parse(source.read(), filename=PYTHON_FILE)
    except (OSError, SyntaxError) as exc:
        errors.append(f"Python syntax check failed: {exc}")

    node = shutil.which("node")
    if node:
        with tempfile.TemporaryDirectory(prefix="navcore-check-") as temp_dir:
            for index, script in enumerate(parser.inline_scripts, start=1):
                script_path = os.path.join(temp_dir, f"inline-{index}.js")
                with open(script_path, "w", encoding="utf-8") as output:
                    output.write(script)
                result = subprocess.run(
                    [node, "--check", script_path],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                if result.returncode:
                    detail = (result.stderr or result.stdout).strip()
                    errors.append(f"Inline JavaScript block {index} failed: {detail}")
    else:
        warnings.append("Node.js not found; inline JavaScript syntax check was skipped")

    print(f"Checked navcore.html ({len(html)} characters)")
    print(f"Found {len(parser.ids)} unique element IDs and {len(parser.inline_scripts)} inline JavaScript block(s)")

    if warnings:
        for warning in warnings:
            print(f"WARNING: {warning}")
    if errors:
        for error in errors:
            print(f"ERROR: {error}")
        return 1

    print("All available validation checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
