"""Build an upgraded, cross-faded 3-act Nightfall walkthrough GIF from real screenshots & charts.

Usage:
    python scripts/make_demo_gif.py
"""

from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
SHOTS = ROOT / "docs" / "screenshots"
CHARTS = ROOT / "docs" / "charts"
OUT_V3 = ROOT / "docs" / "demo_walkthrough_v3.gif"
OUT_MAIN = ROOT / "docs" / "demo_walkthrough.gif"

W, H = 1000, 620
TOP_H = 58
BOT_H = 26
CONTENT_H = H - TOP_H - BOT_H  # 536

BG = (9, 11, 18)
BAR_BG = (15, 18, 29)
BORDER = (44, 52, 74)
TEXT_PRIMARY = (244, 246, 252)
TEXT_MUTED = (148, 163, 184)

BADGE_COLORS = {
    "INTRO": (201, 42, 62),
    "DEMO": (56, 189, 248),
    "DETECTIVE": (168, 85, 247),
    "ACT 1 · v1": (225, 29, 72),
    "ACT 2 · v2": (245, 158, 11),
    "ACT 3 · v3": (16, 185, 129),
    "AI SPANS": (16, 185, 129),
    "INSIDE v3": (16, 185, 129),
    "OVERVIEW": (139, 92, 246),
    "BONUS": (56, 189, 248),
}


def load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Load crisp Windows system font with graceful fallback."""
    candidates = (
        ["segoeuib.ttf", "arialbd.ttf", "C:/Windows/Fonts/segoeuib.ttf", "C:/Windows/Fonts/arialbd.ttf"]
        if bold
        else ["segoeui.ttf", "arial.ttf", "C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/arial.ttf"]
    )
    for name in candidates:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


FONT_TITLE_LG = load_font(46, bold=True)
FONT_SUB_LG = load_font(20, bold=False)
FONT_STAT_VAL = load_font(28, bold=True)
FONT_STAT_LBL = load_font(13, bold=False)
FONT_HUD = load_font(17, bold=True)
FONT_BADGE = load_font(13, bold=True)
FONT_FOOT = load_font(12, bold=False)


def build_intro_slide() -> Image.Image:
    """Render a sleek title card summarizing the 3-act Nightfall tracing arc."""
    img = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(img)

    # Subtle crimson moon glow accent in top-right
    for r, col in ((220, (32, 14, 24)), (150, (54, 18, 32)), (90, (92, 24, 42))):
        draw.ellipse((W - 140 - r, 80 - r, W - 140 + r, 80 + r), fill=col)

    # Crescent icon
    draw.ellipse((68, 86, 126, 144), fill=(201, 42, 62))
    draw.ellipse((86, 76, 138, 128), fill=BG)

    draw.text((146, 84), "DEV x SENTRY AGENT TRACING CHALLENGE", font=FONT_BADGE, fill=(248, 113, 113))
    draw.text((144, 102), "NIGHTFALL", font=FONT_TITLE_LG, fill=TEXT_PRIMARY)
    draw.text(
        (68, 174),
        "6 Local AI Agents (qwen3.5-9b via LM Studio)  |  Hand-Rolled Python + Sentry SDK 3.x",
        font=FONT_SUB_LG,
        fill=(203, 213, 225),
    )
    draw.text(
        (68, 206),
        "A 3-Act Tracing Detective Story:  v1 (Naive)  ->  v2 (Memory + Tools)  ->  v3 (Adaptive Reasoning)",
        font=FONT_HUD,
        fill=(56, 189, 248),
    )

    # 3 KPI stat boxes showing real matched Seeds 1-5 results
    cards = [
        ("AVG LATENCY", "-43.8%", "12.3s -> 6.9s / call", (16, 185, 129)),
        ("TOTAL TOKENS / GAME", "-31.0%", "54.5K -> 37.6K (Peak -57%)", (56, 189, 248)),
        ("TOOL ERRORS & FALLBACKS", "0 / 0", "8/8 Auto-Rescues in ~2.0s", (168, 85, 247)),
    ]
    card_w = 274
    gap = 21
    start_x = 68
    y0, y1 = 276, 412
    for i, (lbl, val, sub, accent) in enumerate(cards):
        x0 = start_x + i * (card_w + gap)
        x1 = x0 + card_w
        draw.rounded_rectangle((x0, y0, x1, y1), radius=12, fill=(18, 23, 38), outline=BORDER, width=1)
        draw.rectangle((x0 + 1, y0 + 14, x0 + 5, y1 - 14), fill=accent)
        draw.text((x0 + 22, y0 + 18), lbl, font=FONT_BADGE, fill=TEXT_MUTED)
        draw.text((x0 + 22, y0 + 44), val, font=FONT_STAT_VAL, fill=accent)
        draw.text((x0 + 22, y0 + 90), sub, font=FONT_STAT_LBL, fill=(226, 232, 240))

    # Act strip at bottom
    acts = [
        ("ACT 1 · v1", "5.49x snowball, 33% tool skip, SelfVote", (225, 29, 72)),
        ("ACT 2 · v2", "0 tool errors, BUT max_tokens spiked p95 +48.9%", (245, 158, 11)),
        ("ACT 3 · v3", "effort='none' 5.6x faster, 0% truncations", (16, 185, 129)),
    ]
    ay = 452
    for idx, (tag, desc, col) in enumerate(acts):
        y = ay + idx * 36
        draw.rounded_rectangle((68, y, 168, y + 26), radius=6, fill=col)
        draw.text((78, y + 5), tag, font=FONT_BADGE, fill=(255, 255, 255))
        draw.text((184, y + 4), desc, font=FONT_HUD, fill=(226, 232, 240))

    draw.rectangle((0, H - BOT_H, W, H), fill=BAR_BG)
    draw.text((20, H - BOT_H + 6), "Interactive Demo: canerbyrk29.github.io/nightfall", font=FONT_FOOT, fill=TEXT_MUTED)
    draw.text((W - 210, H - BOT_H + 6), "Real Runs · Seeds 1-5 · qwen3.5-9b", font=FONT_FOOT, fill=TEXT_MUTED)
    return img


def compose_slide(
    img_path: Path,
    badge: str,
    headline: str,
    step_num: int,
    total_steps: int,
) -> Image.Image:
    """Compose one HUD-framed screenshot slide with progress indicator."""
    canvas = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(canvas)

    # Top HUD bar
    draw.rectangle((0, 0, W, TOP_H), fill=BAR_BG)
    draw.line((0, TOP_H - 1, W, TOP_H - 1), fill=BORDER, width=1)

    badge_col = BADGE_COLORS.get(badge, (56, 189, 248))
    b_bbox = draw.textbbox((0, 0), badge, font=FONT_BADGE)
    bw = (b_bbox[2] - b_bbox[0]) + 20
    bx0, by0 = 18, 16
    draw.rounded_rectangle((bx0, by0, bx0 + bw, by0 + 26), radius=6, fill=badge_col)
    draw.text((bx0 + 10, by0 + 5), badge, font=FONT_BADGE, fill=(255, 255, 255))

    draw.text((bx0 + bw + 14, 18), headline, font=FONT_HUD, fill=TEXT_PRIMARY)

    step_txt = f"{step_num:02d} / {total_steps:02d}"
    s_bbox = draw.textbbox((0, 0), step_txt, font=FONT_BADGE)
    sw = s_bbox[2] - s_bbox[0]
    draw.text((W - sw - 20, 21), step_txt, font=FONT_BADGE, fill=TEXT_MUTED)

    # Fit screenshot cleanly into the content frame with 10px margin
    pad_x, pad_y = 12, 8
    max_w = W - pad_x * 2
    max_h = CONTENT_H - pad_y * 2
    src = Image.open(img_path).convert("RGB")
    scale = min(max_w / src.width, max_h / src.height)
    nw, nh = max(1, int(src.width * scale)), max(1, int(src.height * scale))
    resized = src.resize((nw, nh), Image.Resampling.LANCZOS)

    ox = (W - nw) // 2
    oy = TOP_H + (CONTENT_H - nh) // 2
    draw.rectangle((ox - 1, oy - 1, ox + nw, oy + nh), outline=BORDER, width=1)
    canvas.paste(resized, (ox, oy))

    # Bottom footer + progress bar
    draw.rectangle((0, H - BOT_H, W, H), fill=BAR_BG)
    draw.line((0, H - BOT_H, W, H - BOT_H), fill=BORDER, width=1)
    prog_w = int(W * (step_num / total_steps))
    draw.rectangle((0, H - 4, prog_w, H), fill=badge_col)

    draw.text(
        (18, H - BOT_H + 5),
        "NIGHTFALL · Sentry Agent Tracing (v1 -> v2 -> v3)",
        font=FONT_FOOT,
        fill=TEXT_MUTED,
    )
    draw.text(
        (W - 235, H - BOT_H + 5),
        "Live Demo: canerbyrk29.github.io/nightfall",
        font=FONT_FOOT,
        fill=TEXT_MUTED,
    )
    return canvas


def main() -> None:
    specs: list[tuple[Path | None, str, str, int]] = [
        (None, "INTRO", "NIGHTFALL — 3-Act Sentry Tracing Story", 2800),
        (
            SHOTS / "16_viewer_v3_s0004_hero.png",
            "DEMO",
            "Interactive Replay Viewer: 5 Real Matches · ? Judge Guide · Key Moments",
            3000,
        ),
        (
            SHOTS / "15_viewer_v3_s0004_detective.png",
            "DETECTIVE",
            "Detective Mode: Public Lies vs. Private Mind + 2.3s Retry Rescues",
            3400,
        ),
        (
            SHOTS / "11_sentry_failed_tool_selfvote_v1_s0005.png",
            "ACT 1 · v1",
            "Real Tool Error Caught: Villager SelfVote -> 35.7s Failure Cascade",
            3000,
        ),
        (
            CHARTS / "tokens_and_latency_comparison.png",
            "ACT 2 · v2",
            "v2 Fixed Input (-33%) & Tools (0 Err), BUT max_tokens Spiked p95 +48.9%!",
            3400,
        ),
        (
            SHOTS / "12_sentry_v3_trace_rescue_v3_s0004.png",
            "ACT 3 · v3",
            "Sentry Waterfall: 19.16s Truncation Auto-Rescued in 2.26s (effort=none)",
            3500,
        ),
        (
            SHOTS / "13_sentry_v3_ai_spans_v3_s0004.png",
            "AI SPANS",
            "Agent Activity: Action Turns in 1.6s-1.95s (78% Faster Than Avg)",
            3100,
        ),
        (
            CHARTS / "v3_reasoning_effort_breakdown.png",
            "INSIDE v3",
            "Smoking Gun: effort='none' is 5.6x Faster With 0.0% Truncations",
            3400,
        ),
        (
            SHOTS / "14_sentry_agents_overview_v1_v2_v3.png",
            "OVERVIEW",
            "Sentry AI Agents Overview: 433 Calls · 747K Tokens · Duration Drops",
            3200,
        ),
        (
            SHOTS / "10_sentry_conversation_reasoning_v2_s0004.png",
            "BONUS",
            "Sentry Conversations: Full Game Replay With Collapsible Vampire Thinking",
            3100,
        ),
    ]

    total = len(specs)
    slides: list[tuple[Image.Image, int]] = []
    for idx, (path, badge, headline, hold_ms) in enumerate(specs, start=1):
        if path is None:
            slides.append((build_intro_slide(), hold_ms))
        else:
            slides.append((compose_slide(path, badge, headline, idx, total), hold_ms))

    # Assemble frames with smooth 4-step crossfades between slides
    frames: list[Image.Image] = []
    durations: list[int] = []
    fade_steps = 4
    fade_ms = 65

    def to_palette(im: Image.Image) -> Image.Image:
        return im.quantize(colors=256, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.FLOYDSTEINBERG)

    for i, (cur_im, hold_ms) in enumerate(slides):
        frames.append(to_palette(cur_im))
        durations.append(hold_ms)
        nxt_im = slides[(i + 1) % len(slides)][0]
        for s in range(1, fade_steps + 1):
            alpha = s / (fade_steps + 1)
            blended = Image.blend(cur_im, nxt_im, alpha)
            frames.append(to_palette(blended))
            durations.append(fade_ms)

    for out_path in (OUT_V3, OUT_MAIN):
        frames[0].save(
            out_path,
            save_all=True,
            append_images=frames[1:],
            duration=durations,
            loop=0,
            optimize=True,
            disposal=2,
        )
        size_mb = out_path.stat().st_size / (1024 * 1024)
        print(f"Saved {out_path} ({len(frames)} frames, {sum(durations)/1000:.1f}s, {size_mb:.2f} MB)")


if __name__ == "__main__":
    main()
