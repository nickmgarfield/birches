"""Creates a PDF of each paper in docs/, for reading and printing outside GitHub.

Usage: python docs/pdfs/make_pdfs.py [name ...]

A name is that of a paper, such as house-model. Without one, all papers are printed. This needs Pandoc 3
(https://pandoc.org), Chrome or Chromium, and a font for equations, such as STIX Two Math. If the browser is not found,
name it in the environment variable CHROME.
"""

import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

_PDFS_DIR = pathlib.Path(__file__).resolve().parent
_DOCS_DIR = _PDFS_DIR.parent
_PDFS_URL = "https://github.com/nickmgarfield/birches/blob/main/docs/pdfs"
_NOT_PAPERS = {"style-guide"}
# How Pandoc writes an m with a dot, the symbol of a mass flow.
_FLOW_PATTERN = r"<mover><mi>m</mi><mo[^>]*>[\u02d9\u0307]</mo></mover>"
_BROWSERS = ("google-chrome", "chrome", "chromium", "chromium-browser", "/opt/pw-browsers/chromium")


def list_papers() -> list[str]:
    """Lists the names of the papers.

    Returns:
        list[str]: Names without folder or ending, such as "house-model".
    """
    return sorted(path.stem for path in _DOCS_DIR.glob("*.md") if path.stem not in _NOT_PAPERS)


def find_browser() -> str:
    """Finds a browser that can print.

    Returns:
        str: The program.

    Raises:
        SystemExit: There is none.
    """
    for name in (os.environ.get("CHROME"), *_BROWSERS):
        if name and (path := shutil.which(name)):
            return path
    raise SystemExit("Install Chrome or Chromium, or name it in the environment variable CHROME.")


def create_pdf(name: str, browser: str) -> pathlib.Path:
    """Creates the PDF of one paper.

    Args:
        name (str): Name of the paper.
        browser (str): The program that prints.

    Returns:
        pathlib.Path: The new file.
    """
    text = (_DOCS_DIR / f"{name}.md").read_text(encoding="utf-8")
    title = re.match(r"# (.+)", text)[1]
    text = re.sub(r"```math\n(.*?)\n```", r"$$\1$$", text, flags=re.DOTALL)
    # Links between papers lead to the PDFs.
    text = re.sub(r"\]\(([\w-]+)\.md\)", rf"]({_PDFS_URL}/\1.pdf)", text)
    output = _PDFS_DIR / f"{name}.pdf"
    # Chrome has no sandbox for the root user, which containers run as.
    root_options = ["--no-sandbox"] if getattr(os, "geteuid", lambda: 1)() == 0 else []
    with tempfile.TemporaryDirectory() as folder:
        page = pathlib.Path(folder) / f"{name}.html"
        subprocess.run(
            [
                "pandoc", "--from=gfm+tex_math_dollars-implicit_figures", "--to=html5", "--standalone", "--mathml",
                "--embed-resources", f"--resource-path={_DOCS_DIR}", f"--css={_PDFS_DIR / 'print.css'}",
                f"--metadata=pagetitle:{title}", "--metadata=lang:en-US", f"--output={page}",
            ],
            input=text, text=True, encoding="utf-8", check=True,
        )  # fmt: skip
        html = page.read_text(encoding="utf-8")
        page.write_text(re.sub(_FLOW_PATTERN, '<mi class="flow">\u1e41</mi>', html), encoding="utf-8")
        subprocess.run(
            [
                browser, "--headless", *root_options, "--disable-gpu", "--no-pdf-header-footer",
                f"--print-to-pdf={output}", page.as_uri(),
            ],
            check=True, stderr=subprocess.DEVNULL,
        )  # fmt: skip
    return output


def main() -> None:
    """Creates the PDFs."""
    browser = find_browser()
    for name in sys.argv[1:] or list_papers():
        print(create_pdf(name, browser))


if __name__ == "__main__":
    main()
