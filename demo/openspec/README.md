# Demo: an OpenSpec requirement with a timeout boundary

A small project laid out as OpenSpec lays out a capability, and the steps to see spec-ledger find where the spec can be read two ways and record your answer.

- `project/openspec/specs/sessions/spec.md`: the spec, an OpenSpec capability with a purpose, one requirement written with SHALL, and two scenarios, for signing out an idle member.
- `project/openspec/specs/sessions/spec.ledger.yaml`: the records you would write by hand: the requirement and its two scenarios as three clauses sharing one binding, and one example for each scenario.
- `project/src/sessions.py`: the code it describes, `signed_out(idle_minutes)`.
- `project/spec-ledger.yaml`: the configuration that step 1 writes. The copy is made without it.
- `../fake_search.py`: runs `search` with two scripted versions of the function, so it needs no agent and no sign-in.

The ambiguity: the requirement signs a member out *after 15 minutes without activity*. Is a member idle for exactly 15 minutes signed out? The scenarios try 20 minutes and 5, so they do not say.

New to spec-ledger? Start with the [walkthrough](../README.md): it explains each step, and [what you need](../README.md#-needs). This page shows what differs on a OpenSpec spec.

## 🧪 Steps

Run every command from the top folder of this repository, or all of them with `uv run python demo/run.py openspec`. CI runs them and compares what each prints; `...` stands for text left out.

```sh
D=$(uv run python demo/run.py openspec --new)
```

1. Write the configuration. `init --detect` finds the layout and the source folder:
   ```sh
   uv run spec-ledger init --detect --yes "$D"
   ```
   ```
   specs: openspec/specs/**/spec.md (OpenSpec)
   source roots: src (the folder exists)

   Proposed spec-ledger.yaml:
   source_roots: [src]
   specs: [openspec/specs/**/spec.md]

   These match 1 spec file(s): openspec/specs/sessions/spec.md

   Wrote .../spec-ledger.yaml.
   ...
   ```
2. Read the spec. The purpose, the requirement statement and each scenario are one proposed clause; a scenario's GIVEN/WHEN/THEN bullets stay together, under the requirement:
   ```sh
   uv run spec-ledger read "$D/openspec/specs/sessions/spec.md"
   ```
   ```
   .../spec.md: 4 proposed clauses, 6 skipped blocks
   ...
   line 15  sessions Specification > Requirements > Requirement: Idle sign-out > Scenario: Member leaves the app idle
       under: The system SHALL sign a member out after 15 minutes without activity.
       **GIVEN** a member is signed in
       **WHEN** 20 minutes pass with no activity
       **THEN** the member is signed out
       anchor: {file: spec.md, headings: [sessions Specification, Requirements, 'Requirement: Idle sign-out', 'Scenario: Member leaves the app idle'], hash: 9714e17d...}
   ...
   ```
   The ledger accepts the requirement as `c1` and the scenarios as `c2` and `c3`, which share `c1`'s binding (`binding: c1`). Each scenario's WHEN is an example's `given` and its THEN the `expect`.
3. Draft a binding from the function's signature. It writes nothing; the ledger's binding adds the domain (a day, `min: 0, max: 1440`) and names the output `signed_out`:
   ```sh
   uv run spec-ledger bind sessions:signed_out "$D"
   ```
   ```yaml
   binding:
     call: sessions:signed_out
     inputs:   # add the domain: min, max, values
       idle_minutes: { type: int }
     outputs:
       result: { type: bool }   # name each output field
     errors: []
   ```
4. Confirm the binding. Until then `check` runs nothing and says `the binding is not confirmed as written`. Start the page with `uv run spec-ledger review "$D"`, open the printed URL, go to **Clauses**, press **Confirm binding** under `c1`, then stop it with Ctrl-C. This command presses the same button:
   ```sh
   uv run python demo/press.py "$D" "Confirm binding"
   ```
   ```
   Confirm binding: Written. Review the change and commit it.
   ```
5. Check the examples (Docker). The two scenarios pass; the requirement itself has no example of its own:
   ```sh
   uv run spec-ledger check "$D"
   ```
   ```
   ...
   openspec/specs/sessions/spec.md c1: not checked  no checks: the clause has no accepted example
   openspec/specs/sessions/spec.md c2: pass  1 of 1 examples
   openspec/specs/sessions/spec.md c3: pass  1 of 1 examples
   ```
6. Search for disagreement (Docker). The fake candidates sign out from 15 minutes, or only after 15, and disagree at 15 exactly. The search tries the numbers the clauses mention and their neighbours, which is how it gets there:
   ```sh
   uv run python demo/fake_search.py "$D"
   ```
   ```
   Scripted candidates stand in for the agent below: no session starts and nothing is sent.
   ...
   openspec/specs/sessions/spec.md c1: 4 candidates, 200 probes
       ...
       1 open question(s), showing 1:
         idle_minutes=15: signed_out=False (2); signed_out=True (2)  [1 of 200 probes]
   ```
7. See the status. The requirement and both scenarios read `ambiguous`:
   ```sh
   uv run spec-ledger report "$D"
   ```
   ```
   openspec/specs/sessions/spec.md c1: ambiguous: 1 open question(s); beneath it, unchecked: not checked: no accepted example or invariant; ...
   openspec/specs/sessions/spec.md c2: ambiguous: ...
   openspec/specs/sessions/spec.md c3: ambiguous: ...
   ```
8. Answer it. Start the page again, open **Questions**, and press **Pick reading2** (`signed_out=true`: the session ends at 15 minutes, as `src/sessions.py` does). That writes an example (`idle_minutes: 15`, `signed_out: true`, `source: decision:d1`) and a decision `d1` into the ledger. In OpenSpec terms, the answer is a third scenario you could add to the requirement. Or press it from here:
   ```sh
   uv run python demo/press.py "$D" "Pick reading2"
   ```
   ```
   Pick reading2: Written. Review the change and commit it.
   ```
9. Commit the answer, then check and report again. No clause is ambiguous now, and `c1` is checked by the example your answer wrote:
   ```sh
   git -C "$D" add --all && git -C "$D" commit --quiet --message "Answer the question"
   ```
   ```sh
   uv run spec-ledger check "$D" && uv run spec-ledger report "$D"
   ```
   ```
   ...
   openspec/specs/sessions/spec.md c1: example-verified: 1 of 1 examples at ...; sources: 0 human, 1 from an answer; ...
   openspec/specs/sessions/spec.md c2: example-verified: 1 of 1 examples at ...; sources: 1 human, 0 from an answer; ...
   openspec/specs/sessions/spec.md c3: example-verified: 1 of 1 examples at ...; sources: 1 human, 0 from an answer; ...
   ```
