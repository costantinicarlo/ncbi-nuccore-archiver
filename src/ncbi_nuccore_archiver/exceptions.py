"""Application-specific exceptions with CLI exit-code mapping."""

from __future__ import annotations


class NuccoreArchiverError(Exception):
    """Base class for expected application errors."""


class InvalidInputError(NuccoreArchiverError, ValueError):
    """The user supplied invalid input or a dangerous path."""


class ResolutionError(NuccoreArchiverError):
    """An accession or query could not be resolved uniquely."""


class RetrievalError(NuccoreArchiverError):
    """Required NCBI retrieval failed."""


class ValidationError(NuccoreArchiverError):
    """A retrieved or stored record failed validation."""


class ArchiveExistsError(NuccoreArchiverError, FileExistsError):
    """A requested immutable archive path already exists."""
