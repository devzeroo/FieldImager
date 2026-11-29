"""Exception hierarchy shared by every FieldImager component."""


class FieldImagerError(Exception):
    """Base class for every error raised by FieldImager code."""


class ConfigError(FieldImagerError):
    """The configuration file is missing, malformed or holds an invalid value.

    Configuration problems are always fatal: the daemon refuses to start
    rather than fall back to guessed values (fail closed, SDD P-1).
    """


class AuditError(FieldImagerError):
    """The audit log cannot be written or was used incorrectly."""


class UnknownEventError(AuditError):
    """An event name that is not in the catalog (SDD 15.4) was emitted."""


class AuditClosedError(AuditError):
    """An event was appended to an audit log that is already closed."""
