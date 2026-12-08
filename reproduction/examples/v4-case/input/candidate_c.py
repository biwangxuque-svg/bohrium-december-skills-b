"""Candidate C: depends on a module that is not available.

Planted run failure for the self-test: init must record the crash
diagnosis instead of silently dropping this candidate.
"""
import nonexistent_module_xyz  # noqa: F401

print("accuracy = 0.9")
