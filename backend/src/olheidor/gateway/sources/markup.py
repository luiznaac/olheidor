"""Plain-HTML listing page parsing shared by the apartment portal adapters."""

from __future__ import annotations

import dataclasses
import decimal
import html.parser
import re
import unicodedata
import urllib.parse
from collections.abc import Iterator

type NodeChild = Node | str

_VOID_TAGS = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)
_STRUCK_TAGS = frozenset({"del", "s", "strike"})
_STRUCK_CLASS_HINTS = ("old", "strike", "riscado")
_TOTAL_CLASS_HINTS = ("total", "result", "count")
_TITLE_TAGS = frozenset({"h1", "h2", "h3", "h4", "h5", "h6"})
_DETAIL_PATTERN = re.compile(r"/(?:imovel|imóvel|apartamento|anuncio|anúncio|listing|property)/", re.IGNORECASE)
_MONEY_PATTERN = re.compile(r"R\$\s*(\d[\d.,]*\d|\d)")
_AREA_PATTERN = re.compile(r"(?<![\d.,])(\d[\d.,]*\d|\d)\s*m(?:²|2)(?!\d)", re.IGNORECASE)
_ROOMS_PATTERN = re.compile(r"(?<!\d)(\d{1,2})\s*(?:quartos?|dormit[óo]rios?|qto?s?)\b", re.IGNORECASE)
_REF_PATTERN = re.compile(r"\bref(?:er[eê]ncia)?\.?\s*:?\s*([A-Za-z0-9.-]+)", re.IGNORECASE)
_TOTAL_WORDS = r"im[óo]ve(?:l|is)|apartamentos?|resultados?|an[úu]ncios?"
_TOTAL_PATTERN = re.compile(rf"(\d[\d.,]*)\s+(?:{_TOTAL_WORDS})", re.IGNORECASE)
_ZERO_TOTAL_PATTERN = re.compile(
    rf"(?:\b(?:nenhum|nenhuma|zero)\b|\bsem resultados?\b|\b0\s+(?:{_TOTAL_WORDS})\b)",
    re.IGNORECASE,
)
_THOUSANDS_PATTERN = re.compile(r"\d{1,3}(?:[.,]\d{3})+")
_PURE_NUMBER_PATTERN = re.compile(r"\d[\d.,]*")
_NEIGHBOURHOOD_HEADING_PATTERN = re.compile(r"\bem\s+([^\d,|\u2014\u2013-]+?)(?:\s*[-,|]|$)", re.IGNORECASE)
_DETAIL_ATTRS = ("data-ref", "data-id", "data-listing-id", "data-codigo")
_CENT = decimal.Decimal("0.01")


@dataclasses.dataclass(eq=False, slots=True)
class Node:
    tag: str
    attrs: dict[str, str]
    parent: Node | None = None
    children: list[NodeChild] = dataclasses.field(default_factory=list)

    def classes(self) -> frozenset[str]:
        return frozenset(self.attrs.get("class", "").casefold().split())

    def iter(self) -> Iterator[Node]:
        yield self
        for child in self.children:
            if isinstance(child, Node):
                yield from child.iter()


class _TreeBuilder(html.parser.HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = Node(tag="document", attrs={}, parent=None)
        self._stack = [self.root]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        name = tag.casefold()
        node = Node(
            tag=name,
            attrs={key.casefold(): value or "" for key, value in attrs},
            parent=self._stack[-1],
        )
        self._stack[-1].children.append(node)
        if name not in _VOID_TAGS:
            self._stack.append(node)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        name = tag.casefold()
        node = Node(
            tag=name,
            attrs={key.casefold(): value or "" for key, value in attrs},
            parent=self._stack[-1],
        )
        self._stack[-1].children.append(node)

    def handle_endtag(self, tag: str) -> None:
        name = tag.casefold()
        for index in range(len(self._stack) - 1, 0, -1):
            if self._stack[index].tag == name:
                del self._stack[index:]
                return

    def handle_data(self, data: str) -> None:
        if data:
            self._stack[-1].children.append(data)


def parse_document(document_markup: str) -> Node:
    """Parse an HTML string into a tolerant node tree."""
    builder = _TreeBuilder()
    builder.feed(document_markup)
    builder.close()
    return builder.root


def normalized_text(node: Node) -> str:
    """Return the node's normalized full text."""
    return _normalized(_chunks(node, skip_struck=False))


def text_without_struck(node: Node) -> str:
    """Return normalized text with struck-through old prices removed."""
    return _normalized(_chunks(node, skip_struck=True))


def _chunks(node: Node, *, skip_struck: bool) -> list[str]:
    chunks: list[str] = []
    _collect_chunks(node, chunks, skip_struck=skip_struck)
    return chunks


def _collect_chunks(node: Node, chunks: list[str], *, skip_struck: bool) -> None:
    if skip_struck and _is_struck(node):
        return
    for child in node.children:
        if isinstance(child, str):
            chunks.append(child)
        else:
            _collect_chunks(child, chunks, skip_struck=skip_struck)


def _is_struck(node: Node) -> bool:
    if node.tag in _STRUCK_TAGS:
        return True
    return _has_class_hint(node, _STRUCK_CLASS_HINTS)


def _has_class_hint(node: Node, hints: tuple[str, ...]) -> bool:
    for class_name in node.classes():
        for hint in hints:
            if hint in class_name:
                return True
    return False


def _normalized(chunks: list[str]) -> str:
    return " ".join(" ".join(chunks).split())


def declared_total(root: Node) -> int | None:
    """Return the listing total the page declares in its heading or count summary."""
    for candidate in root.iter():
        if candidate.tag in {"h1", "h2"}:
            total = parse_total_text(normalized_text(candidate))
            if total is not None:
                return total
    for candidate in root.iter():
        if _has_class_hint(candidate, _TOTAL_CLASS_HINTS):
            total = parse_total_text(normalized_text(candidate))
            if total is not None:
                return total
    return None


def neighbourhood_from_heading(root: Node) -> str | None:
    """Return the neighbourhood named after 'em' in the result page's heading."""
    for candidate in root.iter():
        if candidate.tag not in {"h1", "h2"}:
            continue
        match = _NEIGHBOURHOOD_HEADING_PATTERN.search(normalized_text(candidate))
        if match is not None:
            value = match.group(1).strip(" .-")
            if value:
                return value
    return None


def parse_total_text(value: str) -> int | None:
    """Parse a Brazilian integer total from a heading phrase, including zero phrasing."""
    normalized = " ".join(value.split())
    if _ZERO_TOTAL_PATTERN.search(normalized):
        return 0
    match = _TOTAL_PATTERN.search(normalized)
    if match is not None:
        return _parse_integer_token(match.group(1))
    if _PURE_NUMBER_PATTERN.fullmatch(normalized):
        return _parse_integer_token(normalized)
    return None


def _parse_integer_token(token: str) -> int:
    cleaned = token.rstrip(".,")
    if _THOUSANDS_PATTERN.fullmatch(cleaned):
        return int(re.sub(r"\D", "", cleaned))
    digits = re.sub(r"\D", "", cleaned)
    return int(digits) if digits else 0


def parse_money(value: str) -> decimal.Decimal | None:
    """Parse the first real amount in the text, accepting Brazilian and dot-decimal formats."""
    match = _MONEY_PATTERN.search(value)
    if match is None:
        return None
    amount = _parse_amount(match.group(1))
    return None if amount is None else amount.quantize(_CENT)


def parse_area(value: str) -> decimal.Decimal | None:
    """Parse the private area in square metres, preferring a value labelled private."""
    matches = list(_AREA_PATTERN.finditer(value))
    if not matches:
        return None
    private = re.search(r"privativ", value, re.IGNORECASE)
    if private is not None:
        for match in matches:
            if abs(match.start() - private.start()) <= 40:
                amount = _parse_amount(match.group(1))
                if amount is not None:
                    return amount.quantize(_CENT)
    for match in matches:
        amount = _parse_amount(match.group(1))
        if amount is not None:
            return amount.quantize(_CENT)
    return None


def parse_rooms(value: str) -> int | None:
    """Parse the room count in the text, or None when the card omits it."""
    match = _ROOMS_PATTERN.search(value)
    return int(match.group(1)) if match is not None else None


def _parse_amount(token: str) -> decimal.Decimal | None:
    value = token.strip()
    try:
        if "," in value and "." in value:
            if value.rfind(",") > value.rfind("."):
                return decimal.Decimal(value.replace(".", "").replace(",", "."))
            return decimal.Decimal(value.replace(",", ""))
        if "," in value:
            return decimal.Decimal(value.replace(",", "."))
        parts = value.split(".")
        if len(parts) > 1 and 1 <= len(parts[0]) <= 3 and all(len(part) == 3 for part in parts[1:]):
            return decimal.Decimal("".join(parts))
        return decimal.Decimal(value)
    except decimal.InvalidOperation:
        return None


def slugify(value: str) -> str:
    """Return the lowercase ASCII URL slug for a neighbourhood name."""
    ascii_value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    lowered = ascii_value.casefold()
    return "-".join(part for part in re.split(r"[^a-z0-9]+", lowered) if part)


def normalized_path(url: str) -> str:
    """Return a URL's path without a trailing slash (except the root)."""
    path = urllib.parse.urlsplit(url).path or "/"
    if len(path) > 1:
        return path.rstrip("/") or "/"
    return path


def listing_id_from_url(url: str) -> str:
    """Derive a listing id from the detail URL's trailing numeric segment, or its path."""
    path = normalized_path(url)
    match = re.search(r"-(\d+)$", path)
    if match is not None:
        return match.group(1)
    segment = path.rsplit("/", 1)[-1]
    return segment or path


def is_development_floor_price(value: str) -> bool:
    """Return True when the card text advertises a development's 'A partir de' floor price."""
    return re.search(r"\ba\s+partir\s+de\b", value, re.IGNORECASE) is not None


@dataclasses.dataclass(frozen=True, slots=True)
class ListingCard:
    key: str
    url: str
    title: str
    full_text: str
    current_text: str


def listing_cards(root: Node, base_url: str) -> tuple[ListingCard, ...]:
    """Extract the listing cards anchored to detail pages from one result page."""
    cards: list[ListingCard] = []
    seen_keys: set[str] = set()
    seen_nodes: set[int] = set()
    for anchor in root.iter():
        if anchor.tag != "a":
            continue
        href = anchor.attrs.get("href", "").strip()
        if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
            continue
        if _DETAIL_PATTERN.search(urllib.parse.urlsplit(href).path) is None:
            continue
        card_node = _card_container(anchor)
        if card_node is None or id(card_node) in seen_nodes:
            continue
        seen_nodes.add(id(card_node))
        url = urllib.parse.urljoin(base_url, href)
        card_text = normalized_text(card_node)
        key = _listing_key(card_node, url, card_text)
        if key in seen_keys:
            continue
        seen_keys.add(key)
        cards.append(
            ListingCard(
                key=key,
                url=url,
                title=_card_title(card_node, anchor),
                full_text=card_text,
                current_text=text_without_struck(card_node),
            )
        )
    return tuple(cards)


def _card_container(anchor: Node) -> Node | None:
    candidate: Node | None = anchor
    while candidate is not None and candidate.tag not in {"body", "html", "document"}:
        detail_hrefs = _detail_hrefs(candidate)
        if len(detail_hrefs) > 1:
            return None
        if "R$" in text_without_struck(candidate):
            return candidate
        candidate = candidate.parent
    return None


def _detail_hrefs(node: Node) -> set[str]:
    hrefs: set[str] = set()
    for candidate in node.iter():
        if candidate.tag != "a":
            continue
        href = candidate.attrs.get("href", "").strip()
        if href and _DETAIL_PATTERN.search(urllib.parse.urlsplit(href).path) is not None:
            hrefs.add(href)
    return hrefs


def _listing_key(card: Node, url: str, card_text: str) -> str:
    for candidate in card.iter():
        for attr in _DETAIL_ATTRS:
            value = candidate.attrs.get(attr, "").strip()
            if value:
                return value
    match = _REF_PATTERN.search(card_text)
    if match is not None:
        return match.group(1).strip(".,")
    return listing_id_from_url(url)


def _card_title(card: Node, anchor: Node) -> str:
    for candidate in card.iter():
        if candidate.tag in _TITLE_TAGS:
            heading = normalized_text(candidate)
            if heading:
                return heading
    link_text = normalized_text(anchor)
    if link_text:
        return link_text
    return " ".join(normalized_text(card).split())[:160]
