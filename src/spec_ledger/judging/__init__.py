"""Check clauses against the code and say how far each result can be trusted.

Rules that decide a status also live outside this package: spec/invariants.py, spec/records.py
(which examples count, record errors), spec/reader.py (source changed, orphaned) and
ambiguity/questions.py (whether a question is settled).
"""
