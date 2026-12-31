"""Build the Windows icon from the same vector used by the UI and offline guide.

Run with the Python + Playwright installation used for browser checks. The
finished ICO is shipped with the sources. The app does not need Playwright.
"""
import base64
from pathlib import Path
import struct

from playwright.sync_api import sync_playwright

DESKTOP = Path(__file__).resolve().parent
SOURCE = DESKTOP.parent / "ui" / "ensemble.svg"
ICON = DESKTOP / "workspace.ico"
DARK_ICON = DESKTOP / "workspace-dark.ico"
SIZES = (16, 20, 24, 28, 32, 36, 40, 48, 56, 64, 72, 80, 96, 128, 256)


def build_icon(browser, scheme):
    """Render each DPI size from the same adaptive SVG used in the help pages."""
    source = "data:image/svg+xml;base64," + base64.b64encode(SOURCE.read_bytes()).decode("ascii")
    page = browser.new_page(offline=True, color_scheme=scheme)
    try:
        encoded = page.evaluate("""async ([src, sizes, scheme]) => {
            document.documentElement.style.colorScheme = scheme;
            const img = new Image();
            document.body.append(img);
            img.src = src;
            await img.decode();
            return sizes.map(n => {
                const canvas = document.createElement("canvas");
                canvas.width = canvas.height = n;
                canvas.getContext("2d").drawImage(img, 0, 0, n, n);
                return canvas.toDataURL("image/png").split(",")[1];
            });
        }""", [source, SIZES, scheme])
    finally:
        page.close()
    directory = bytearray(struct.pack("<HHH", 0, 1, len(SIZES)))
    data = bytearray()
    for n, encoded_png in zip(SIZES, encoded, strict=True):
        png = base64.b64decode(encoded_png, validate=True)
        if not png.startswith(b"\x89PNG\r\n\x1a\n") or struct.unpack_from(">II", png, 16) != (n, n):
            raise ValueError(f"Invalid {n}px icon")
        # ICO encodes an edge of 256 pixels as a zero byte.
        offset = 6 + 16 * len(SIZES) + len(data)
        directory += struct.pack("<BBBBHHII", n % 256, n % 256, 0, 0, 1, 32, len(png), offset)
        data += png
    return directory + data


def save_icon(path, icon):
    if not path.exists() or path.read_bytes() != icon:
        temporary = path.with_suffix(".ico.new")
        with temporary.open("xb") as handle:
            handle.write(icon)
        temporary.replace(path)
    print(f"{path.name}: {len(SIZES)} sizes, {len(icon)} bytes")


if __name__ == "__main__":
    if any(path.resolve() != path for path in (SOURCE, ICON, DARK_ICON)):
        raise ValueError("Redirected icon path")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=True)
        try:
            light = build_icon(browser, "light")
            dark = build_icon(browser, "dark")
        finally:
            browser.close()
    if light == dark:
        raise ValueError("The desktop icon did not respond to the color scheme")
    save_icon(ICON, light)
    save_icon(DARK_ICON, dark)
