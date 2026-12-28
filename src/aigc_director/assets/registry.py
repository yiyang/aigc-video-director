"""按 SHA-256 内容寻址的素材注册表：天然去重、可回溯、可校验完整性。"""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path
from typing import Any

from aigc_director.domain.enums import AssetKind
from aigc_director.domain.errors import AssetError
from aigc_director.domain.models import Asset

MIME_BY_EXT = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".mp4": "video/mp4",
    ".srt": "application/x-subrip",
    ".json": "application/json",
    ".md": "text/markdown",
}


class AssetRegistry:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def store_bytes(
        self,
        data: bytes,
        kind: AssetKind,
        ext: str = ".bin",
        metadata: dict[str, Any] | None = None,
        width: int | None = None,
        height: int | None = None,
    ) -> Asset:
        if not data:
            raise AssetError("不能登记空素材")
        digest = hashlib.sha256(data).hexdigest()
        ext = ext if ext.startswith(".") else f".{ext}"
        target = self.root / kind.value / digest[:2] / f"{digest}{ext}"
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_suffix(target.suffix + ".tmp")
            tmp.write_bytes(data)
            tmp.replace(target)
        return Asset(
            digest=digest,
            kind=kind,
            path=str(target),
            size_bytes=len(data),
            mime=MIME_BY_EXT.get(ext.lower(), "application/octet-stream"),
            width=width,
            height=height,
            metadata=metadata or {},
        )

    def store_file(
        self,
        path: str | Path,
        kind: AssetKind,
        metadata: dict[str, Any] | None = None,
        width: int | None = None,
        height: int | None = None,
    ) -> Asset:
        src = Path(path)
        if not src.is_file():
            raise AssetError(f"素材文件不存在: {src}")
        return self.store_bytes(
            src.read_bytes(),
            kind=kind,
            ext=src.suffix,
            metadata=metadata,
            width=width,
            height=height,
        )

    def verify(self, asset: Asset) -> bool:
        path = Path(asset.path)
        return path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == asset.digest

    def copy_to(self, asset: Asset, destination: str | Path) -> Path:
        if not self.verify(asset):
            raise AssetError(f"素材校验失败，可能已被修改: {asset.digest}")
        dst = Path(destination)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(asset.path, dst)
        return dst
