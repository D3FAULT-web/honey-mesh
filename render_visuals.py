"""Render an original blueprint and animate a real CLI transcript."""

import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from PIL import Image, ImageDraw, ImageFont

root = Path(__file__).resolve().parent
ink, mint, gold, white = "#071624", "#62edd4", "#ffbf68", "#edf6fc"


def font(size, mono=False):
    names = (
        ["DejaVuSansMono.ttf", "consola.ttf", "Menlo.ttc"]
        if mono
        else ["DejaVuSans-Bold.ttf", "arialbd.ttf", "Arial Bold.ttf"]
    )
    for name in names:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def cover():
    im = Image.new("RGB", (1600, 900), ink)
    d = ImageDraw.Draw(im)
    for x in range(0, 1600, 50):
        d.line((x, 0, x, 900), "#102738")
    for y in range(0, 900, 50):
        d.line((0, y, 1600, y), "#102738")
    d.text((96, 108), "[OPEN-SOURCE SECURITY SYSTEM]", mint, font(26, True))
    d.text((85, 245), "Honey Mesh", white, font(124))
    d.text((95, 446), "Self-hosted honey telemetry", white, font(47))
    d.text((95, 513), "Cross-sensor correlation", mint, font(47))
    for i, name in enumerate(["FastAPI", "Typer", "SQLite", "Docker"]):
        x = 96 + 196 * i
        d.rounded_rectangle((x, 710, x + 174, 770), 13, "#112e40", "#275469", 2)
        d.text((x + 87, 740), name, white, font(24, True), anchor="mm")
    for i in range(6):
        a = i * math.pi / 3 + math.pi / 6
        x, y = 1250 + 250 * math.cos(a), 450 + 250 * math.sin(a)
        d.line((1250, 450, x, y), "#317087", 4)
        d.regular_polygon((x, y, 46), 6, fill="#123646", outline=mint, width=3)
        d.circle((x, y), 9, mint)
        d.circle(((x + 1250) / 2, (y + 450) / 2), 6, gold)
    for r in [116, 94, 72]:
        d.regular_polygon((1250, 450, r), 6, fill=ink, outline=gold, width=3)
    d.circle((1250, 450), 24, gold)
    im.save(root / "cover_article.png")


def demo():
    frames = []
    durations = []
    lines = []

    def frame(text, delay):
        im = Image.new("RGB", (1000, 580), ink)
        d = ImageDraw.Draw(im)
        d.rectangle((0, 0, 1000, 72), "#102c40")
        d.text((38, 22), "HONEY MESH    /    LOCAL TERMINAL", mint, font(23, True))
        for i, s in enumerate(lines + [text]):
            d.text(
                (38, 104 + i * 40),
                s,
                gold if s.startswith("$") else white,
                font(24, True),
            )
        frames.append(im)
        durations.append(delay)

    with tempfile.TemporaryDirectory() as folder:
        env = dict(os.environ, MESH_DB=str(Path(folder) / "demo.db"), NO_COLOR="1")
        for args in [
            ["load", "--simulate", "--count", "50000"],
            ["report", "--mode", "simulation"],
        ]:
            cmd = "$ python cli.py " + " ".join(args)
            for i in range(0, len(cmd), 2):
                frame(cmd[:i] + "_", 65)
            lines.append(cmd)
            frame("", 400)
            output = subprocess.run(
                [sys.executable, str(root / "cli.py"), *args],
                capture_output=True,
                text=True,
                check=True,
                env=env,
            ).stdout
            for line in output.splitlines():
                lines.append(line)
                frame("", 220)
    frame("$ _", 2800)
    frames[0].save(
        root / "cli_demo.gif",
        save_all=True,
        append_images=frames[1:],
        duration=durations,
        loop=0,
        disposal=1,
    )


if __name__ == "__main__":
    cover()
    demo()
