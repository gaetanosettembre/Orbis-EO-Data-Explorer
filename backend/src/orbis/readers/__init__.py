"""Mission reader plugins.

To add a mission, create a module in this package that defines a class implementing
``MissionReader`` decorated with ``@register``, then import it below.
"""

from orbis.readers import prisma  # noqa: F401  (registers the reader)
from orbis.readers.base import MissionReader, ReadContext, ReaderError
from orbis.readers.registry import all_readers, get_reader, reader_for

__all__ = ["MissionReader", "ReadContext", "ReaderError", "all_readers", "get_reader", "reader_for"]
