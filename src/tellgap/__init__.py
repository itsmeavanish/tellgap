"""TellGap: a test for your telemetry.

TellGap checks a proposed telemetry configuration change against a corpus of
labelled, recorded failures and reports, with a witness, every pair of failure
classes that becomes indistinguishable under the change.

A pass means no collision on the evaluated corpus. A fail is a witness.
"""

__version__ = "0.1.0.dev0"
