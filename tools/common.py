"""tools/ 下各工具的公共部分：读取配置、只读加载快照，并把快照映射为文件树。

工具与扫描一样按 Wiki.js 3.5.0 编写。从项目根目录的 config.json 读取 global.database，
经扫描共用的 wikijs_scan.database 只读加载一次快照（3.5.0 的读取依据见该模块）；
不修改数据库，也不运行任何 scan。

文件树路径与扫描器的逻辑路径一致：页面为数据库路径加 .md，资源保留原文件名，目录以 / 结尾，
根目录 / 不算目录。这与 3.5.0 磁盘/git 存储目标的布局相同（pageRelPath 为 <path>.md，
assetRelPath 为 <目录>/<文件名>），只是不加站点/语言前缀，也不把 home 映射为 README。
页面文件内容是 pages.content 原文的 UTF-8 编码，不像存储目标那样添加 YAML front matter；
资源文件内容是 assets.data 的原始字节。本 wiki 禁用 live notes；若出现其图片（隐藏目录 /n/ 下的普通资源），
同样列出和导出。
数据库中每级目录都有显式记录；这里仍补全文件与目录的全部祖先目录，保证没有条目从树中丢失。

依据（Wiki.js 3.5.0）：
github.com/requarks/wiki/blob/3.5.0/backend/db/schema.ts
github.com/requarks/wiki/blob/3.5.0/backend/helpers/common.ts（encodeTreeLabel、NOTE_IMAGES_FOLDER）
github.com/requarks/wiki/blob/3.5.0/backend/helpers/storageFiles.ts（pageRelPath、assetRelPath）
github.com/requarks/wiki/blob/3.5.0/backend/models/tree.ts、models/pages.ts、models/assets.ts
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
import sys
from typing import TextIO

from wikijs_scan.models import Snapshot


PROJECT_DIRECTORY = Path(__file__).resolve().parents[1]
CONFIG_PATH = PROJECT_DIRECTORY / "config.json"


@dataclass(frozen=True)
class WikiFile:
    path: str
    is_page: bool
    content: bytes = field(repr=False)


@dataclass(frozen=True)
class WikiTree:
    folders: tuple[str, ...]
    files: tuple[WikiFile, ...]


def _check_path(path: str, *, folder: bool) -> None:
    # 数据库层已拒绝这些名称；导出会把路径写进归档，因此这里再检查一次，避免越出导出目录。
    body = path[1:-1] if folder else path[1:]
    if (not path.startswith("/") or folder != path.endswith("/")
            or any(part in {"", ".", ".."} for part in body.split("/"))
            or "\\" in path or "\x00" in path):
        raise ValueError(f"无法放进文件树的路径：{path!r}")


def _ancestors(path: str) -> list[str]:
    """返回 /a/b/c.md 或 /a/b/c/ 的祖先目录 /a/、/a/b/，不含根目录。"""
    parts = path.strip("/").split("/")[:-1]
    return ["/" + "/".join(parts[:index]) + "/" for index in range(1, len(parts) + 1)]


def wiki_tree(snapshot: Snapshot) -> WikiTree:
    files = [WikiFile(page.path, True, page.content.encode("utf-8")) for page in snapshot.pages]
    for asset in snapshot.assets:
        if not isinstance(asset.content, bytes):
            raise ValueError(f"资源缺少二进制内容：{asset.path}")
        files.append(WikiFile(asset.path, False, asset.content))
    folders = {folder.path for folder in snapshot.folders}
    for path in list(folders):
        _check_path(path, folder=True)
        folders.update(_ancestors(path))
    for item in files:
        _check_path(item.path, folder=False)
        folders.update(_ancestors(item.path))
    return WikiTree(tuple(sorted(folders)), tuple(sorted(files, key=lambda item: item.path)))


def run_tool(action: Callable[[Snapshot], str], *,
             stdout: TextIO | None = None, stderr: TextIO | None = None) -> int:
    """加载快照后执行 action 并输出其返回文本。退出码：0 成功，2 配置/连接/I/O 失败，130 中断。"""
    stdout = sys.stdout if stdout is None else stdout
    stderr = sys.stderr if stderr is None else stderr
    password = ""
    try:
        from wikijs_scan.config import load_config
        from wikijs_scan.database import load_snapshot

        configuration = load_config(CONFIG_PATH)
        password = configuration.database["password"]
        snapshot = load_snapshot(configuration.database)
        print(action(snapshot), file=stdout)
    except (ValueError, OSError, ModuleNotFoundError) as exc:
        # 连接错误可能带 DSN，与 main.py 一样在输出前脱敏。
        detail = str(exc).replace(password, "***") if password else str(exc)
        if isinstance(exc, ModuleNotFoundError):
            detail += "；请先运行 python -m pip install -r requirements.txt"
        print(f"失败：{detail}", file=stderr)
        return 2
    except KeyboardInterrupt:
        print("已中断。", file=stderr)
        return 130
    return 0
