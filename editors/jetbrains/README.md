# spec-ledger for JetBrains IDEs

A plugin that runs `spec-ledger lsp` for Markdown files through [LSP4IJ](https://github.com/redhat-developer/lsp4ij).
It works in IntelliJ IDEA, PyCharm and the other JetBrains IDEs from 2024.2 on, Community editions included.
It needs the LSP4IJ plugin (install it from the Marketplace first) and `spec-ledger` with the `lsp` extra:
on the `PATH` (`uv tool install --from . 'spec-ledger[lsp]'` in a clone of the repository) or set in
**Settings > Tools > spec-ledger**. A binary from CI ([`packaging/`](../../packaging)) works there too.
Nothing is downloaded.

What you get, from LSP4IJ: each clause's status as a code lens above it, failing, changed and orphaned clauses
as problems, a warning while you type that an edit will need re-accepting, open questions on hover, and a
quick fix that opens the clause on the review page. LSP4IJ's **Language Servers** tool window shows the
server's state and log. The gutter icons and status bar of the VS Code client are not in this plugin.

It is not published yet. To try it, build it and install the zip with **Settings > Plugins > Install Plugin
from Disk...**:

```sh
./gradlew buildPlugin   # build/distributions/spec-ledger-jetbrains-0.0.0.zip
```

Gradle downloads a Java 21 toolchain when none is installed. `./gradlew test` runs the unit tests and
`./gradlew verifyPlugin` checks the plugin against the oldest and newest IDE it supports; CI runs both. The
IDE behaviour itself is checked by hand.
