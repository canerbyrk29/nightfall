"""Build a crisp, zero-bleed 5-slide Nightfall demo GIF for DEV.to and GitHub.

Uses clean dark chapter beats instead of image cross-fades so screenshots never
overlap or ghost into each other under GIF 256-color quantization.

Usage:
    python scripts/make_demo_gif.py
"""

from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
SHOTS = ROOT / "docs" / "screenshots"
OUT_PRIMARY = ROOT / "docs" / "nightfall_demo.gif"
OUT_LEGACY = ROOT / "docs" / "demo_walkthrough.gif"

W, H = 1100, 660
TOP_H = 58
BOT_H = 26
CONTENT_H = H - TOP_H - BOT_H  # 576

BG = (9, 11, 18)
BAR_BG = (15, 18, 29)
BORDER = (46, 56, 80)
TEXT_PRIMARY = (244, 246, 252)
TEXT_MUTED = (148, 163, 184)

BADGE_COLORS = {
    "INTRO": (201, 42, 62),
    "LIVE DEMO": (56, 189, 248),
    "DETECTIVE MODE": (168, 85, 247),
    "SENTRY TRACE": (16, 185, 129),
    "SENTRY OVERVIEW": (139, 92, 246),
}


def load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Load crisp system font with graceful fallback."""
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


FONT_TITLE_LG = load_font(50, bold=True)
FONT_SUB_LG = load_font(21, bold=False)
FONT_STAT_VAL = load_font(32, bold=True)
FONT_STAT_LBL = load_font(14, bold=False)
FONT_HUD = load_font(18, bold=True)
FONT_BADGE = load_font(13, bold=True)
FONT_BEAT = load_font(24, bold=True)
FONT_FOOT = load_font(12, bold=False)


def build_intro_slide() -> Image.Image:
    """Render the clean opening title card."""
    img = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(img)

    # Subtle crimson glow in top-right
    for r, col in ((230, (28, 12, 22)), (155, (48, 16, 29)), (90, (82, 22, 38))):
        draw.ellipse((W - 145 - r, 84 - r, W - 145 + r, 84 + r), fill=col)

    # Crescent emblem
    draw.ellipse((74, 88, 134, 148), fill=(201, 42, 62))
    draw.ellipse((92, 78, 146, 132), fill=BG)

    draw.text((156, 86), "DEV x SENTRY AGENT TRACING CHALLENGE", font=FONT_BADGE, fill=(248, 113, 113))
    draw.text((154, 104), "NIGHTFALL", font=FONT_TITLE_LG, fill=TEXT_PRIMARY)
    draw.text(
        (74, 182),
        "6 Local AI Agents (qwen3.5-9b via LM Studio)  |  Hand-Rolled Python + Sentry SDK 3.x",
        font=FONT_SUB_LG,
        fill=(203, 213, 225),
    )
    draw.text(
        (74, 216),
        "3-Act Debugging Story:  v1 (Naive)  ->  v2 (Memory + Tools)  ->  v3 (Adaptive Reasoning)",
        font=FONT_HUD,
        fill=(56, 189, 248),
    )

    # 3 KPI stat boxes
    cards = [
        ("AVG LATENCY", "-43.8%", "12.3s -> 6.9s / LLM call", (16, 185, 129)),
        ("TOKENS / GAME", "-31.0%", "54.5K -> 37.6K (Peak -57%)", (56, 189, 248)),
        ("ERRORS / FALLBACKS", "0 / 0", "8 of 8 Auto-Rescues in ~2s", (168, 85, 247)),
    ]
    card_w = 304
    gap = 20
    start_x = 74
    y0, y1 = 290, 434
    for i, (lbl, val, sub, accent) in enumerate(cards):
        x0 = start_x + i * (card_w + gap)
        x1 = x0 + card_w
        draw.rounded_rectangle((x0, y0, x1, y1), radius=12, fill=(18, 23, 38), outline=BORDER, width=1)
        draw.rectangle((x0 + 1, y0 + 14, x0 + 5, y1 - 14), fill=accent)
        draw.text((x0 + 22, y0 + 20), lbl, font=FONT_BADGE, fill=TEXT_MUTED)
        draw.text((x0 + 22, y0 + 48), val, font=FONT_STAT_VAL, fill=accent)
        draw.text((x0 + 22, y0 + 98), sub, font=FONT_STAT_LBL, fill=(226, 232, 240))

    acts = [
        ("v1", "5.49x input snowball, 33% tool skip, Villager SelfVote error", (225, 29, 72)),
        ("v2", "Fixed input & tool errors, BUT max_tokens=1536 spiked p95 +48.9%", (245, 158, 11)),
        ("v3", "Adaptive reasoning_effort: action turns 5.6x faster, 0 fallbacks", (16, 185, 129)),
    ]
    ay = 476
    for idx, (tag, desc, col) in enumerate(acts):
        y = ay + idx * 38
        draw.rounded_rectangle((74, y, 124, y + 26), radius=6, fill=col)
        draw.text((90, y + 5), tag, font=FONT_BADGE, fill=(255, 255, 255))
        draw.text((140, y + 3), desc, font=FONT_HUD, fill=(226, 232, 240))

    draw.rectangle((0, H - BOT_H, W, H), fill=BAR_BG)
    draw.rectangle((0, H - 4, W // 5, H), fill=(201, 42, 62))
    draw.text((20, H - BOT_H + 5), "Live Demo: canerbyrk29.github.io/nightfall", font=FONT_FOOT, fill=TEXT_MUTED)
    draw.text((W - 220, H - BOT_H + 5), "01 / 05  ·  Real Seeds 1-5 Runs", font=FONT_FOOT, fill=TEXT_MUTED)
    return img


def build_beat_slide(badge: str, subtitle: str, step_num: int, total_steps: int) -> Image.Image:
    """Brief solid-color chapter divider so consecutive screenshots never blend or ghost."""
    img = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(img)
    col = BADGE_COLORS.get(badge, (56, 189, 248))

    tag = f"{step_num:02d} / {total_steps:02d}  ·  {badge}"
    tb = draw.textbbox((0, 0), tag, font=FONT_BADGE)
    tw = tb[2] - tb[0] + 28
    tx = (W - tw) // 2
    ty = H // 2 - 44
    draw.rounded_rectangle((tx, ty, tx + tw, ty + 28), radius=14, fill=col)
    draw.text((tx + 14, ty + 6), tag, font=FONT_BADGE, fill=(255, 255, 255))

    sb = draw.textbbox((0, 0), subtitle, font=FONT_BEAT)
    sw = sb[2] - sb[0]
    draw.text(((W - sw) // 2, ty + 46), subtitle, font=FONT_BEAT, fill=TEXT_PRIMARY)

    draw.rectangle((0, H - 4, int(W * (step_num / total_steps)), H), fill=col)
    return img


def compose_slide(
    img_path: Path,
    badge: str,
    headline: str,
    step_num: int,
    total_steps: int,
) -> Image.Image:
    """Compose one razor-sharp HUD-framed screenshot slide."""
    canvas = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(canvas)

    # Top bar
    draw.rectangle((0, 0, W, TOP_H), fill=BAR_BG)
    draw.line((0, TOP_H - 1, W, TOP_H - 1), fill=BORDER, width=1)

    badge_col = BADGE_COLORS.get(badge, (56, 189, 248))
    b_bbox = draw.textbbox((0, 0), badge, font=FONT_BADGE)
    bw = (b_bbox[2] - b_bbox[0]) + 22
    bx0, by0 = 18, 16
    draw.rounded_rectangle((bx0, by0, bx0 + bw, by0 + 26), radius=6, fill=badge_col)
    draw.text((bx0 + 11, by0 + 5), badge, font=FONT_BADGE, fill=(255, 255, 255))

    draw.text((bx0 + bw + 14, 17), headline, font=FONT_HUD, fill=TEXT_PRIMARY)

    step_txt = f"{step_num:02d} / {total_steps:02d}"
    s_bbox = draw.textbbox((0, 0), step_txt, font=FONT_BADGE)
    sw = s_bbox[2] - s_bbox[0]
    draw.text((W - sw - 20, 21), step_txt, font=FONT_BADGE, fill=TEXT_MUTED)

    # Fit screenshot cleanly without cropping
    pad_x, pad_y = 14, 10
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

    # Footer + progress bar
    draw.rectangle((0, H - BOT_H, W, H), fill=BAR_BG)
    draw.line((0, H - BOT_H, W, H - BOT_H), fill=BORDER, width=1)
    draw.rectangle((0, H - 4, int(W * (step_num / total_steps)), H), fill=badge_col)

    draw.text((18, H - BOT_H + 5), "NIGHTFALL · Sentry Agent Tracing (v1 -> v2 -> v3)", font=FONT_FOOT, fill=TEXT_MUTED)
    draw.text((W - 238, H - BOT_H + 5), "Live Demo: canerbyrk29.github.io/nightfall", font=FONT_FOOT, fill=TEXT_MUTED)
    return canvas


def quantize_clean(im: Image.Image) -> Image.Image:
    """Quantize cleanly to 256 colors with minimal dither noise."""
    return im.quantize(colors=256, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE)


def main() -> None:
    slides_spec: list[tuple[Path | None, str, str, str, int]] = [
        (None, "INTRO", "NIGHTFALL", "3-Act Sentry Tracing Story", 3600),
        (
            SHOTS / "16_viewer_v3_s0004_hero.png",
            "LIVE DEMO",
            "Replay Viewer: 5 Real Matches · ? Judge Guide · Key Moments",
            "Interactive Replay Viewer",
            3800,
        ),
        (
            SHOTS / "15_viewer_v3_s0004_detective.png",
            "DETECTIVE MODE",
            "Public Lies vs. Private Vampire Mind + 2.3s Retry Rescues",
            "Public Speech vs. Private Mind",
            4000,
        ),
        (
            SHOTS / "12_sentry_v3_trace_rescue_v3_s0004.png",
            "SENTRY TRACE",
            "Waterfall: 19.16s Truncation Auto-Rescued in 2.26s (effort=none)",
            "Sentry Trace Waterfall (v3 Fix)",
            4200,
        ),
        (
            SHOTS / "14_sentry_agents_overview_v1_v2_v3.png",
            "SENTRY OVERVIEW",
            "AI Agents Dashboard: 433 Calls · 747K Tokens · v1 -> v2 -> v3",
            "Sentry AI Agents Overview",
            4000,
        ),
    ]

    total = len(slides_spec)
    frames: list[Image.Image] = []
    durations: list[int] = []

    for idx, (path, badge, headline, beat_title, hold_ms) in enumerate(slides_spec, start=1):
        if idx > 1:
            # Crisp 320ms chapter beat — zero screenshot overlap/ghosting
            frames.append(quantize_clean(build_beat_slide(badge, beat_title, idx, total)))
            durations.append(350)
        if path is None:
            frames.append(quantize_clean(build_intro_slide()))
        else:
            frames.append(quantize_clean(compose_slide(path, badge, headline, idx, total)))
        durations.append(hold_ms)

    for out_path in (OUT_PRIMARY, OUT_LEGACY):
        frames[0].save(
            out_path,
            save_all=True,
            append_images=frames[1:],
            duration=durations,
            loop=0,
            optimize=False,
            disposal=2,
        )
        size_mb = out_path.stat().st_size / (1024 * 1024)
        print(f"Saved {out_path} ({len(frames)} frames, {sum(durations)/1000:.1f}s, {size_mb:.2f} MB)")


if __name__ == "__main__":
    main()
