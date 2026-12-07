#!/usr/bin/env python3
"""MagicCD profile card generator.

Renders a "neofetch" style SVG card: ASCII art portrait on the left,
an info panel with GitHub stats on the right.  Writes both a dark and a
light variant so the README can follow the reader's theme.

Standard library only - no pip install needed, works on any runner.

    python today.py
"""

import datetime
import json
import os
import re
import struct
import sys
import urllib.request
import zlib

# --------------------------------------------------------------------------
# config - edit this block
# --------------------------------------------------------------------------

USER = os.environ.get("USER_NAME", "MagicCD")
ART_IMAGE = "assets/dino.png"
ART_COLS = 70                    # ASCII art width in characters
BIRTHDAY = datetime.date(2021, 7, 24)   # shows up as "Uptime"

ART_FONT = 12                    # px, ASCII art (monospace advance = 0.55em)
ART_LH = 12                      # px line height of the art
TEXT_FONT = 16                   # px, info panel
TEXT_LH = 20
TEXT_X = 536
ART_X = 14
TOP = 32
CARD_W = 1100
PANEL_W = 57                     # info panel width in characters (right edge)

CACHE = "cache/stats.json"

THEMES = {
    "light": {
        "bg": "#f6f8fa", "base": "#24292f", "key": "#953800",
        "value": "#0a3069", "cc": "#c2cfde",
        "add": "#1a7f37", "del": "#cf222e",
        "art_l": (0.10, 0.78),  # target lightness = a + b * L
    },
    "dark": {
        "bg": "#161b22", "base": "#c9d1d9", "key": "#ffa657",
        "value": "#a5d6ff", "cc": "#616e7f",
        "add": "#3fb950", "del": "#f85149",
        "art_l": (0.34, 0.32),
    },
}

PANEL = [
    ("title", "Contact"),
    ("kv", "Blog", "cnblogs.com/sarexpine"),
    ("kv", "GitHub", "github.com/MagicCD"),
    ("kv", "Location", "China"),
    ("blank",),
    ("title", "GitHub Stats"),
    ("repos",),
    ("commits",),
    ("loc",),
]

HEADER = "sarexpine@MagicCD"

# --------------------------------------------------------------------------
# tiny PNG decoder (8-bit RGB/RGBA/grey/palette, non interlaced)
# --------------------------------------------------------------------------


def load_png(path):
    data = open(path, "rb").read()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"{path} is not a PNG file")
    i, idat = 8, b""
    w = h = bd = ct = 0
    palette = b""
    while i < len(data):
        ln = struct.unpack(">I", data[i:i + 4])[0]
        typ = data[i + 4:i + 8]
        chunk = data[i + 8:i + 8 + ln]
        if typ == b"IHDR":
            w, h, bd, ct, _, _, interlace = struct.unpack(">IIBBBBB", chunk)
            if bd != 8 or interlace:
                raise ValueError("only 8-bit, non interlaced PNGs are supported")
        elif typ == b"PLTE":
            palette = chunk
        elif typ == b"IDAT":
            idat += chunk
        elif typ == b"IEND":
            break
        i += 12 + ln

    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[ct]
    raw = zlib.decompress(idat)
    stride = w * channels
    out = bytearray(stride * h)
    prev = bytearray(stride)
    pos = 0
    for y in range(h):
        f = raw[pos]
        pos += 1
        line = bytearray(raw[pos:pos + stride])
        pos += stride
        if f == 1:
            for x in range(channels, stride):
                line[x] = (line[x] + line[x - channels]) & 255
        elif f == 2:
            for x in range(stride):
                line[x] = (line[x] + prev[x]) & 255
        elif f == 3:
            for x in range(stride):
                a = line[x - channels] if x >= channels else 0
                line[x] = (line[x] + ((a + prev[x]) >> 1)) & 255
        elif f == 4:
            for x in range(stride):
                a = line[x - channels] if x >= channels else 0
                b = prev[x]
                c = prev[x - channels] if x >= channels else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                line[x] = (line[x] + pr) & 255
        out[y * stride:(y + 1) * stride] = line
        prev = line

    pixels = []
    for y in range(h):
        row = []
        base = y * stride
        for x in range(w):
            o = base + x * channels
            if ct == 3:
                idx = out[o] * 3
                row.append((palette[idx], palette[idx + 1], palette[idx + 2]))
            elif ct in (0, 4):
                v = out[o]
                row.append((v, v, v))
            else:
                row.append((out[o], out[o + 1], out[o + 2]))
        pixels.append(row)
    return w, h, pixels

# --------------------------------------------------------------------------
# image -> ascii grid
# --------------------------------------------------------------------------

RAMP = " .:-=+*#%@"


def art_grid(path, cols):
    w, h, px = load_png(path)

    # trim the white margin so the art fills the frame
    minx, miny, maxx, maxy = w, h, -1, -1
    for y in range(h):
        row = px[y]
        for x in range(w):
            r, g, b = row[x]
            if r < 246 or g < 246 or b < 246:
                minx = min(minx, x)
                maxx = max(maxx, x)
                miny = min(miny, y)
                maxy = max(maxy, y)
    if maxx < 0:
        raise ValueError("image looks empty")

    cw, ch = maxx - minx + 1, maxy - miny + 1
    rows = max(1, round(cols * (ART_FONT * 0.55) / ART_LH * ch / cw))

    grid = []
    for ry in range(rows):
        y0 = miny + ry * ch / rows
        y1 = miny + (ry + 1) * ch / rows
        line = []
        for rx in range(cols):
            x0 = minx + rx * cw / cols
            x1 = minx + (rx + 1) * cw / cols
            sr = sg = sb = n = 0
            for yy in range(int(y0), max(int(y0) + 1, int(y1))):
                for xx in range(int(x0), max(int(x0) + 1, int(x1))):
                    r, g, b = px[min(yy, h - 1)][min(xx, w - 1)]
                    sr += r
                    sg += g
                    sb += b
                    n += 1
            r, g, b = sr / n, sg / n, sb / n
            lum = (0.299 * r + 0.587 * g + 0.114 * b) / 255
            density = 0.85 * (1 - min(r, g, b) / 255) + 0.15 * (1 - lum)
            if min(r, g, b) > 205:           # paper white -> transparent
                density = 0.0
            line.append([density, (r, g, b)])
        grid.append(line)

    # one blur pass: keeps flat fills flat, suppresses salt-and-pepper noise
    smoothed = [[cell[0] for cell in row] for row in grid]
    for r in range(len(grid)):
        for c in range(len(grid[r])):
            acc, n = 0.0, 0
            for dr in (-1, 0, 1):
                for dc in (-1, 0, 1):
                    rr, cc = r + dr, c + dc
                    if 0 <= rr < len(grid) and 0 <= cc < len(grid[r]):
                        acc += grid[rr][cc][0]
                        n += 1
            smoothed[r][c] = acc / n

    for r, row in enumerate(grid):
        for c, cell in enumerate(row):
            t = smoothed[r][c]
            if t < 0.10:
                cell[0] = None
                continue
            t = min(1.0, t) ** 0.5
            cell[0] = RAMP[min(len(RAMP) - 1, 1 + int(t * (len(RAMP) - 2) + 0.5))]
    return grid


def rgb_to_hsl(r, g, b):
    r, g, b = r / 255, g / 255, b / 255
    mx, mn = max(r, g, b), min(r, g, b)
    l = (mx + mn) / 2
    if mx == mn:
        return 0.0, 0.0, l
    d = mx - mn
    s = d / (2 - mx - mn) if l > 0.5 else d / (mx + mn)
    if mx == r:
        h = ((g - b) / d) % 6
    elif mx == g:
        h = (b - r) / d + 2
    else:
        h = (r - g) / d + 4
    return h * 60, s, l


def hsl_to_hex(h, s, l):
    h = (h % 360) / 60
    c = (1 - abs(2 * l - 1)) * s
    x = c * (1 - abs(h % 2 - 1))
    m = l - c / 2
    rgb = [(c, x, 0), (x, c, 0), (0, c, x), (0, x, c), (x, 0, c), (c, 0, x)][int(h) % 6]
    return "#%02x%02x%02x" % tuple(int((v + m) * 255 + 0.5) for v in rgb)


def art_color(rgb, theme):
    a, b = THEMES[theme]["art_l"]
    h, s, l = rgb_to_hsl(*rgb)
    s = min(1.0, s * 1.15)
    l = min(1.0, max(0.0, a + b * l))
    return hsl_to_hex(h, s, l)

# --------------------------------------------------------------------------
# github stats
# --------------------------------------------------------------------------


def http_json(url, token=None):
    req = urllib.request.Request(url, headers={
        "User-Agent": "MagicCD-profile-card",
        "Accept": "application/vnd.github+json",
    })
    if token:
        req.add_header("Authorization", "bearer " + token)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8")), resp.headers


def count_commits(repo, token=None):
    url = f"https://api.github.com/repos/{USER}/{repo}/commits?author={USER}&per_page=1"
    _, headers = http_json(url, token)
    link = headers.get("Link", "")
    m = re.search(r'[?&]page=(\d+)>; rel="last"', link)
    return int(m.group(1)) if m else 0


def scrape_contributions():
    """Public profile page shows "N contributions in the last year" - no token needed."""
    req = urllib.request.Request(f"https://github.com/users/{USER}/contributions",
                                 headers={"User-Agent": "MagicCD-profile-card"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        html = resp.read().decode("utf-8", "replace")
    m = re.search(r"([\d,]+)\s+contributions?\s+in\s+the\s+last\s+year", html)
    return int(m.group(1).replace(",", "")) if m else 0


def graphql(token, query, variables):
    body = json.dumps({"query": query, "variables": variables}).encode()
    req = urllib.request.Request(
        "https://api.github.com/graphql", data=body,
        headers={"Authorization": "bearer " + token,
                 "User-Agent": "MagicCD-profile-card",
                 "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        payload = json.loads(resp.read().decode())
    if payload.get("errors"):
        raise Exception(payload["errors"][0].get("message", "graphql error"))
    return payload["data"]


CONTRIB_QUERY = """
query($login: String!) {
  user(login: $login) {
    repositories(ownerAffiliations: [OWNER, COLLABORATOR, ORGANIZATION_MEMBER]) {
      totalCount
    }
  }
}"""

LOC_QUERY = """
query($owner: String!, $name: String!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    defaultBranchRef {
      target {
        ... on Commit {
          history(first: 100, after: $cursor) {
            pageInfo { hasNextPage endCursor }
            nodes {
              additions
              deletions
              author { user { id } }
            }
          }
        }
      }
    }
  }
}"""


def repo_loc(token, owner_id, name, pages=200):
    """Sum the +/- of every commit authored by me in one repository."""
    added = deleted = 0
    cursor = None
    for _ in range(pages):
        data = graphql(token, LOC_QUERY, {"owner": USER, "name": name, "cursor": cursor})
        ref = data["repository"]["defaultBranchRef"]
        if not ref:
            break
        history = ref["target"]["history"]
        for node in history["nodes"]:
            author = node.get("author") or {}
            user = author.get("user") or {}
            if user.get("id") == owner_id:
                added += node["additions"]
                deleted += node["deletions"]
        if not history["pageInfo"]["hasNextPage"]:
            break
        cursor = history["pageInfo"]["endCursor"]
    return added, deleted


def loc_totals(token, owner_id, per_repo, cache):
    """Only re-scan repositories whose commit count changed since last run."""
    total_add = total_del = 0
    fresh = {}
    for name, commits in per_repo.items():
        hit = cache.get(name)
        if hit and hit[0] == commits:
            fresh[name] = hit
        else:
            print("    scanning LOC:", name)
            added, deleted = repo_loc(token, owner_id, name)
            fresh[name] = [commits, added, deleted]
        total_add += fresh[name][1]
        total_del += fresh[name][2]
    return ({"loc": total_add - total_del, "loc_add": total_add, "loc_del": total_del}, fresh)


def collect_stats():
    # ACCESS_TOKEN (a PAT) unlocks Lines of Code and the Contributed count.
    # GITHUB_TOKEN is the one Actions hands out for free: enough for the REST
    # endpoints and, more importantly, a 5000/h rate limit instead of 60/h.
    full_token = os.environ.get("ACCESS_TOKEN") or ""
    rest_token = full_token or os.environ.get("GITHUB_TOKEN") or ""
    stats = json.load(open(CACHE, encoding="utf-8")) if os.path.exists(CACHE) else {}
    owner_id = None

    try:
        user, _ = http_json(f"https://api.github.com/users/{USER}", rest_token or None)
        stats["repos"] = user["public_repos"]
        stats["followers"] = user["followers"]
        owner_id = user.get("node_id")
        repos, _ = http_json(
            f"https://api.github.com/users/{USER}/repos?per_page=100", rest_token or None)
        stats["stars"] = sum(r["stargazers_count"] for r in repos)
        stats["contributed"] = len(repos)
        commits, per_repo = 0, {}
        for r in repos:
            if r["fork"]:
                continue
            try:
                n = count_commits(r["name"], rest_token or None)
                if n:
                    per_repo[r["name"]] = n
                commits += n
            except Exception:
                pass
        stats["commits"] = commits or stats.get("commits", 0)
        stats["_repos"] = per_repo
    except Exception as exc:
        print("  ! github api unavailable, using cache:", exc)

    try:
        stats["contributions"] = scrape_contributions() or stats.get("contributions", 0)
    except Exception as exc:
        print("  ! contribution scrape failed, using cache:", exc)

    if full_token and stats.get("_repos") and owner_id:
        try:
            data = graphql(full_token, CONTRIB_QUERY, {"login": USER})
            stats["contributed"] = data["user"]["repositories"]["totalCount"]
            loc, fresh = loc_totals(full_token, owner_id, stats["_repos"], stats.get("loc_repos", {}))
            stats.update(loc)
            stats["loc_repos"] = fresh
        except Exception as exc:
            print("  ! graphql unavailable, LOC skipped:", exc)

    stats.pop("_repos", None)
    for key in ("repos", "contributed", "stars", "commits", "followers",
                "contributions", "loc", "loc_add", "loc_del"):
        stats.setdefault(key, 0)
    return stats


# --------------------------------------------------------------------------
# text helpers
# --------------------------------------------------------------------------


def uptime(birthday):
    today = datetime.date.today()
    years = today.year - birthday.year
    months = today.month - birthday.month
    days = today.day - birthday.day
    if days < 0:
        months -= 1
        days += (today.replace(day=1) - datetime.timedelta(days=1)).day
    if months < 0:
        years -= 1
        months += 12
    return f"{years} years, {months} months, {days} days"


def esc(text):
    return (text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def vtext(value):
    return value if isinstance(value, str) else "".join(t for t, _ in value)


def kv(label, value, width=PANEL_W):
    """label + leader dots + right aligned value, `width` chars wide."""
    left = f". {label}:"
    n = width - len(left) - 2 - len(vtext(value))
    if n < 3:
        n = 3
    return left, " " + "." * n + " ", vtext(value)


def rule(text, width=PANEL_W):
    return text + " " + "-" * (width - len(text) - 1)


def info_lines(stats):
    lines = [
        ("hdr", None, rule(HEADER)),
        ("kv", "OS", "Windows 11, Android 14, Arch Linux"),
        ("kv", "Uptime", uptime(BIRTHDAY)),
        ("kv", "Host", "Personal Workspace @ GitHub"),
        ("kv", "Kernel", "CS Student / Developer"),
        ("kv", "IDE", "VS Code, Visual Studio, IDEA"),
        ("blank",),
        ("kv", "Languages.Programming", "C++, Python, Java"),
        ("kv", "Languages.Computer", "HTML, CSS, JSON, LaTeX, YAML"),
        ("kv", "Languages.Real", "Chinese, English"),
        ("blank",),
        ("kv", "Hobbies.Software", "Blogging, Minecraft, Automation"),
        ("kv", "Hobbies.Hardware", "Overclocking, Undervolting"),
        ("blank",),
    ]
    for row in PANEL:
        kind = row[0]
        if kind == "blank":
            lines.append(("blank",))
        elif kind == "title":
            lines.append(("title", row[1], rule("- " + row[1])))
        elif kind == "repos":
            value = [(f"{stats['repos']:,}", "value")]
            if stats["contributed"] and stats["contributed"] != stats["repos"]:
                value += [(" {", ""), ("Contributed", "key"), (": ", ""),
                          (f"{stats['contributed']:,}", "value"), ("} | ", "")]
            else:
                value += [(" | ", "")]
            value += [("Stars", "key"), (": ", ""), (f"{stats['stars']:,}", "value")]
            lines.append(("kv", "Repos", value))
        elif kind == "commits":
            lines.append(("kv", "Commits", [
                (f"{stats['commits']:,}", "value"), (" | ", ""),
                ("Followers", "key"), (": ", ""), (f"{stats['followers']:,}", "value")]))
        elif kind == "loc":
            if stats["loc"]:
                lines.append(("kv", "Lines of Code", [
                    (f"{stats['loc']:,}", "value"), (" ( ", ""),
                    (f"{stats['loc_add']:,}", "add"), ("++", "add"), (", ", ""),
                    (f"{stats['loc_del']:,}", "del"), ("--", "del"), (" )", "")]))
            elif stats["contributions"]:
                lines.append(("kv", "Contributions",
                              f"{stats['contributions']:,} (last year)"))
        else:
            lines.append(("kv", row[1], row[2]))
    return lines

# --------------------------------------------------------------------------
# svg
# --------------------------------------------------------------------------


def build_svg(grid, lines, theme):
    t = THEMES[theme]
    rows = len(grid)
    art_h = rows * ART_LH
    text_h = len(lines) * TEXT_LH
    art_top = TOP + max(0, (text_h - art_h) // 2)
    height = max(art_h + TOP + 24, text_h + TOP + 20, 420)

    css = f"""
.key {{fill: {t['key']};}}
.value {{fill: {t['value']};}}
.add {{fill: {t['add']};}}
.del {{fill: {t['del']};}}
.cc {{fill: {t['cc']};}}
text, tspan {{white-space: pre;}}
"""
    out = [
        "<?xml version='1.0' encoding='UTF-8'?>",
        (f'<svg xmlns="http://www.w3.org/2000/svg" width="{CARD_W}px" height="{height}px" '
         f'font-family="ConsolasFallback,Consolas,monospace" font-size="{TEXT_FONT}px">'),
        "<style>",
        "@font-face{src: local('Consolas'), local('Consolas Bold');font-family:'ConsolasFallback';"
        "font-display: swap;-webkit-size-adjust: 109%;size-adjust: 109%;}",
        css.strip(),
        "</style>",
        f'<rect width="{CARD_W}px" height="{height}px" fill="{t["bg"]}" rx="15"/>',
    ]

    # ascii art
    out.append(f'<text x="{ART_X}" y="{art_top}" font-size="{ART_FONT}px" fill="{t["base"]}" '
               'xml:space="preserve">')
    for r, row in enumerate(grid):
        y = art_top + r * ART_LH
        parts, run, run_color = [], "", None
        for cell in row:
            color = None if cell[0] is None else art_color(cell[1], theme)
            if color is None:
                run += " "
                continue
            if color != run_color:
                if run:
                    parts.append((run_color, run))
                run, run_color = "", color
            run += cell[0]
        if run:
            parts.append((run_color, run))
        body = "".join(
            f'<tspan fill="{c}">{esc(s)}</tspan>' if c else esc(s)
            for c, s in parts)
        out.append(f'<tspan x="{ART_X}" y="{y}">{body}</tspan>')
    out.append("</text>")

    # info panel
    out.append(f'<text x="{TEXT_X}" y="{TOP}" fill="{t["base"]}" xml:space="preserve">')
    for i, line in enumerate(lines):
        y = TOP + i * TEXT_LH
        kind = line[0]
        if kind == "blank":
            continue
        if kind == "hdr":
            out.append(f'<tspan x="{TEXT_X}" y="{y}">{esc(line[2])}</tspan>')
        elif kind == "title":
            out.append(f'<tspan x="{TEXT_X}" y="{y}">{esc(line[2])}</tspan>')
        else:
            label, value = line[1], line[2]
            left, dots, _ = kv(label, value)
            head = left[:-len(label) - 1]          # leading ". "
            segs = value if isinstance(value, list) else [(value, "value")]
            body = "".join(
                f'<tspan class="{c}">{esc(t)}</tspan>' if c else f'<tspan>{esc(t)}</tspan>'
                for t, c in segs)
            out.append(
                f'<tspan x="{TEXT_X}" y="{y}" class="cc">{esc(head)}</tspan>'
                f'<tspan class="key">{esc(label)}</tspan>'
                f'<tspan class="cc">:{esc(dots)}</tspan>'
                f'{body}')
    out.append("</text>")
    out.append("</svg>")
    return "\n".join(out), height

# --------------------------------------------------------------------------


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    os.chdir(here)

    print("ascii art:", ART_IMAGE, ART_COLS, "cols")
    grid = art_grid(ART_IMAGE, ART_COLS)
    print(f"  -> {len(grid[0])} x {len(grid)} cells")

    print("github stats")
    stats = collect_stats()
    print("  ->", {k: v for k, v in stats.items() if not k.startswith("loc_")})

    os.makedirs("cache", exist_ok=True)
    if stats["repos"]:                  # never cache an empty result
        json.dump(stats, open(CACHE, "w", encoding="utf-8"), indent=2)

    lines = info_lines(stats)
    for theme in ("light", "dark"):
        svg, height = build_svg(grid, lines, theme)
        name = f"{theme}_mode.svg"
        open(name, "w", encoding="utf-8").write(svg)
        print(f"  wrote {name} ({CARD_W}x{height}, {len(svg) // 1024} KB)")


if __name__ == "__main__":
    main()
