# (C) %COMPANY%
"""forensics_engine — the Hermes-free core of the forensics plugin.

Nothing in this package imports Hermes, so it builds and tests on the
system Python (doc/DESIGN.md §9). Modules import each other relatively, so
the package works both top-level (tests, dashboard backend) and as a
subpackage of the Hermes plugin.
"""
