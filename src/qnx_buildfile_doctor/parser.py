"""Buildfile parser for mkifs buildfiles (QNX Neutrino).

Grammar implemented (QNX 8.0 mkifs docs, fetched 2026-12-03):

* Each logical line is ``[attributes] file_specification``; both parts
  are optional. An attribute-only line applies to all subsequent files
  ("sticky" attributes).
* Attributes live in ONE pair of square brackets, tokens separated by
  whitespace; ``[uid=5] [gid=5]`` on one line is wrong (E002).
* Attribute token: optional ``?`` (conditional), then ``+name``/``-name``
  (boolean) or ``name=value`` (value, no spaces around ``=``). A value
  containing spaces must be double-quoted.
* File specification forms: ``path`` | ``target=host`` |
  ``target={ ... }`` (inline file). Inline contents may not be on the
  same line as the opening/closing brace; inside an inline file a
  backslash escapes the next character and ``#`` is NOT a comment.
* Outside inline files a backslash escapes ``\\``, a newline (line
  continuation), ``$``, ``"`` and ``]`` inside attributes.
* ``#`` starts a comment only when at the start of a line or preceded
  by whitespace; a ``#`` glued to a token is part of the token (and is
  flagged W001, because the docs require a space before ``#``).
* Filenames with spaces/special characters may be double-quoted.

The parser is deliberately strict about structure and lenient about
content: it reports parse problems as E001 findings and keeps going so
the rule engine can still check the rest of the file.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .attributes import DEFAULT_PREFIX

__all__ = [
    "Attribute",
    "Entry",
    "InlineLine",
    "Buildfile",
    "Finding",
    "parse_buildfile",
]


@dataclass
class Finding:
    """One lint finding."""

    rule: str
    severity: str  # "error" | "warning"
    line: int
    message: str
    suggestion: str = ""

    def to_dict(self) -> dict:
        return {
            "rule": self.rule,
            "severity": self.severity,
            "line": self.line,
            "message": self.message,
            "suggestion": self.suggestion,
        }


@dataclass
class Attribute:
    """One attribute token from inside ``[...]``."""

    name: str
    value: str | None  # None for boolean attributes
    sign: str | None  # "+" / "-" for booleans, None for value attributes
    conditional: bool  # leading "?"
    raw: str
    line: int

    @property
    def is_boolean(self) -> bool:
        return self.value is None


@dataclass
class InlineLine:
    lineno: int
    text: str


@dataclass
class Entry:
    """One buildfile entry (one logical line + optional inline file)."""

    lineno: int
    raw: str
    attrs: list[Attribute] = field(default_factory=list)
    effective_attrs: dict[str, Attribute] = field(default_factory=dict)
    target: str | None = None
    host: str | None = None
    inline: list[InlineLine] | None = None
    sticky_only: bool = False

    @property
    def is_bootstrap(self) -> bool:
        return "virtual" in self.effective_attrs or "physical" in self.effective_attrs

    @property
    def is_script(self) -> bool:
        attr = self.effective_attrs.get("script")
        return attr is not None and attr.sign != "-"

    @property
    def is_optional(self) -> bool:
        attr = self.effective_attrs.get("optional")
        return attr is not None and attr.sign != "-"

    @property
    def is_include(self) -> bool:
        """[+include] entry: another buildfile included in place."""
        attr = self.effective_attrs.get("include")
        return attr is not None and attr.sign != "-"

    @property
    def file_type(self) -> str | None:
        attr = self.effective_attrs.get("type")
        return attr.value if attr is not None else None

    def effective_target(self) -> str | None:
        """Target path inside the image, honouring the ``prefix`` attr."""
        if self.target is None:
            return None
        if self.target.startswith("/") or "=" in (self.target or ""):
            return self.target
        prefix_attr = self.effective_attrs.get("prefix")
        prefix = prefix_attr.value if prefix_attr else DEFAULT_PREFIX
        return prefix.rstrip("/") + "/" + self.target


@dataclass
class Buildfile:
    path: str
    text: str
    entries: list[Entry] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)

    @property
    def processor(self) -> str:
        """CPU from the virtual attribute, else the documented default."""
        from .attributes import DEFAULT_CPU

        for entry in self.entries:
            attr = entry.effective_attrs.get("virtual")
            if attr and attr.value:
                head = attr.value.split(None, 1)[0]
                # CPU and bootfile may be separated by "," or "/".
                parts = re.split(r"[,/]", head)
                if len(parts) == 2 and parts[0]:
                    return parts[0]
                return DEFAULT_CPU
        return DEFAULT_CPU


# ---------------------------------------------------------------------------
# Low-level helpers
# ---------------------------------------------------------------------------

_QUOTED = re.compile(r'"((?:[^"\\]|\\.)*)"')

# A `#` starts a comment only at the start of a line or after whitespace.
# Everything else is part of the token. Returns (code, had_glued_hash).
def _strip_comment(line: str) -> tuple[str, bool]:
    in_quote = False
    escaped = False
    for i, ch in enumerate(line):
        if escaped:
            escaped = False
            continue
        if ch == "\\":
            escaped = True
            continue
        if ch == '"':
            in_quote = not in_quote
            continue
        if ch == "#" and not in_quote:
            if i == 0 or line[i - 1] in " \t":
                return line[:i].rstrip(), False
            # Glued '#': the docs require a space before '#', so mkifs
            # may treat it as part of the token. The linter flags it
            # (W001) and parses the line as if the '#' started a comment,
            # which matches the author's intent; the exact mkifs behaviour
            # for a glued '#' is UNVERIFIED (needs SDP docs/testing).
            return line[:i].rstrip(), True
    return line, False


def _find_closing_bracket(text: str, start: int) -> int:
    """Index of the ``]`` closing the attribute group opened at ``start``.

    Respects ``\\]`` escapes and double-quoted values. Returns -1.
    """
    in_quote = False
    escaped = False
    for i in range(start + 1, len(text)):
        ch = text[i]
        if escaped:
            escaped = False
            continue
        if ch == "\\":
            escaped = True
            continue
        if ch == '"':
            in_quote = not in_quote
            continue
        if ch == "]" and not in_quote:
            return i
    return -1


def _split_bracket_tokens(content: str, lineno: int) -> tuple[list[Attribute], list[Finding]]:
    """Split the inside of ``[...]`` into attribute tokens.

    Handles quoted values containing spaces. Returns (attrs, findings).
    """
    attrs: list[Attribute] = []
    findings: list[Finding] = []
    # Detect spaces around "=" (docs: no spaces around the equals sign).
    # When this fires the tokens are unreliable, so report E005 alone and
    # skip token-level findings for this bracket group.
    in_quote = False
    equals_space = False
    for i, ch in enumerate(content):
        if ch == '"':
            in_quote = not in_quote
        elif ch == "=" and not in_quote:
            before = content[i - 1] if i > 0 else ""
            after = content[i + 1] if i + 1 < len(content) else ""
            if before in " \t" or after in " \t":
                equals_space = True
                break
    if equals_space:
        findings.append(
            Finding(
                "E005", "error", lineno,
                "Space around '=' inside an attribute.",
                "Write [uid=5], not [uid = 5] (QNX docs: no spaces "
                "around the equals sign).",
            )
        )
        return attrs, findings
    # Tokenise on whitespace, respecting quotes.
    tokens: list[str] = []
    current: list[str] = []
    in_quote = False
    escaped = False
    for ch in content:
        if escaped:
            current.append(ch)
            escaped = False
            continue
        if ch == "\\":
            current.append(ch)
            escaped = True
            continue
        if ch == '"':
            in_quote = not in_quote
            current.append(ch)
            continue
        if ch in " \t" and not in_quote:
            if current:
                tokens.append("".join(current))
                current = []
            continue
        current.append(ch)
    if current:
        tokens.append("".join(current))

    for token in tokens:
        raw = token
        conditional = token.startswith("?")
        if conditional:
            token = token[1:]
        if not token:
            findings.append(
                Finding("E001", "error", lineno,
                        "Empty attribute token (a lone '?').",
                        "Remove the stray '?' or write a real attribute.")
            )
            continue
        if token[0] in "+-":
            sign, name, value = token[0], token[1:], None
            if "=" in name:
                findings.append(
                    Finding("E001", "error", lineno,
                            f"Boolean attribute '[{raw}]' must not take a "
                            f"value.",
                            "Write [+raw], not [+raw=1].")
                )
                continue
        elif "=" in token:
            name, value = token.split("=", 1)
            sign = None
            if value.startswith('"') and value.endswith('"') and len(value) >= 2:
                value = _QUOTED.match(value).group(1) if _QUOTED.match(value) else value[1:-1]
        else:
            # Bare name. A known *value* or *bool-or-value* attribute
            # may appear bare (e.g. [compress] — the 8.0 docs show both
            # [+compress] and [compress=3]); accept it with an empty
            # value and let the value validator decide.
            from .attributes import KNOWN_ATTRIBUTES as _KNOWN

            bare = token
            if bare in _KNOWN and _KNOWN[bare][0] in ("value", "bool-or-value"):
                attrs.append(Attribute(name=bare, value="", sign=None,
                                       conditional=conditional, raw=raw,
                                       line=lineno))
                continue
            findings.append(
                Finding("E001", "error", lineno,
                        f"Malformed attribute token '[{raw}]': expected "
                        f"[+name], [-name] or [name=value].",
                        "Prefix boolean attributes with + or -, e.g. [+raw].")
            )
            continue
        if not name:
            findings.append(
                Finding("E001", "error", lineno,
                        f"Malformed attribute token '[{raw}]': empty name.",
                        "Write the attribute name, e.g. [uid=0].")
            )
            continue
        attrs.append(Attribute(name=name, value=value, sign=sign,
                               conditional=conditional, raw=raw, line=lineno))
    return attrs, findings


def _split_file_spec(spec: str) -> tuple[str | None, str | None, bool]:
    """Split a file specification into (target, host, is_inline_open).

    ``target=host`` -> (target, host, False); ``target={`` -> (target, None,
    True); ``path`` -> (path, None, False) with host resolved later as the
    bare path itself. Quoted names are unquoted.
    """
    spec = spec.strip()
    if not spec:
        return None, None, False
    # Find the first unquoted '='.
    in_quote = False
    escaped = False
    eq = -1
    for i, ch in enumerate(spec):
        if escaped:
            escaped = False
            continue
        if ch == "\\":
            escaped = True
            continue
        if ch == '"':
            in_quote = not in_quote
            continue
        if ch == "=" and not in_quote:
            eq = i
            break
    if eq == -1:
        target = _unquote(spec)
        return target, None, False
    target = _unquote(spec[:eq].strip())
    rest = spec[eq + 1:].strip()
    if rest == "{":
        return target, None, True
    if rest.startswith("{"):
        # Content on the same line as the opening brace: not allowed.
        return target, rest, True
    return target, _unquote(rest), False


def _unquote(text: str) -> str:
    text = text.strip()
    if len(text) >= 2 and text.startswith('"') and text.endswith('"'):
        body = text[1:-1]
        return body.replace('\\"', '"').replace("\\\\", "\\")
    return text


# ---------------------------------------------------------------------------
# The parser
# ---------------------------------------------------------------------------

def parse_buildfile(path: str, text: str) -> Buildfile:
    """Parse buildfile text into a Buildfile (entries + parse findings)."""
    result = Buildfile(path=path, text=text)
    raw_lines = text.split("\n")
    # Phase 1: walk physical lines, honouring inline files. Continuation
    # joining only applies outside inline files, so it must happen after
    # inline-file detection — we do it line by line here.
    entries: list[Entry] = []
    sticky: dict[str, Attribute] = {}
    i = 0
    n = len(raw_lines)
    pending: list[str] = []  # continuation buffer (logical line parts)
    pending_start = 0

    def flush_logical(lineno: int, logical: str, next_index: int) -> int | None:
        return _parse_logical_line(
            result, entries, sticky, lineno, logical, raw_lines, next_index
        )

    while i < n:
        physical = raw_lines[i]
        lineno = i + 1
        i += 1
        if pending:
            # We are inside a continuation: append this physical line.
            line = pending.pop() + physical
            stripped = line.rstrip("\\")
            trailing = len(line) - len(stripped)
            if trailing % 2 == 1:
                pending.append(line[: len(line) - 1])
                continue
            consumed = flush_logical(pending_start, line, i)
            if consumed is not None:
                i = consumed
            continue
        stripped = physical.rstrip("\\")
        trailing = len(physical) - len(stripped)
        if trailing % 2 == 1:
            pending.append(physical[: len(physical) - 1])
            pending_start = lineno
            continue
        # A logical line may open an inline file; the entry parser consumes
        # the inline body from raw_lines and returns the new index.
        consumed = _parse_logical_line(
            result, entries, sticky, lineno, physical, raw_lines, i
        )
        if consumed is not None:
            i = consumed
    if pending:
        flush_logical(pending_start, pending.pop(), n)

    # Effective (sticky) attributes were applied incrementally.
    result.entries = entries
    return result


def _parse_logical_line(
    result: Buildfile,
    entries: list[Entry],
    sticky: dict[str, Attribute],
    lineno: int,
    logical: str,
    raw_lines: list[str] | None = None,
    next_index: int | None = None,
) -> int | None:
    """Parse one logical line. Returns the next raw-line index when an
    inline file body was consumed, else None."""
    code, glued_hash = _strip_comment(logical)
    if glued_hash:
        result.findings.append(
            Finding("W001", "warning", lineno,
                    "A '#' is glued to the preceding token.",
                    "QNX docs require a space before '#'; otherwise the "
                    "'#' is part of the token, not a comment.")
        )
    text = code.strip()
    if not text:
        return None

    attrs: list[Attribute] = []
    rest = text
    if text.startswith("["):
        close = _find_closing_bracket(text, 0)
        if close == -1:
            result.findings.append(
                Finding("E001", "error", lineno,
                        "Unterminated attribute bracket '['.",
                        "Close the bracket on the same line, e.g. [uid=0].")
            )
            return None
        group_attrs, group_findings = _split_bracket_tokens(text[1:close], lineno)
        attrs.extend(group_attrs)
        result.findings.extend(group_findings)
        rest = text[close + 1:].strip()
        if rest.startswith("["):
            # Second bracket group on the same line: docs say incorrect.
            close2 = _find_closing_bracket(rest, 0)
            if close2 == -1:
                result.findings.append(
                    Finding("E001", "error", lineno,
                            "Unterminated second attribute bracket.",
                            "Combine all attributes in ONE bracket pair.")
                )
                return None
            group2, findings2 = _split_bracket_tokens(rest[1:close2], lineno)
            attrs.extend(group2)
            result.findings.extend(findings2)
            result.findings.append(
                Finding("E002", "error", lineno,
                        "Attributes split across two bracket groups.",
                        "QNX docs: combine them in one pair, e.g. "
                        "[uid=5 gid=5], not [uid=5] [gid=5].")
            )
            rest = rest[close2 + 1:].strip()

    entry = Entry(lineno=lineno, raw=logical, attrs=attrs)
    if not rest:
        # Attribute-only line: sticky for subsequent entries.
        entry.sticky_only = True
        for attr in attrs:
            sticky[attr.name] = attr
        entry.effective_attrs = dict(sticky)
        entries.append(entry)
        return None

    entry.effective_attrs = dict(sticky)
    for attr in attrs:
        entry.effective_attrs[attr.name] = attr

    target, host, is_inline = _split_file_spec(rest)
    entry.target = target
    if is_inline:
        # Inline file: contents run until a line that is exactly "}".
        # Content on the same line as "{" is not allowed.
        if host is not None and host != "{":
            result.findings.append(
                Finding("W002", "warning", lineno,
                        "Content on the same line as the opening '{' of "
                        "an inline file.",
                        "QNX docs: inline contents may not be on the same "
                        "line as the opening or closing brace.")
            )
        entry.inline = []
        if raw_lines is None or next_index is None:
            result.findings.append(
                Finding("E001", "error", lineno,
                        "Inline file opened but no body available.",
                        "Put the contents on following lines, ending with "
                        "a line containing only '}'.")
            )
            entries.append(entry)
            return None
        j = next_index
        closed = False
        while j < len(raw_lines):
            body_line = raw_lines[j]
            body_lineno = j + 1
            j += 1
            if body_line.strip() == "}" and not body_line.lstrip().startswith("\\"):
                closed = True
                break
            entry.inline.append(InlineLine(body_lineno, body_line))
        if not closed:
            result.findings.append(
                Finding("E001", "error", lineno,
                        f"Unterminated inline file '{target}': no closing "
                        f"'}}' found.",
                        "End the inline file with a line containing only "
                        "'}'. Remember: '\\}' inside is content, not a "
                        "close.")
            )
        entries.append(entry)
        return j

    entry.host = host if host is not None else target
    entries.append(entry)
    return None
