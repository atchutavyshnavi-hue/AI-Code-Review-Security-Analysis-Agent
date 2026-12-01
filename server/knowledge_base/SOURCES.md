# Knowledge base sources

The knowledge base contains 36 documents from the OWASP Foundation, copied as markdown on 12 November 2026.

## OWASP Cheat Sheet Series (26 documents)

Source: https://github.com/OWASP/CheatSheetSeries (folder `cheatsheets/`)
Website: https://cheatsheetseries.owasp.org/
License: Creative Commons Attribution-ShareAlike 4.0 (CC BY-SA 4.0)

| Cheat sheet | OWASP Top 10:2025 category |
| --- | --- |
| SQL Injection Prevention | A05 Injection |
| Query Parameterization | A05 Injection |
| Injection Prevention | A05 Injection |
| OS Command Injection Defense | A05 Injection |
| Cross Site Scripting Prevention | A05 Injection |
| DOM based XSS Prevention | A05 Injection |
| Input Validation | A05 Injection |
| Cross-Site Request Forgery Prevention | A01 Broken Access Control |
| Authorization | A01 Broken Access Control |
| Insecure Direct Object Reference Prevention | A01 Broken Access Control |
| Mass Assignment | A01 Broken Access Control |
| Server Side Request Forgery Prevention | A01 Broken Access Control |
| Secrets Management | A04 Cryptographic Failures |
| Cryptographic Storage | A04 Cryptographic Failures |
| Password Storage | A07 Authentication Failures |
| Authentication | A07 Authentication Failures |
| Session Management | A07 Authentication Failures |
| Error Handling | A10 Mishandling of Exceptional Conditions |
| Logging | A09 Security Logging and Alerting Failures |
| Deserialization | A08 Software or Data Integrity Failures |
| Vulnerable Dependency Management | A03 Software Supply Chain Failures |
| XML External Entity Prevention | A02 Security Misconfiguration |
| File Upload | A06 Insecure Design |
| Java Security | General |
| Django Security | General |
| Secure Code Review | General |

The Access Control and Injection Prevention in Java cheat sheets were left out: both are now only redirects to other cheat sheets.

## OWASP Top 10:2025 (10 documents)

Source: https://github.com/OWASP/Top10 (folder `2025/docs/en/`)
Website: https://owasp.org/Top10/2025/
License: Creative Commons Attribution 3.0 Unported (CC BY 3.0)

All ten category pages, A01 Broken Access Control to A10 Mishandling of Exceptional Conditions.

## Adding documents

Put a markdown file in `cheatsheets/` (and add its category to `CHEATSHEET_CATEGORY` in `app/rag/loader.py`), then rebuild the index:

```bash
python -m app.rag.ingest
```
