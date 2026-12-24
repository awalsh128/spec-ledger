# Demo: a tour of the languages

One project with code in Python, TypeScript, Go, Java, Kotlin and C++, and a small spec for each. The [walkthrough](../README.md) uses whole numbers only. This one shows what else a binding can hold: a method and its constructor, an async function, decimals, choices, optional values, lists, records and declared errors.

| Language | Spec | Code | Shows |
| --- | --- | --- | --- |
| Python | `specs/python.md` | `py/booking/refunds.py` | A method with a constructor, an async function, `decimal`, `enum`, `optional`, a declared error, an invariant |
| TypeScript | `specs/typescript.md` | `ts/cart.ts` | A `list` of `record`, an invariant |
| Go | `specs/go.md` | `go/rooms/rooms.go` | An `optional` pointer, a struct result, a declared error |
| Java | `specs/java.md` | `src/main/java/tour/Tags.java` | A `list` in and out, an invariant on its length; built with Gradle |
| Kotlin | `specs/kotlin.md` | `src/main/kotlin/tour/Seat.kt` | A data class as a `record`, a nullable `optional`; built with Gradle |
| C++ | `specs/cpp.md` | `cpp/include/tour/label.h`, `cpp/src/label.cpp` | A function declared in a header; built with CMake |

What each language supports is in the user guide, under [What can be bound](../../docs/user-guide.md#what-can-be-bound).

CI runs every command below and compares what it prints. Run everything from the repository root.

## 🧰 Needs

Python 3.12+, uv (`uv sync` once), git, Perl (to edit a file from the command line) and **Docker running**. You do not need Node, Go, a JDK or a C++ compiler: each language runs in its own image. You download those images once, in the first step below, and the first check builds the project's own on top. Together they take several GB of disk; the C++ one is the largest, at about 1.6 GB.

> [!TIP]
> To see one language only, pull its image, follow its section and skip the others. Code whose binding is not confirmed does not run.

## 🧪 Walkthrough

Run all of it with `uv run python demo/run.py tour`, or step by step as below. The first step copies the project to a new temporary folder and commits it there. To start again, take a new copy.

```sh
D=$(uv run python demo/run.py tour --new)
```

In the printed output, `...` stands for text left out. Where a step is a button, the command presses it for you; `--near` picks the clause, or one of the functions the page suggests for it. To press it yourself, start the page with `uv run spec-ledger review "$D"` and open **Clauses**.

`doctor` finds the languages in the project and checks that each one's image is here. For one that is missing, it prints the `docker pull` command that gets it. This runs those commands for you:

```sh
(uv run spec-ledger doctor "$D" || true) | sed -n 's/^ *fix: docker pull/docker pull --quiet/p' | sh
```

Now every check passes:

```sh
uv run spec-ledger doctor "$D"
```
```
...
ok      TypeScript image: node@sha256:... is present
ok      Java image: eclipse-temurin@sha256:... is present
ok      Kotlin image: eclipse-temurin@sha256:... is present
ok      C++ image: gcc@sha256:... is present
ok      Go image: golang@sha256:... is present
```

### Python

`bind` reads the method's signature, and its constructor's. The constructor's `fee` becomes an input like any other. What the signature cannot say is left as `TODO`:

```sh
uv run spec-ledger bind booking.refunds:Policy.refund "$D"
```
```yaml
binding:
  call: booking.refunds:Policy.refund
  inputs:   # add the domain: min, max, values
    fee: { type: decimal, places: TODO }
    paid: { type: decimal, places: TODO }
    plan: { type: str }
    days_before: { type: int }
  outputs:
    result: { type: decimal, places: TODO }   # name each output field
  errors: []
```

This clause has no binding in the ledger yet. The **Clauses** view shows that draft as a form. Fill in the ranges, the two plans and the error, press **Save binding (unconfirmed)**, then confirm it:

```sh
uv run python demo/press.py "$D" "Save binding (unconfirmed)" --near "refund on a saver" \
  in.fee.places=2 in.fee.min=0 in.fee.max=50 \
  in.paid.places=2 in.paid.min=0 in.paid.max=500 \
  in.plan.type=enum in.plan.values="flex, saver" \
  in.days_before.min=-5 in.days_before.max=60 \
  out.0.name=amount out.0.places=2 errors=TooLate
uv run python demo/press.py "$D" "Confirm binding" --near "refund on a saver"
```
```
Save binding (unconfirmed): Written. Review the change and commit it.
Confirm binding: Written. Review the change and commit it.
```

Add two examples. The second expects the declared error instead of a result:

```sh
uv run python demo/press.py "$D" "Write the example, then run it" --near "refund on a saver" \
  given.fee=10.00 given.paid=100.00 given.plan=saver given.days_before=3 expect.amount=90.00
uv run python demo/press.py "$D" "Write the example, then run it" --near "refund on a saver" \
  given.fee=10.00 given.paid=100.00 given.plan=saver given.days_before=-1 expect.raises=TooLate
```
```
Write the example, then run it: Example e3 written as typed; running it once: pass. ...
Write the example, then run it: Example e4 written as typed; running it once: pass. ...
```

The page has no form for an invariant, so write it in the ledger. This one says a refund is never more than was paid:

```sh
cat >> "$D/specs/python.ledger.yaml" <<'END'
invariants:
  - { id: i1, clause: c1, text: "amount <= paid" }
END
```

The second clause is about `greeting`, an async function whose name is optional. The form cannot describe an optional, list or record input, so its binding is already in the ledger. Confirm it, then check:

```sh
uv run python demo/press.py "$D" "Confirm binding" --near "An email greets"
uv run spec-ledger check "$D"
```
```
Confirm binding: Written. Review the change and commit it.
...
specs/python.md c1: pass  2 of 2 examples
    invariants: pass  i1: ... cases, ... refused
specs/python.md c2: pass  2 of 2 examples
...
```

`refused` counts the generated inputs that raised `TooLate`: they have no amount to compare.

### TypeScript

A list of records is more than a signature draft can fill in, so `bind` leaves `TODO` for both types. The ledger has the binding written out:

```sh
uv run spec-ledger bind cart:countItems "$D"
grep -A 13 'binding:' "$D/specs/typescript.ledger.yaml"
```
```yaml
binding:
  call: cart:countItems
  inputs:   # add the domain: min, max, values
    lines: { type: TODO }
  outputs:
    result: { type: TODO }   # name each output field
  errors: []
    binding:
      call: cart:countItems
      inputs:
        lines:
          type: list
          items:
            type: record
            fields:
              sku: { type: str }
              count: { type: int, min: 0, max: 9 }
      outputs:
        items: { type: int }
      errors: []
...
```

Confirm it:

```sh
uv run python demo/press.py "$D" "Confirm binding" --near "The cart counts"
```
```
Confirm binding: Written. Review the change and commit it.
```

### Go

A Go function returns one value and an `error`. `Assign` returns a struct, and the binding names its fields as outputs. `ErrFull` is an error variable of the package:

```sh
grep -A 9 'binding:' "$D/specs/go.ledger.yaml"
uv run python demo/press.py "$D" "Confirm binding" --near "A room holds"
```
```
    binding:
      call: rooms:Assign
      inputs:
        guests: { type: int, min: 1, max: 8 }
        wanted: { type: optional, of: { type: str } }
      outputs:
        name: { type: str }
        beds: { type: int }
      errors: [ErrFull]
examples:
Confirm binding: Written. Review the change and commit it.
```

### Java

Java is bound by its class: `tour.Tags:firstTwo` is the static method `firstTwo` of `tour.Tags`. The project's own Gradle wrapper compiles it, inside the container:

```sh
grep -A 7 'binding:' "$D/specs/java.ledger.yaml"
uv run python demo/press.py "$D" "Confirm binding" --near "first two tags"
```
```
    binding:
      call: tour.Tags:firstTwo
      inputs:
        tags: { type: list, items: { type: str } }
      outputs:
        shown: { type: list, items: { type: str } }
      errors: []
examples:
Confirm binding: Written. Review the change and commit it.
```

### Kotlin

A top-level Kotlin function belongs to a class named after its file, so `nextSeat` in `Seat.kt` is `tour.SeatKt:nextSeat`. The data class goes in as a record and comes back as one output for each field. `Int?` is an optional:

```sh
grep -A 13 'binding:' "$D/specs/kotlin.ledger.yaml"
uv run python demo/press.py "$D" "Confirm binding" --near "The next seat"
```
```
    binding:
      call: tour.SeatKt:nextSeat
      inputs:
        seat:
          type: record
          fields:
            row: { type: int, min: 1, max: 40 }
            window: { type: bool }
        skip: { type: optional, of: { type: int, min: 1, max: 5 } }
      outputs:
        row: { type: int }
        window: { type: bool }
      errors: []
examples:
Confirm binding: Written. Review the change and commit it.
```

### C++

A C++ function is bound by the header that declares it, so `tour/label:label` is `label` in `tour/label.h`. The project's `CMakeLists.txt` builds the library it links against:

```sh
uv run spec-ledger bind tour/label:label "$D"
```
```yaml
binding:
  call: tour/label:label
  inputs:   # add the domain: min, max, values
    number: { type: int }
  outputs:
    result: { type: str }   # name each output field
  errors: []
```

This clause has no binding yet either, and its types fit the page's form. The page suggests the function twice, from the header and from the source file. Take the header's:

```sh
uv run python demo/press.py "$D" "Save binding (unconfirmed)" --near "tour/label:label" \
  in.number.min=0 in.number.max=200000 out.0.name=text
uv run python demo/press.py "$D" "Confirm binding" --near "parcel label"
uv run python demo/press.py "$D" "Write the example, then run it" --near "parcel label" \
  given.number=42 expect.text=00042
```
```
Save binding (unconfirmed): Written. Review the change and commit it.
Confirm binding: Written. Review the change and commit it.
Write the example, then run it: Example e1 written as typed; running it once: pass. ...
```

Add an invariant for every other number:

```sh
cat >> "$D/specs/cpp.ledger.yaml" <<'END'
invariants:
  - { id: i1, clause: c1, text: "len(text) >= 5" }
END
```

### Check them together

One check covers every language, each in its own container. This takes a minute or more the first time. `--strict` also fails if a clause was left out:

```sh
uv run spec-ledger check --strict "$D"
```
```
Results of this run. For the trust status of each clause, run report.
specs/cpp.md c1: pass  1 of 1 examples
    invariants: pass  i1: 200 cases, 0 refused
specs/go.md c1: pass  2 of 2 examples
specs/java.md c1: pass  2 of 2 examples
    invariants: pass  i1: 200 cases, 0 refused
specs/kotlin.md c1: pass  2 of 2 examples
specs/python.md c1: pass  2 of 2 examples
    invariants: pass  i1: ... cases, ... refused
specs/python.md c2: pass  2 of 2 examples
specs/typescript.md c1: pass  1 of 1 examples
    invariants: pass  i1: 200 cases, 0 refused
```

Commit the records and see the status of each clause. The ones with an invariant are `property-checked`:

```sh
git -C "$D" add --all && git -C "$D" commit --quiet --message "Bind and check every clause"
uv run spec-ledger report "$D"
```
```
specs/cpp.md c1: property-checked: i1: 200 cases, 0 refused at ...; 1 examples; ...
specs/go.md c1: example-verified: 2 of 2 examples at ...
specs/java.md c1: property-checked: i1: 200 cases, 0 refused at ...; 2 examples; ...
specs/kotlin.md c1: example-verified: 2 of 2 examples at ...
specs/python.md c1: property-checked: i1: ... cases, ... refused at ...; 2 examples; ...
specs/python.md c2: example-verified: 2 of 2 examples at ...
specs/typescript.md c1: property-checked: i1: 200 cases, 0 refused at ...; 1 examples; ...
```

### Break one language

Count the cart's lines instead of its items. Only that clause fails:

```sh
perl -pi -e 's/return lines.*/return lines.length;/' "$D/ts/cart.ts"
uv run spec-ledger check "$D" || echo "exit $?"
```
```
Results of this run. For the trust status of each clause, run report.
specs/cpp.md c1: pass  1 of 1 examples
    invariants: pass  i1: 200 cases, 0 refused
specs/go.md c1: pass  2 of 2 examples
specs/java.md c1: pass  2 of 2 examples
    invariants: pass  i1: 200 cases, 0 refused
specs/kotlin.md c1: pass  2 of 2 examples
specs/python.md c1: pass  2 of 2 examples
    invariants: pass  i1: ... cases, ... refused
specs/python.md c2: pass  2 of 2 examples
specs/typescript.md c1: fail  e1: items is 2, expected 3
    invariants: pass  i1: 200 cases, 0 refused
A failure or error is outstanding: see report.
exit 1
```

The invariant still passes, because a count of lines is never negative either. It takes the example to catch this one.
