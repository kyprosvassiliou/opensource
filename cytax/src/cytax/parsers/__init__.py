"""Venue parsers and format detection."""
from __future__ import annotations

from . import cryptocom_app, revolut_crypto, xrpl_account

PARSERS = (revolut_crypto, cryptocom_app, xrpl_account)


class UnrecognisedFormatError(Exception):
    """No registered parser claims this file's header."""


def parser_for(header: list[str]):
    """Return the parser module whose ``matches`` claims this header, or None."""
    for parser in PARSERS:
        if parser.matches(header):
            return parser
    return None
