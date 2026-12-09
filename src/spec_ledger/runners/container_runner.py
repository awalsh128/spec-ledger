"""Runs inside the container. Standard library only, so the project need not install the tool.

Reads one JSON request per line and writes one JSON reply per line. It never sees an expected value.
"""

import dataclasses
import datetime
import decimal
import importlib
import inspect
import json
import os
import random
import signal
import sys
import time


class CaseTimeout(BaseException):
    """Not an Exception, so the code under test does not catch it by accident."""


def take_channel():
    """Keep the real standard streams private and point the ones project code sees at nothing."""
    requests = os.fdopen(os.dup(0), "r", encoding="utf-8")
    replies = os.fdopen(os.dup(1), "w", encoding="utf-8")
    null = os.open(os.devnull, os.O_RDWR)
    for stream in (0, 1, 2):
        os.dup2(null, stream)
    sys.stdin = open(os.devnull, encoding="utf-8")
    sys.stdout = sys.stderr = open(os.devnull, "w", encoding="utf-8")
    return requests, replies


def decode(encoded):
    """An input back as a Python value, by the type the judge sent with it."""
    kind = encoded["type"]
    if kind == "none":
        return None
    value = encoded["value"]
    if kind == "list":
        return [decode(item) for item in value]
    if kind == "dict":
        return {name: decode(item) for name, item in value.items()}
    readers = {
        "int": int,
        "decimal": decimal.Decimal,
        "float": float,
        "date": datetime.date.fromisoformat,
        "datetime": datetime.datetime.fromisoformat,
    }
    return readers.get(kind, lambda same: same)(value)


def encode(value):
    """The value with the type seen here. Raises TypeError for anything outside the closed set."""
    if value is None:
        return {"type": "none"}
    if isinstance(value, bool):
        return {"type": "bool", "value": bool(value)}
    if isinstance(value, int):
        return {"type": "int", "value": str(int(value))}
    if isinstance(value, decimal.Decimal):
        return {"type": "decimal", "value": str(value)}
    if isinstance(value, float):
        return {"type": "float", "value": float.__repr__(value)}
    if isinstance(value, str):
        return {"type": "str", "value": str.__str__(value)}
    if isinstance(value, datetime.datetime):
        return {"type": "datetime", "value": value.isoformat()}
    if isinstance(value, datetime.date):
        return {"type": "date", "value": value.isoformat()}
    if isinstance(value, list):
        return {"type": "list", "value": [encode(item) for item in value]}
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        value = {part.name: getattr(value, part.name) for part in dataclasses.fields(value)}
    if isinstance(value, dict) and all(isinstance(name, str) for name in value):
        return {"type": "dict", "value": {name: encode(item) for name, item in value.items()}}
    raise TypeError(type(value).__name__)


def loaded_modules(entry, source_modules):
    """Where each module that belongs to the source roots was loaded from."""
    found = {}
    for name, module in list(sys.modules.items()):
        if name != entry and name.partition(".")[0] not in source_modules:
            continue
        path = getattr(module, "__file__", None)
        if path is None:
            path = next(iter(getattr(module, "__path__", [])), None)
        found[name] = None if path is None else os.path.abspath(path)
    return found


def run_case(function, inputs, case_seconds):
    """Call the function once and describe what happened as the fields of a reply."""
    # A call that does not fit the function is not the function raising anything.
    try:
        arguments = {name: decode(value) for name, value in inputs.items()}
        try:
            signature = inspect.signature(function)
        except (TypeError, ValueError):
            signature = None
        if signature is not None:
            signature.bind(**arguments)
    except Exception as error:
        return {"outcome": "crash", "detail": f"the inputs do not fit the function: {error}"}

    started = time.monotonic()
    signal.setitimer(signal.ITIMER_REAL, case_seconds)
    try:
        result = function(**arguments)
        signal.setitimer(signal.ITIMER_REAL, 0)
        outcome = None
    except CaseTimeout:
        outcome = {"outcome": "timeout"}
    except Exception as error:
        outcome = {"outcome": "error", "error": type(error).__name__}
    except BaseException as error:
        outcome = {"outcome": "crash", "detail": type(error).__name__}
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
    # The code may have caught the timeout, so the clock decides.
    if time.monotonic() - started >= case_seconds:
        return {"outcome": "timeout"}
    if outcome is not None:
        return outcome
    try:
        return {"outcome": "value", "value": encode(result)}
    except (TypeError, ValueError, RecursionError) as error:
        return {"outcome": "unserializable", "detail": str(error)}


def import_failed(entry, error):
    """The reply fields for a module that raised while it was imported, naming the module and the error."""
    return {"outcome": "crash", "detail": f"import of {entry} failed: {type(error).__name__}: {error}"}


def stop_case(signal_number, frame):
    """The alarm signal's handler."""
    raise CaseTimeout


def main():
    """Take the settings from the first argument, then answer requests until input ends or the function
    cannot be found."""
    settings = json.loads(sys.argv[1])
    requests, replies = take_channel()
    signal.signal(signal.SIGALRM, stop_case)
    sys.path[0:0] = settings["roots"]
    random.seed(settings["random_seed"])

    def reply(message):
        replies.write(json.dumps(message) + "\n")
        replies.flush()

    # Tells the judge that the container ran, so a later exit is not mistaken for Docker failing.
    reply({"started": True})
    for line in requests:
        request = json.loads(line)
        entry, _, function_name = request["call"].partition(":")
        try:
            signal.setitimer(signal.ITIMER_REAL, settings["case_seconds"])
            module = importlib.import_module(entry)
            signal.setitimer(signal.ITIMER_REAL, 0)
        except ModuleNotFoundError as error:
            if error.name == entry:
                reply({"cannot_start": f"function not found: no module {entry}"})
                return
            result = import_failed(entry, error)
        except BaseException as error:
            result = import_failed(entry, error)
        else:
            function = getattr(module, function_name, None)
            if not callable(function):
                reply({"cannot_start": f"function not found: {request['call']}"})
                return
            result = run_case(function, request["inputs"], settings["case_seconds"])
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
        modules = loaded_modules(entry, set(settings["source_modules"]))
        reply({"id": request["id"], "modules": modules, **result})


if __name__ == "__main__":
    main()
