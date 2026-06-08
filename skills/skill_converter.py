"""Skill: Convert any document (PDF, DOCX, PPTX…) to clean Markdown.

Uses Microsoft's MarkItDown engine under the hood. Designed to be stateless
and reusable: just instantiate once and call execute() for each file.

    from skills.skill_converter import DocumentConversionSkill

    skill = DocumentConversionSkill()
    markdown_text = skill.execute("invoices/Q1.pdf")
    skill.execute_batch(Path("pdfs/"), Path("markdowns/"))
"""

from __future__ import annotations

import logging
from pathlib import Path

logger = logging.getLogger(__name__)

try:
    from tqdm import tqdm as _tqdm
except ImportError:
    def _tqdm(it, **_):  # type: ignore[misc]
        return it


class DocumentConversionSkill:
    """Converts documents to Markdown using MarkItDown.

    Args:
        skip_existing: When True (default), skip files whose .md output is
            already newer than the source file (idempotent re-runs).
    """

    def __init__(self, skip_existing: bool = True) -> None:
        self.skip_existing = skip_existing
        self._engine = None  # lazy-loaded on first use

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def execute(self, input_path: str | Path) -> str:
        """Convert a single file and return the Markdown text.

        Raises:
            FileNotFoundError: if input_path does not exist.
            RuntimeError: if MarkItDown fails to convert the file.
        """
        path = Path(input_path)
        if not path.exists():
            raise FileNotFoundError(f"File not found: {path}")
        try:
            result = self._engine_instance().convert(str(path))
            return result.text_content
        except Exception as exc:
            raise RuntimeError(f"Conversion failed for '{path.name}': {exc}") from exc

    def execute_and_save(
        self, input_path: str | Path, output_dir: str | Path
    ) -> Path | None:
        """Convert a single file and write the .md to output_dir.

        Returns the output Path on success, None on failure (error is logged,
        not raised — so batch processing can continue).
        """
        input_path = Path(input_path)
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        md_path = output_dir / (input_path.stem + ".md")

        if self.skip_existing and self._is_fresh(input_path, md_path):
            logger.debug("Skipping (cached): %s", input_path.name)
            return md_path

        try:
            text = self.execute(input_path)
            md_path.write_text(text, encoding="utf-8")
            logger.info("Converted: %s → %s", input_path.name, md_path.name)
            return md_path
        except Exception as exc:  # noqa: BLE001 - tolerant batch processing
            logger.error("%s", exc)
            return None

    def execute_batch(
        self,
        input_dir: str | Path,
        output_dir: str | Path,
        glob: str = "*.pdf",
    ) -> tuple[list[Path], list[str]]:
        """Convert all matching files in input_dir.

        Returns:
            (successful_md_paths, failed_filenames)
        """
        input_dir = Path(input_dir)
        files = sorted(input_dir.glob(glob))
        if not files:
            logger.warning("No files matched '%s' in %s", glob, input_dir)
            return [], []

        ok, failed = [], []
        for f in _tqdm(files, desc=f"Converting {glob} → MD", unit="file"):
            result = self.execute_and_save(f, output_dir)
            if result:
                ok.append(result)
            else:
                failed.append(f.name)

        logger.info(
            "Batch done: %d converted, %d cached/skipped, %d failed.",
            sum(1 for p in ok if not self._is_fresh(input_dir / p.name.replace(".md", ".pdf"), p)),
            len(ok) - len(failed),
            len(failed),
        )
        return ok, failed

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _engine_instance(self):
        if self._engine is None:
            from markitdown import MarkItDown  # deferred import
            self._engine = MarkItDown()
        return self._engine

    @staticmethod
    def _is_fresh(source: Path, output: Path) -> bool:
        return output.exists() and output.stat().st_mtime >= source.stat().st_mtime
