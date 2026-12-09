/** Shows the server's clause statuses as gutter icons and in a status bar item. */

import * as vscode from "vscode";

import { ICONS, gutterMarks, statusBarView, type Icon, type SpecStatuses } from "./presentation.js";

/** The client command the status bar item runs. */
export const OPEN_REVIEW_PAGE = "specLedger.openReviewPage";

/** Holds the last statuses of each spec and draws them on the editors that show it. */
export class StatusView implements vscode.Disposable {
  private readonly decorations: ReadonlyMap<Icon, vscode.TextEditorDecorationType>;
  private readonly statusBar: vscode.StatusBarItem;
  private readonly bySpec = new Map<string, SpecStatuses>();
  private readonly listeners: vscode.Disposable[];

  constructor(context: vscode.ExtensionContext) {
    this.decorations = new Map(
      ICONS.map((icon) => [
        icon,
        vscode.window.createTextEditorDecorationType({
          gutterIconPath: context.asAbsolutePath(`images/gutter/${icon}.svg`),
          gutterIconSize: "contain",
        }),
      ]),
    );
    this.statusBar = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Left, 0);
    this.statusBar.command = OPEN_REVIEW_PAGE;
    this.listeners = [
      vscode.window.onDidChangeVisibleTextEditors(() => {
        this.drawAll();
      }),
      vscode.window.onDidChangeActiveTextEditor(() => {
        this.drawStatusBar();
      }),
    ];
  }

  /** Replaces one spec's statuses and redraws the editors that show it. */
  update(spec: SpecStatuses): void {
    this.bySpec.set(vscode.Uri.parse(spec.uri).toString(), spec);
    this.drawAll();
  }

  /** Forgets every status, as when the servers restart. */
  clear(): void {
    this.bySpec.clear();
    this.drawAll();
  }

  dispose(): void {
    for (const decoration of this.decorations.values()) {
      decoration.dispose();
    }
    this.statusBar.dispose();
    for (const listener of this.listeners) {
      listener.dispose();
    }
  }

  private drawAll(): void {
    for (const editor of vscode.window.visibleTextEditors) {
      this.drawGutter(editor);
    }
    this.drawStatusBar();
  }

  private drawGutter(editor: vscode.TextEditor): void {
    const spec = this.bySpec.get(editor.document.uri.toString());
    const marks = spec ? gutterMarks(spec) : [];
    for (const [icon, decoration] of this.decorations) {
      const options = marks
        .filter((mark) => mark.icon === icon && mark.line < editor.document.lineCount)
        .map((mark) => ({
          range: new vscode.Range(mark.line, 0, mark.line, 0),
          hoverMessage: new vscode.MarkdownString().appendText(mark.hover),
        }));
      editor.setDecorations(decoration, options);
    }
  }

  private drawStatusBar(): void {
    const uri = vscode.window.activeTextEditor?.document.uri.toString();
    const spec = uri === undefined ? undefined : this.bySpec.get(uri);
    if (spec === undefined) {
      this.statusBar.hide();
      return;
    }
    const view = statusBarView(spec);
    this.statusBar.text = view.text;
    this.statusBar.tooltip = view.tooltip;
    this.statusBar.show();
  }
}
