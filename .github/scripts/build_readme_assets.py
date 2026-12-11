import html
import json
import os
import re
import sys
import urllib.request


def clean_snake_svg(path: str, snake_color: str) -> None:
    if not os.path.exists(path):
        print(f"Skipping missing snake SVG: {path}")
        return
    with open(path, "r", encoding="utf-8") as f:
        svg = f.read()

    # 1. Remove the bottom progress bar rectangles (<rect class="u u0" .../>)
    svg = re.sub(r'<rect class="u[^"]*"[^>]*/>', "", svg)
    # Remove progress bar styles/keyframes to keep SVG lightweight
    svg = re.sub(r"@keyframes u\d*\{[^}]*\}", "", svg)
    svg = re.sub(r"\.u(?:\.u\d+)?\{[^}]*\}", "", svg)

    # 2. Ensure crisp purple snake color
    svg = re.sub(r"--cs:[^;}\s]+", f"--cs:{snake_color}", svg)

    # 3. Tighten viewBox & height (grid occupies y=2..110; drop dead space from removed bar)
    svg = re.sub(
        r'viewBox="[^"]*"\s+width="880"\s+height="192"',
        'viewBox="-16 -12 880 134" width="880" height="134"',
        svg,
        count=1,
    )

    with open(path, "w", encoding="utf-8") as f:
        f.write(svg)
    print(f"Cleaned snake SVG: {path}")


def fetch_github_stats(username: str, token: str) -> dict:
    query = """
    query($login: String!) {
      user(login: $login) {
        contributionsCollection {
          contributionCalendar {
            totalContributions
          }
        }
        allPublicRepos: repositories(ownerAffiliations: OWNER, privacy: PUBLIC) {
          totalCount
        }
        ownedRepos: repositories(
          first: 100,
          ownerAffiliations: OWNER,
          isFork: false,
          privacy: PUBLIC,
          orderBy: {field: UPDATED_AT, direction: DESC}
        ) {
          nodes {
            stargazerCount
            languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
              edges {
                size
                node {
                  name
                  color
                }
              }
            }
          }
        }
      }
    }
    """
    payload = json.dumps({"query": query, "variables": {"login": username}}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "levertize-profile-stats",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    if "errors" in data:
        raise RuntimeError(f"GraphQL error: {data['errors']}")

    user = data["data"]["user"]
    total_contribs = user["contributionsCollection"]["contributionCalendar"]["totalContributions"]
    public_repos = user["allPublicRepos"]["totalCount"]

    total_stars = 0
    lang_sizes = {}
    lang_colors = {}

    for repo in user["ownedRepos"]["nodes"]:
        total_stars += repo.get("stargazerCount", 0)
        for edge in repo.get("languages", {}).get("edges", []):
            name = edge["node"]["name"]
            size = edge["size"]
            color = edge["node"].get("color") or "#8b949e"
            lang_sizes[name] = lang_sizes.get(name, 0) + size
            lang_colors[name] = color

    total_bytes = sum(lang_sizes.values()) or 1
    top_langs = sorted(lang_sizes.items(), key=lambda kv: kv[1], reverse=True)[:5]
    top_sum = sum(sz for _, sz in top_langs) or 1

    langs_out = []
    for name, sz in top_langs:
        langs_out.append({
            "name": name,
            "color": lang_colors[name],
            "pct": (sz / total_bytes) * 100.0,
            "bar_share": (sz / top_sum),
        })

    return {
        "contributions": total_contribs,
        "repos": public_repos,
        "stars": total_stars,
        "languages": langs_out,
    }


def short_lang_name(name: str) -> str:
    aliases = {
        "Jupyter Notebook": "Jupyter",
        "JavaScript": "JavaScript",
        "TypeScript": "TypeScript",
        "Objective-C": "Obj-C",
        "Dockerfile": "Docker",
    }
    short = aliases.get(name, name)
    return short[:11] + "." if len(short) > 12 else short


def render_stats_svg(stats: dict, theme: str) -> str:
    is_dark = theme == "dark"
    card_bg = "#161b22" if is_dark else "#f6f8fa"
    border = "#30363d" if is_dark else "#d0d7de"
    fg = "#e6edf3" if is_dark else "#1f2328"
    muted = "#8b949e" if is_dark else "#656d76"
    track_bg = "#21262d" if is_dark else "#eaeef2"
    sans = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
    mono = "ui-monospace, SFMono-Regular, SF Mono, Menlo, Consolas, monospace"

    contribs_str = f"{stats['contributions']:,}"
    repos_str = f"{stats['repos']:,}"
    stars_str = f"{stats['stars']:,}"

    # Build segmented language bar inside right card (x=441, width=371, y=46, h=8)
    bar_x = 441.0
    bar_y = 46.0
    bar_w = 371.0
    bar_h = 8.0
    gap = 2.0
    langs = stats["languages"]
    n = len(langs)

    bar_rects = []
    if n > 0:
        usable_w = bar_w - gap * max(0, n - 1)
        cur_x = bar_x
        for i, lang in enumerate(langs):
            seg_w = max(4.0, usable_w * lang["bar_share"])
            if i == n - 1:
                seg_w = max(4.0, (bar_x + bar_w) - cur_x)
            bar_rects.append(
                f'<rect x="{cur_x:.1f}" y="{bar_y:.1f}" width="{seg_w:.1f}" height="{bar_h:.1f}" fill="{html.escape(lang["color"])}" />'
            )
            cur_x += seg_w + gap
    else:
        bar_rects.append(
            f'<rect x="{bar_x:.1f}" y="{bar_y:.1f}" width="{bar_w:.1f}" height="{bar_h:.1f}" fill="{track_bg}" />'
        )

    # Fixed 3-column x 2-row legend grid inside right card (zero overlap possible)
    col_xs = [441, 567, 693]
    row_ys = [78, 102]
    legend_items = []
    for idx, lang in enumerate(langs[:5]):
        cx = col_xs[idx % 3]
        cy = row_ys[idx // 3]
        label = html.escape(short_lang_name(lang["name"]))
        pct_text = f"{lang['pct']:.1f}%"
        legend_items.append(
            f'<circle cx="{cx + 4}" cy="{cy - 4}" r="4" fill="{html.escape(lang["color"])}" />'
            f'<text x="{cx + 14}" y="{cy}" fill="{fg}" font-family="{sans}" font-size="12" font-weight="500">{label} '
            f'<tspan fill="{muted}" font-weight="400">{pct_text}</tspan></text>'
        )

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="830" height="122" viewBox="0 0 830 122" fill="none">
  <defs>
    <clipPath id="lang-bar-clip">
      <rect x="{bar_x:.0f}" y="{bar_y:.0f}" width="{bar_w:.0f}" height="{bar_h:.0f}" rx="4" />
    </clipPath>
  </defs>

  <!-- Left Bento Card: GitHub Overview -->
  <rect x="0.5" y="0.5" width="406" height="121" rx="8" fill="{card_bg}" stroke="{border}" />
  <text x="18" y="27" fill="{fg}" font-family="{sans}" font-size="13" font-weight="600">GitHub Overview</text>
  <text x="388" y="27" text-anchor="end" fill="{muted}" font-family="{mono}" font-size="11">last 12 months</text>

  <text x="18" y="74" fill="{fg}" font-family="{sans}" font-size="24" font-weight="600">{contribs_str}</text>
  <text x="18" y="96" fill="{muted}" font-family="{sans}" font-size="12">Contributions</text>

  <text x="164" y="74" fill="{fg}" font-family="{sans}" font-size="24" font-weight="600">{repos_str}</text>
  <text x="164" y="96" fill="{muted}" font-family="{sans}" font-size="12">Repositories</text>

  <text x="296" y="74" fill="{fg}" font-family="{sans}" font-size="24" font-weight="600">{stars_str}</text>
  <text x="296" y="96" fill="{muted}" font-family="{sans}" font-size="12">Stars Earned</text>

  <!-- Right Bento Card: Most Used Languages -->
  <rect x="423.5" y="0.5" width="406" height="121" rx="8" fill="{card_bg}" stroke="{border}" />
  <text x="441" y="27" fill="{fg}" font-family="{sans}" font-size="13" font-weight="600">Most Used Languages</text>
  <text x="811" y="27" text-anchor="end" fill="{muted}" font-family="{mono}" font-size="11">public repos</text>

  <rect x="{bar_x:.0f}" y="{bar_y:.0f}" width="{bar_w:.0f}" height="{bar_h:.0f}" rx="4" fill="{track_bg}" />
  <g clip-path="url(#lang-bar-clip)">
    {"".join(bar_rects)}
  </g>

  {"".join(legend_items)}
</svg>
'''


def main() -> None:
    dist_dir = os.environ.get("DIST_DIR", "dist")
    os.makedirs(dist_dir, exist_ok=True)

    # Clean bottom progress bar from generated snake SVGs & apply purple tones
    clean_snake_svg(os.path.join(dist_dir, "github-snake-dark.svg"), "#a371f7")
    clean_snake_svg(os.path.join(dist_dir, "github-snake.svg"), "#8250df")

    token = os.environ.get("GITHUB_TOKEN", "")
    username = os.environ.get("GITHUB_USER", "Levertize")
    if not token:
        print("No GITHUB_TOKEN set; skipping stats card generation.", file=sys.stderr)
        return

    stats = fetch_github_stats(username, token)
    print("Fetched stats:", json.dumps(stats))

    for theme in ("dark", "light"):
        out_path = os.path.join(dist_dir, f"stats-{theme}.svg")
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(render_stats_svg(stats, theme))
        print(f"Wrote {out_path}")


if __name__ == "__main__":
    main()
