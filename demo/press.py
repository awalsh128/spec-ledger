"""Presses a button on the review page of a demo copy, as a click in the browser would.

Usage: uv run python demo/press.py COPY BUTTON [--near TEXT] [NAME=VALUE ...]

It starts `spec-ledger review`, finds the one form with that button, sends it and stops the page. When several
have it, --near picks the one whose clause, or whose suggested function, holds that text. NAME=VALUE fills a
box or choice of the form; every other field is sent as the page shows it.

It refuses any folder that demo/run.py did not make. On a real project, what these buttons write is yours to
decide on the page.
"""

import argparse
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path

from demo_copy import demo_of
from spec_ledger.review.links import REVIEW_URL_PREFIX

VIEWS = ("/clauses", "/questions", "/", "/setup")
BLOCKS = ("section", "details")  # a clause, and one suggested function inside it


class CannotPress(Exception):
    """The button is not there, or the page refused the form."""


@dataclass
class Form:
    """A form as the page shows it, with the texts it sits under."""

    action: str  # where it is sent
    button: str = ""
    fields: list[tuple[str, str]] = field(default_factory=list)  # in order; a name can come more than once
    near: list[str] = field(default_factory=list)  # the text of each block it is in, inner first

    def names(self) -> set[str]:
        return {name for name, _ in self.fields}


@dataclass
class Block:
    """An open part of the page. Its text leaves out that of the blocks inside it."""

    forms_before: int
    text: str = ""


class ReviewPage(HTMLParser):
    """Reads the forms of a view, and the message the page shows above it."""

    def __init__(self, html: str):
        super().__init__()
        self.forms: list[Form] = []
        self.message = ""
        self._inside = ""  # the tag whose text comes next
        self._field = ""  # the name of the open select or textarea
        self._open: list[Block] = []  # inner last
        self.feed(html)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._inside = tag
        attributes = {name: value or "" for name, value in attrs}  # a bare attribute has no value
        if tag in BLOCKS:
            self._open.append(Block(len(self.forms)))
        elif tag == "form":
            self.forms.append(Form(attributes["action"]))
        elif tag == "input" and (attributes.get("type") != "checkbox" or "checked" in attributes):
            self.forms[-1].fields.append((attributes["name"], attributes.get("value", "")))
        elif tag in ("select", "textarea"):
            self._field = attributes["name"]
        elif tag == "option" and "selected" in attributes:
            self._inside = "selected option"

    def handle_endtag(self, tag: str) -> None:
        self._inside = ""
        if tag in BLOCKS:
            block = self._open.pop()
            for form in self.forms[block.forms_before :]:
                form.near.append(block.text)

    def handle_data(self, data: str) -> None:
        if self._open:
            self._open[-1].text += data
        if self._inside == "button":
            self.forms[-1].button += data
        elif self._inside in ("selected option", "textarea"):
            self.forms[-1].fields.append((self._field, data))
        elif self._inside == "strong" and not self.message:
            self.message = data


@contextmanager
def review_page(root: Path) -> Iterator[str]:
    """The address of a running review page for this project, which stops at the end."""
    command = [sys.executable, "-m", "spec_ledger", "review", str(root)]
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) as server:
        assert server.stdout is not None  # piped above
        try:
            line = server.stdout.readline()
            if not line.startswith(REVIEW_URL_PREFIX):
                raise CannotPress(f"the review page did not start: {line}{server.stdout.read()}")
            yield line.removeprefix(REVIEW_URL_PREFIX).strip()
        finally:
            server.terminate()


def press(address: str, button: str, near: str, filled: dict[str, str]) -> str:
    """Send the one form with this button, and give the page's message. Raises CannotPress."""
    forms = [form for view in VIEWS for form in _read(urllib.parse.urljoin(address, view), address).forms]
    found = [
        form
        for form in forms
        if form.button == button and (not near or any(near in text for text in form.near))
    ]
    if len(found) != 1:
        buttons = ", ".join(sorted({form.button for form in forms})) or "none"
        where = f" near {near!r}" if near else ""
        raise CannotPress(f"{len(found)} forms have the button {button!r}{where}. The buttons are: {buttons}")
    (form,) = found
    unknown = filled.keys() - form.names()
    if unknown:
        raise CannotPress(f"{button!r} has no field {', '.join(sorted(unknown))}")

    fields = [(name, filled.get(name, value)) for name, value in form.fields]
    body = urllib.parse.urlencode(fields).encode()
    try:
        with urllib.request.urlopen(urllib.parse.urljoin(address, form.action), body) as reply:
            return ReviewPage(reply.read().decode()).message
    except urllib.error.HTTPError as error:
        raise CannotPress(ReviewPage(error.read().decode()).message or str(error)) from error


def _read(view: str, address: str) -> ReviewPage:
    token = urllib.parse.urlsplit(address).query
    with urllib.request.urlopen(f"{view}?{token}") as reply:
        return ReviewPage(reply.read().decode())


def _name_and_value(text: str) -> tuple[str, str]:
    name, equals, value = text.partition("=")
    if not equals:
        raise argparse.ArgumentTypeError(f"{text!r} is not NAME=VALUE")
    return name, value


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(usage=__doc__)
    parser.add_argument("copy", type=Path)
    parser.add_argument("button")
    parser.add_argument("--near", default="")
    parser.add_argument("filled", nargs="*", type=_name_and_value)
    arguments = parser.parse_intermixed_args(argv)

    root, button = arguments.copy, arguments.button
    if demo_of(root) is None:
        print(f"{root} is not a copy made by demo/run.py, so nothing was pressed.", file=sys.stderr)
        return 1
    try:
        with review_page(root) as address:
            message = press(address, button, arguments.near, dict(arguments.filled))
    except CannotPress as error:
        print(f"Not pressed: {error}", file=sys.stderr)
        return 1
    print(f"{button}: {message}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
