"""Keep the previous export readable until its replacement is ready."""

from collections.abc import Iterator
from contextlib import contextmanager
from os import fsdecode
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image


def source_paths(*sources: str | Path | Image.Image | None) -> tuple[Path, ...]:
    """Retain the source location even when save_image runs in a different directory."""
    paths = []
    for source in sources:
        if isinstance(source, Image.Image):
            paths.extend(getattr(source, "_thumbcraft_sources", ()))
            source = getattr(source, "filename", None)
        if source:
            paths.append(Path(fsdecode(source)).absolute())
    return tuple(dict.fromkeys(paths))


def with_sources(result: Image.Image, *sources: str | Path | Image.Image | None) -> Image.Image:
    # Keep this on the in-memory image, separate from Pillow's exportable info.
    result._thumbcraft_sources = source_paths(*sources)
    return result


def check_output(destination: Path, sources: tuple[Path, ...] = ()) -> None:
    if destination.is_symlink() or (destination.exists() and not destination.is_file()):
        raise ValueError(f"Choose a regular output file: {destination}")
    if destination.is_file():
        for source in sources:
            if source.is_file() and destination.samefile(source):
                raise ValueError(f"Choose an output different from the input images: {destination}")


@contextmanager
def staged_output(destination: Path, *, sources: tuple[Path, ...] = ()) -> Iterator[Path]:
    """Preserve the extension for encoders and keep rename on one filesystem."""
    destination.parent.mkdir(exist_ok=True, parents=True)
    check_output(destination, sources)
    with TemporaryDirectory(prefix=".thumbcraft-", dir=destination.parent) as directory:
        staged = Path(directory) / destination.name
        yield staged
        if not staged.is_file() or not staged.stat().st_size:
            raise RuntimeError(f"No data produced for {destination.name}")
        check_output(destination, sources)
        if destination.is_file():
            staged.chmod(destination.stat().st_mode & 0o777)
        staged.replace(destination)
