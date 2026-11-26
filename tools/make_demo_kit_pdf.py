#!/usr/bin/env python3
"""Render docs/DEMO-KIT.md to docs/PathGuide-Demo-Kit.pdf using headless Edge or Chrome (stdlib only)."""

import html
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SRC_MD = REPO / "docs" / "DEMO-KIT.md"
OUT_PDF = REPO / "docs" / "PathGuide-Demo-Kit.pdf"

BROWSER_CANDIDATES = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
]


def find_browser():
    for cand in BROWSER_CANDIDATES:
        if Path(cand).is_file():
            return cand
    for name in ("msedge", "chrome", "chromium", "google-chrome"):
        found = shutil.which(name)
        if found:
            return found
    return None


def strip_frontmatter(text):
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) == 3:
            return parts[2].lstrip("\r\n")
    return text


def format_inline(text):
    # Preserve inline code spans first
    code_tokens = []

    def stash_code(m):
        code_tokens.append(f"<code>{html.escape(m.group(1))}</code>")
        return f"\x00CODE{len(code_tokens) - 1}\x00"

    s = re.sub(r"`([^`]+)`", stash_code, text)
    s = html.escape(s)
    # Obsidian wikilinks: [[Target|Label]] or [[Target]]
    s = re.sub(r"\[\[([^|\]]+)\|([^\]]+)\]\]", lambda m: f"<strong>{m.group(2)}</strong>", s)
    s = re.sub(r"\[\[([^\]]+)\]\]", lambda m: f"<strong>{m.group(1)}</strong>", s)
    # Standard markdown links [label](url)
    s = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r'<a href="\2">\1</a>', s)
    # Bold & italic
    s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", s)
    for i, tok in enumerate(code_tokens):
        s = s.replace(f"\x00CODE{i}\x00", tok)
    return s


def md_to_html(md_text):
    lines = strip_frontmatter(md_text).splitlines()
    out = []
    i = 0
    n = len(lines)

    def flush_para(buf):
        if buf:
            out.append(f"<p>{format_inline(' '.join(buf))}</p>")
            buf.clear()

    para = []
    while i < n:
        line = lines[i]
        stripped = line.strip()

        # Fenced code block
        if stripped.startswith("```"):
            flush_para(para)
            code_lines = []
            i += 1
            while i < n and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            i += 1
            out.append(f"<pre><code>{html.escape(chr(10).join(code_lines))}</code></pre>")
            continue

        # Blank line
        if not stripped:
            flush_para(para)
            i += 1
            continue

        # Headings
        m = re.match(r"^(#{1,4})\s+(.*)$", stripped)
        if m:
            flush_para(para)
            lvl = len(m.group(1))
            out.append(f"<h{lvl}>{format_inline(m.group(2))}</h{lvl}>")
            i += 1
            continue

        # Markdown table
        if "|" in stripped and i + 1 < n and re.match(r"^\|?[\s:-]+\|[\s|:-]*$", lines[i + 1].strip()):
            flush_para(para)
            headers = [c.strip() for c in stripped.strip("|").split("|")]
            i += 2
            rows = []
            while i < n and lines[i].strip() and "|" in lines[i]:
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            th = "".join(f"<th>{format_inline(h)}</th>" for h in headers)
            body_rows = []
            for r in rows:
                tds = "".join(f"<td>{format_inline(c)}</td>" for c in r)
                body_rows.append(f"<tr>{tds}</tr>")
            out.append(f"<table><thead><tr>{th}</tr></thead><tbody>{''.join(body_rows)}</tbody></table>")
            continue

        # Ordered or unordered list (supports nested indented sub-items and standalone command lines)
        if re.match(r"^(\d+\.\s+|[-*]\s+)", stripped):
            flush_para(para)
            ordered = bool(re.match(r"^\d+\.\s+", stripped))
            tag = "ol" if ordered else "ul"
            items = []
            while i < n:
                cur = lines[i]
                cur_s = cur.strip()
                if not cur_s:
                    # Look ahead: continue ordered/unordered list if next non-blank line continues same list
                    j = i + 1
                    while j < n and not lines[j].strip():
                        j += 1
                    if j < n and (
                        (ordered and re.match(r"^\d+\.\s+", lines[j].strip()))
                        or (not ordered and re.match(r"^[-*]\s+", lines[j].strip()) and not lines[j].startswith("    "))
                        or lines[j].startswith("    ")
                    ):
                        i += 1
                        continue
                    break
                if ordered and re.match(r"^\d+\.\s+", cur_s) and not cur.startswith("    "):
                    items.append([re.sub(r"^\d+\.\s+", "", cur_s)])
                    i += 1
                elif not ordered and re.match(r"^[-*]\s+", cur_s) and not cur.startswith("    "):
                    items.append([re.sub(r"^[-*]\s+", "", cur_s)])
                    i += 1
                elif cur.startswith("    ") and items:
                    items[-1].append(cur[4:])
                    i += 1
                else:
                    break

            lis = []
            for item_lines in items:
                head = format_inline(item_lines[0])
                rest = item_lines[1:]
                sub_html = []
                sub_bullets = []

                def flush_sub():
                    if sub_bullets:
                        sub_html.append("<ul>" + "".join(f"<li>{format_inline(b)}</li>" for b in sub_bullets) + "</ul>")
                        sub_bullets.clear()

                for rl in rest:
                    rs = rl.strip()
                    if not rs:
                        continue
                    if re.match(r"^[-*]\s+", rs):
                        sub_bullets.append(re.sub(r"^[-*]\s+", "", rs))
                    elif rs.startswith("`") and rs.endswith("`") and rs.count("`") == 2:
                        flush_sub()
                        sub_html.append(f'<pre class="cmd"><code>{html.escape(rs[1:-1])}</code></pre>')
                    else:
                        flush_sub()
                        sub_html.append(f'<p class="sub">{format_inline(rs)}</p>')
                flush_sub()
                lis.append(f"<li>{head}{''.join(sub_html)}</li>")
            out.append(f"<{tag}>{''.join(lis)}</{tag}>")
            continue

        para.append(stripped)
        i += 1

    flush_para(para)
    return "\n".join(out)


CSS = """
@page { size: A4; margin: 16mm 15mm 16mm 15mm; }
body {
  font-family: "Segoe UI", -apple-system, BlinkMacSystemFont, Roboto, Arial, sans-serif;
  font-size: 9.8pt;
  line-height: 1.48;
  color: #1c2430;
  margin: 0;
}
h1 {
  font-size: 20pt;
  color: #0f3d75;
  border-bottom: 2px solid #0f3d75;
  padding-bottom: 6px;
  margin: 0 0 10px 0;
}
h2 {
  font-size: 13pt;
  color: #0f3d75;
  margin: 18px 0 8px 0;
  padding-bottom: 3px;
  border-bottom: 1px solid #d5dfec;
  page-break-after: avoid;
}
h3 {
  font-size: 10.8pt;
  color: #1f4e8c;
  margin: 12px 0 6px 0;
  page-break-after: avoid;
}
p { margin: 0 0 7px 0; }
p.sub { margin: 5px 0 4px 0; }
ul, ol { margin: 4px 0 10px 0; padding-left: 20px; }
li { margin: 4px 0; }
li > ul { margin: 4px 0 4px 0; }
code {
  font-family: "Cascadia Code", Consolas, "Courier New", monospace;
  font-size: 8.8pt;
  background: #f1f5f9;
  color: #0f172a;
  padding: 1px 4px;
  border-radius: 3px;
}
pre {
  background: #f4f7fb;
  border: 1px solid #d7e2f0;
  border-left: 3px solid #1d63b8;
  border-radius: 4px;
  padding: 7px 10px;
  margin: 6px 0 8px 0;
  overflow-x: auto;
  white-space: pre-wrap;
  word-break: break-word;
  page-break-inside: avoid;
}
pre.cmd {
  background: #eef4fc;
  padding: 5px 9px;
  margin: 5px 0 6px 0;
}
pre code {
  background: transparent;
  padding: 0;
  font-size: 8.6pt;
}
table {
  width: 100%;
  border-collapse: collapse;
  margin: 8px 0 12px 0;
  font-size: 8.9pt;
  page-break-inside: auto;
}
tr { page-break-inside: avoid; }
th, td {
  border: 1px solid #cfd9e6;
  padding: 5px 7px;
  text-align: left;
  vertical-align: top;
}
th {
  background: #edf3fa;
  color: #0f3d75;
  font-weight: 600;
}
a { color: #1d63b8; text-decoration: none; }
"""


def main():
    browser = find_browser()
    if not browser:
        sys.exit("Microsoft Edge or Google Chrome is required to export docs/PathGuide-Demo-Kit.pdf")
    body = md_to_html(SRC_MD.read_text(encoding="utf-8"))
    doc = (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<title>PathGuide Demo Kit</title>"
        f"<style>{CSS}</style></head><body>{body}</body></html>"
    )
    with tempfile.TemporaryDirectory() as tmp:
        html_path = Path(tmp) / "demo-kit.html"
        profile_dir = Path(tmp) / "edge-profile"
        html_path.write_text(doc, encoding="utf-8")
        cmd = [
            browser,
            "--headless=new",
            "--disable-gpu",
            "--no-first-run",
            "--disable-extensions",
            f"--user-data-dir={profile_dir}",
            "--no-pdf-header-footer",
            f"--print-to-pdf={OUT_PDF}",
            html_path.as_uri(),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if res.returncode != 0 or not OUT_PDF.is_file():
            sys.exit(f"PDF export failed ({res.returncode}): {res.stderr}")
    print(f"Wrote {OUT_PDF.relative_to(REPO)} ({OUT_PDF.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
