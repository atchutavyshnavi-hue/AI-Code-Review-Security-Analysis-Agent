"""Load and clean the knowledge base documents (OWASP markdown files)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

# OWASP Top 10:2025 category each cheat sheet mainly supports.
# Used as chunk metadata so agents can filter by category.
CHEATSHEET_CATEGORY = {
    "SQL_Injection_Prevention": "A05:2025 Injection",
    "Query_Parameterization": "A05:2025 Injection",
    "Injection_Prevention": "A05:2025 Injection",
    "OS_Command_Injection_Defense": "A05:2025 Injection",
    "Cross_Site_Scripting_Prevention": "A05:2025 Injection",
    "DOM_based_XSS_Prevention": "A05:2025 Injection",
    "Input_Validation": "A05:2025 Injection",
    "Cross-Site_Request_Forgery_Prevention": "A01:2025 Broken Access Control",
    "Authorization": "A01:2025 Broken Access Control",
    "Insecure_Direct_Object_Reference_Prevention": "A01:2025 Broken Access Control",
    "Mass_Assignment": "A01:2025 Broken Access Control",
    "Server_Side_Request_Forgery_Prevention": "A01:2025 Broken Access Control",
    "Secrets_Management": "A04:2025 Cryptographic Failures",
    "Cryptographic_Storage": "A04:2025 Cryptographic Failures",
    "Password_Storage": "A07:2025 Authentication Failures",
    "Authentication": "A07:2025 Authentication Failures",
    "Session_Management": "A07:2025 Authentication Failures",
    "Error_Handling": "A10:2025 Mishandling of Exceptional Conditions",
    "Logging": "A09:2025 Security Logging and Alerting Failures",
    "Deserialization": "A08:2025 Software or Data Integrity Failures",
    "Vulnerable_Dependency_Management": "A03:2025 Software Supply Chain Failures",
    "XML_External_Entity_Prevention": "A02:2025 Security Misconfiguration",
    "File_Upload": "A06:2025 Insecure Design",
    "Java_Security": "General",
    "Django_Security": "General",
    "Secure_Code_Review": "General",
}

# Sections that are tables of statistics or link lists, not guidance.
_SKIP_SECTIONS = {"score table", "references", "related articles", "authors", "authors and primary editors"}


@dataclass
class Document:
    doc_id: str
    title: str
    text: str
    url: str
    category: str
    collection: str  # "cheatsheet" or "top10"
    metadata: dict = field(default_factory=dict)


def load_documents(kb_dir: str | Path) -> list[Document]:
    """Load every markdown file under kb_dir/cheatsheets and kb_dir/top10_2025."""
    kb_dir = Path(kb_dir)
    docs: list[Document] = []

    for path in sorted((kb_dir / "cheatsheets").glob("*.md")):
        name = path.stem.removesuffix("_Cheat_Sheet")
        docs.append(
            Document(
                doc_id=f"cs-{name.lower()}",
                title=_title(path) or name.replace("_", " ") + " Cheat Sheet",
                text=clean_markdown(path.read_text(encoding="utf-8")),
                url=f"https://cheatsheetseries.owasp.org/cheatsheets/{path.stem}.html",
                category=CHEATSHEET_CATEGORY.get(name, "General"),
                collection="cheatsheet",
            )
        )

    for path in sorted((kb_dir / "top10_2025").glob("*.md")):
        code = path.stem.split("_", 1)[0]  # e.g. "A05"
        title = _title(path) or path.stem.replace("_", " ")
        docs.append(
            Document(
                doc_id=f"top10-{code.lower()}",
                title=f"OWASP Top 10 {title}",
                text=clean_markdown(path.read_text(encoding="utf-8")),
                url=f"https://owasp.org/Top10/2025/{path.stem}/",
                category=title,
                collection="top10",
            )
        )
    return docs


def _title(path: Path) -> str | None:
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("# "):
            return clean_inline(line[2:]).strip()
    return None


def clean_inline(text: str) -> str:
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)(\{[^}]*\})?", "", text)  # images (+ mkdocs attrs)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)          # links -> link text
    return text.replace("\\#", "#")


def clean_markdown(md: str) -> str:
    """Remove images, link targets, HTML and statistics sections; keep text and code."""
    md = md.replace("\r\n", "\n")
    out: list[str] = []
    skipping = False
    in_code = False
    for line in md.split("\n"):
        if line.strip().startswith("```"):
            in_code = not in_code
            if not skipping:
                out.append(line)
            continue
        if not in_code:
            heading = re.match(r"^(#{1,6})\s+(.*)", line)
            if heading:
                name = clean_inline(heading.group(2)).strip().rstrip(".").lower()
                skipping = name in _SKIP_SECTIONS
                if skipping:
                    continue
                line = heading.group(1) + " " + clean_inline(heading.group(2)).strip().rstrip(".")
            else:
                line = clean_inline(line)
                line = re.sub(r"<[^>]+>", " ", line)  # HTML tags (Top 10 pages use HTML tables)
                line = re.sub(r"[ \t]{2,}", " ", line).rstrip()
        if not skipping:
            out.append(line)
    text = "\n".join(out)
    return re.sub(r"\n{3,}", "\n\n", text).strip()
