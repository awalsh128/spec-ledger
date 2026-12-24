"""`spec-ledger lsp`: the language server over stdin and stdout, built on pygls.

It computes the report as `spec-ledger report` does (never with `--fresh`, so it runs no check and builds no
image) and reads the spec as the editor holds it. It learns about changes on disk from the client's file
watcher, and on save.
"""

import asyncio
from importlib.metadata import version
from pathlib import Path
from urllib.parse import unquote, urlsplit

from lsprotocol import types
from pygls.lsp.server import LanguageServer

from spec_ledger.config import CONFIG_NAME, ConfigError, load_config
from spec_ledger.judging.report import Report, report_project
from spec_ledger.kits import shipped_kits
from spec_ledger.lsp import view
from spec_ledger.lsp.review_page import ReviewPage
from spec_ledger.runners.docker_runner import DEPENDENCY_FILES
from spec_ledger.spec.ledger import LedgerError, ledger_path, load_ledger
from spec_ledger.spec.reader import ClauseEdit, edit_changes
from spec_ledger.store import STATE_DIR

NAME = "spec-ledger"
REFRESH_DELAY = 1.0  # seconds to wait for more file events before reporting again
RECORDS = (
    CONFIG_NAME,
    "**/*.md",
    "**/*.ledger.yaml",
    "**/*.failures.yaml",
    f"{STATE_DIR}/evidence.yaml",
    f"{STATE_DIR}/searches.json",
)


def watched_patterns() -> list[str]:
    """The files whose change can change a status: the records, and each kit's code and dependency files."""
    patterns = set()
    for kit in shipped_kits():
        patterns.update(f"**/*{extension}" for extension in kit.extensions)
        dependencies = kit.dependency_files or DEPENDENCY_FILES
        patterns.update(f"**/{pattern.removeprefix('**/')}" for pattern in dependencies)
    return [*RECORDS, *sorted(patterns)]


class SpecLedgerServer(LanguageServer):
    """Holds the last report and the review page of the project at the workspace root."""

    def __init__(self) -> None:
        super().__init__(NAME, version("spec-ledger"))
        self.report: Report | None = None
        self.review_page: ReviewPage | None = None
        self._refresh: asyncio.Task | None = None

    @property
    def root(self) -> Path | None:
        path = self.workspace.root_path
        return Path(path) if path else None

    def spec_of(self, uri: str) -> str | None:
        """The configured spec at `uri`, as the configuration names it, or None."""
        return spec_at(self.root, uri)

    def schedule_refresh(self, delay: float = REFRESH_DELAY) -> None:
        """Report again after `delay`; a newer call replaces a pending one."""
        if self._refresh is not None and not self._refresh.done():
            self._refresh.cancel()
        self._refresh = asyncio.ensure_future(self._refresh_after(delay))

    async def _refresh_after(self, delay: float) -> None:
        await asyncio.sleep(delay)
        root = self.root
        if root is None:
            return
        try:
            self.report = await asyncio.to_thread(report_project, root)
        except (ConfigError, OSError) as error:
            self.window_log_message(
                types.LogMessageParams(type=types.MessageType.Warning, message=str(error))
            )
            return
        for uri in list(self.workspace.text_documents):
            self.publish(uri)
        self.workspace_code_lens_refresh(None)

    def publish(self, uri: str) -> None:
        """The report's diagnostics for the spec at `uri`, with the warnings of its unsaved edits, and its
        clause statuses for clients that mark the gutter."""
        spec, root = self.spec_of(uri), self.root
        if spec is None or root is None:
            return
        diagnostics = view.report_diagnostics(self.report, spec, root)
        diagnostics += view.edit_diagnostics(self._edits(uri, spec), self.report, spec)
        self.text_document_publish_diagnostics(
            types.PublishDiagnosticsParams(uri=uri, diagnostics=diagnostics)
        )
        self.protocol.notify(view.STATUSES, view.spec_statuses(self.report, spec, uri))

    def _edits(self, uri: str, spec: str) -> tuple[ClauseEdit, ...]:
        """How the editor's text of the spec changes its clauses against the saved file; none when the
        ledger or the saved file cannot be read."""
        root = self.root
        if root is None:
            return ()
        try:
            clauses = load_ledger(ledger_path(root, spec)).clauses
            saved = (root / spec).read_text(encoding="utf-8")
        except (LedgerError, OSError, UnicodeDecodeError):
            return ()
        return edit_changes(clauses, saved, self.workspace.get_text_document(uri).source)


def spec_at(root: Path | None, uri: str) -> str | None:
    """The spec at `uri` as the configuration in `root` names it, or None when `uri` is no configured spec."""
    if root is None or urlsplit(uri).scheme != "file":
        return None
    try:
        relative = Path(unquote(urlsplit(uri).path)).resolve().relative_to(root.resolve()).as_posix()
        specs = load_config(root).specs
    except (ValueError, ConfigError, OSError):
        return None
    return relative if relative in specs else None


server = SpecLedgerServer()


@server.feature(types.INITIALIZED)
async def initialized(ls: SpecLedgerServer, params: types.InitializedParams) -> None:
    watchers = [types.FileSystemWatcher(glob_pattern=pattern) for pattern in watched_patterns()]
    registration = types.Registration(
        id="spec-ledger-files",
        method=types.WORKSPACE_DID_CHANGE_WATCHED_FILES,
        register_options=types.DidChangeWatchedFilesRegistrationOptions(watchers=watchers),
    )
    watched = ls.client_capabilities.workspace and ls.client_capabilities.workspace.did_change_watched_files
    if watched and watched.dynamic_registration:
        ls.client_register_capability(types.RegistrationParams(registrations=[registration]))
    ls.schedule_refresh(delay=0)


@server.feature(types.TEXT_DOCUMENT_DID_OPEN)
def did_open(ls: SpecLedgerServer, params: types.DidOpenTextDocumentParams) -> None:
    ls.publish(params.text_document.uri)


@server.feature(types.TEXT_DOCUMENT_DID_CHANGE)
def did_change(ls: SpecLedgerServer, params: types.DidChangeTextDocumentParams) -> None:
    ls.publish(params.text_document.uri)


@server.feature(types.TEXT_DOCUMENT_DID_SAVE)
def did_save(ls: SpecLedgerServer, params: types.DidSaveTextDocumentParams) -> None:
    ls.schedule_refresh()


@server.feature(types.WORKSPACE_DID_CHANGE_WATCHED_FILES)
def did_change_watched_files(ls: SpecLedgerServer, params: types.DidChangeWatchedFilesParams) -> None:
    ls.schedule_refresh()


@server.feature(types.TEXT_DOCUMENT_CODE_LENS)
def code_lens(ls: SpecLedgerServer, params: types.CodeLensParams) -> list[types.CodeLens]:
    spec = ls.spec_of(params.text_document.uri)
    return view.code_lenses(ls.report, spec) if spec else []


@server.feature(types.TEXT_DOCUMENT_HOVER)
def hover(ls: SpecLedgerServer, params: types.HoverParams) -> types.Hover | None:
    spec = ls.spec_of(params.text_document.uri)
    text = view.hover_text(ls.report, spec, params.position.line) if spec else None
    if text is None:
        return None
    return types.Hover(contents=types.MarkupContent(kind=types.MarkupKind.Markdown, value=text))


@server.feature(types.TEXT_DOCUMENT_CODE_ACTION)
def code_action(ls: SpecLedgerServer, params: types.CodeActionParams) -> list[types.CodeAction]:
    spec = ls.spec_of(params.text_document.uri)
    if spec is None:
        return []
    clauses = {str(diagnostic.data) for diagnostic in params.context.diagnostics if diagnostic.data}
    clauses |= {status.clause for status in view.clauses_at(ls.report, spec, params.range.start.line)}
    return [view.review_action(spec, clause) for clause in sorted(clauses)]


@server.command(view.OPEN_REVIEW)
def open_review(ls: SpecLedgerServer, *arguments: object) -> None:
    focus = view.parse_focus(arguments)
    root = ls.root
    if root is None:
        return
    if ls.review_page is None:
        ls.review_page = ReviewPage(root)
    try:
        url = ls.review_page.url_for(focus.spec, focus.clause)
    except OSError as error:
        ls.window_show_message(types.ShowMessageParams(type=types.MessageType.Error, message=str(error)))
        return
    ls.window_show_document(types.ShowDocumentParams(uri=url, external=True))


@server.feature(types.SHUTDOWN)
def shutdown(ls: SpecLedgerServer, *_) -> None:
    if ls.review_page is not None:
        ls.review_page.stop()


def serve() -> int:
    """Serves over stdin and stdout until the client says exit."""
    server.start_io()
    return 0
