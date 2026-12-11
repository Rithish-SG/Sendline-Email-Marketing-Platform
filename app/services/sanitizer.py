import html
import re
from html.parser import HTMLParser

import bleach
from email_validator import EmailNotValidError, validate_email

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")

_DANGEROUS_BLOCK_RE = re.compile(
    r"<\s*(script|style|iframe|object|embed|svg|math|noscript)\b[^>]*>.*?<\s*/\s*\1\s*>",
    re.IGNORECASE | re.DOTALL,
)
_TEMPLATE_TOKEN_RE = re.compile(r"\{\{\s*([a-zA-Z0-9_]+)\s*\}\}")

ALLOWED_TEMPLATE_TOKENS = frozenset(
    {
        "first_name",
        "last_name",
        "full_name",
        "email",
        "company",
        "unsubscribe_url",
        "sender_name",
        "company_name",
        "physical_address",
    }
)

_ALLOWED_EMAIL_TAGS = [
    "a",
    "p",
    "br",
    "strong",
    "b",
    "em",
    "i",
    "u",
    "ul",
    "ol",
    "li",
    "h1",
    "h2",
    "h3",
    "h4",
    "blockquote",
    "hr",
    "table",
    "thead",
    "tbody",
    "tr",
    "td",
    "th",
    "div",
    "span",
    "img",
    "pre",
    "code",
]

_ALLOWED_EMAIL_ATTRIBUTES = {
    "*": ["style"],
    "a": ["href", "title", "target", "style"],
    "img": ["src", "alt", "width", "height", "style"],
    "table": ["width", "cellpadding", "cellspacing", "border", "role", "style"],
    "td": ["align", "valign", "width", "colspan", "style"],
    "th": ["align", "valign", "width", "colspan", "style"],
}

_ALLOWED_CSS_PROPERTIES = frozenset(
    {
        "color",
        "background",
        "background-color",
        "font-family",
        "font-size",
        "font-weight",
        "font-style",
        "line-height",
        "letter-spacing",
        "text-align",
        "text-decoration",
        "padding",
        "padding-top",
        "padding-right",
        "padding-bottom",
        "padding-left",
        "margin",
        "margin-top",
        "margin-right",
        "margin-bottom",
        "margin-left",
        "border",
        "border-top",
        "border-right",
        "border-bottom",
        "border-left",
        "border-color",
        "border-radius",
        "width",
        "max-width",
        "min-width",
        "display",
        "vertical-align",
        "border-collapse",
    }
)

_UNSAFE_CSS_VALUE_RE = re.compile(
    r"(url\s*\(|expression\s*\(|javascript:|vbscript:|data:|@import|behavior\s*:|-moz-binding|<|>)",
    re.IGNORECASE,
)


class SafeEmailCSSSanitizer:
    """Allowlist inline CSS sanitizer compatible with bleach.Cleaner."""

    def sanitize_css(self, style: str) -> str:
        if not style:
            return ""
        safe_rules: list[str] = []
        for declaration in style.split(";"):
            if ":" not in declaration:
                continue
            prop, val = declaration.split(":", 1)
            prop_clean = prop.strip().lower()
            val_clean = val.strip()
            if prop_clean not in _ALLOWED_CSS_PROPERTIES:
                continue
            if not val_clean or _UNSAFE_CSS_VALUE_RE.search(val_clean):
                continue
            safe_rules.append(f"{prop_clean}: {val_clean}")
        return "; ".join(safe_rules)


_EMAIL_CLEANER = bleach.Cleaner(
    tags=_ALLOWED_EMAIL_TAGS,
    attributes=_ALLOWED_EMAIL_ATTRIBUTES,
    protocols=["http", "https", "mailto"],
    strip=True,
    strip_comments=True,
    css_sanitizer=SafeEmailCSSSanitizer(),
)


def normalize_email(raw_email: str | None) -> str:
    """Trim whitespace and lowercase email consistently."""
    return (raw_email or "").strip().lower()


def validate_email_address(raw_email: str | None) -> str:
    """Validate syntax and return normalized email; raises ValueError on invalid address."""
    candidate = normalize_email(raw_email)
    if not candidate:
        raise ValueError("Email address is required.")
    try:
        result = validate_email(candidate, check_deliverability=False)
    except EmailNotValidError as exc:
        raise ValueError(str(exc)) from exc
    return result.normalized.lower()


def neutralize_csv_cell(value: object) -> str:
    """Prevent CSV/spreadsheet formula injection by prefixing risky leading characters."""
    if value is None:
        return ""
    text = str(value)
    if not text:
        return ""
    stripped = text.lstrip(" ")
    if text[0] in _FORMULA_PREFIXES or (stripped and stripped[0] in _FORMULA_PREFIXES):
        return f"'{text}"
    return text


def sanitize_email_html(raw_html: str | None) -> str:
    """Strip unsafe script/style/embed payloads and sanitize HTML to safe email tags."""
    if not raw_html:
        return ""
    stripped = _DANGEROUS_BLOCK_RE.sub("", raw_html)
    return _EMAIL_CLEANER.clean(stripped).strip()


class _PlainTextExtractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._link_href: str | None = None
        self._link_text: list[str] = []

    def handle_starttag(self, tag: str, attrs):
        tag_l = tag.lower()
        attr_dict = dict(attrs)
        if tag_l in {"p", "div", "h1", "h2", "h3", "h4", "blockquote", "tr"}:
            self.parts.append("\n")
        elif tag_l == "br":
            self.parts.append("\n")
        elif tag_l == "hr":
            self.parts.append("\n---\n")
        elif tag_l == "li":
            self.parts.append("\n- ")
        elif tag_l == "a":
            self._link_href = attr_dict.get("href")
            self._link_text = []

    def handle_endtag(self, tag: str):
        tag_l = tag.lower()
        if tag_l == "a":
            label = "".join(self._link_text).strip()
            href = (self._link_href or "").strip()
            if label and href and href not in label:
                self.parts.append(f"{label} ({href})")
            elif label:
                self.parts.append(label)
            elif href:
                self.parts.append(href)
            self._link_href = None
            self._link_text = []
        elif tag_l in {"p", "div", "h1", "h2", "h3", "h4", "blockquote", "ul", "ol", "table"}:
            self.parts.append("\n")

    def handle_data(self, data: str):
        cleaned = re.sub(r"[ \t\r\n]+", " ", data)
        if self._link_href is not None:
            self._link_text.append(cleaned)
        else:
            self.parts.append(cleaned)


def html_to_plain_text(html_body: str | None) -> str:
    """Convert HTML email body into clean readable plain text."""
    if not html_body:
        return ""
    parser = _PlainTextExtractor()
    parser.feed(html_body)
    parser.close()
    raw_text = "".join(parser.parts)
    lines = [line.strip() for line in raw_text.splitlines()]
    collapsed: list[str] = []
    blank_streak = 0
    for line in lines:
        if not line:
            blank_streak += 1
            if blank_streak <= 1 and collapsed:
                collapsed.append("")
        else:
            blank_streak = 0
            collapsed.append(line)
    return "\n".join(collapsed).strip()


def render_safe_placeholders(
    template_text: str | None,
    context: dict[str, str],
    *,
    escape_html: bool = True,
) -> str:
    """Replace allowlisted {{token}} variables without evaluating template expressions."""
    if not template_text:
        return ""

    def _replace(match: re.Match[str]) -> str:
        key = match.group(1)
        if key not in ALLOWED_TEMPLATE_TOKENS:
            return match.group(0)
        value = str(context.get(key, ""))
        return html.escape(value, quote=True) if escape_html else value

    return _TEMPLATE_TOKEN_RE.sub(_replace, template_text)


def build_sample_preview_context(user_settings=None, user=None) -> dict[str, str]:
    """Return consistent sample recipient variables for template previews."""
    sender_name = (
        user_settings.sender_name
        if user_settings and user_settings.sender_name
        else (user.display_name if user else "Sendline Workspace")
    )
    company_name = (
        user_settings.company_name
        if user_settings and user_settings.company_name
        else "Sendline Demo Workspace"
    )
    physical_address = (
        user_settings.physical_address
        if user_settings and user_settings.physical_address
        else "100 Market Street, Suite 400 (Configure address in Settings)"
    )
    return {
        "first_name": "Alex",
        "last_name": "Rivera",
        "full_name": "Alex Rivera",
        "email": "alex.rivera@example.com",
        "company": "Northwind Labs",
        "unsubscribe_url": "#unsubscribe-preview",
        "sender_name": sender_name,
        "company_name": company_name,
        "physical_address": physical_address,
    }
