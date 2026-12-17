#!/usr/bin/env python3
"""按原目录结构导出 Wiki 内容为 zip：python tools/export_wiki.py [--include-assets] [-o 输出.zip]

从项目根目录的 config.json 读取数据库连接，只读加载一次快照，把全部目录（含空目录）、
页面和资源写入一个 zip。归档顶层是与 zip 同名（去掉 .zip）的文件夹，其下路径与 Wiki 一致，
页面写为 <数据库路径>.md，内容永远是 pages.content 的完整 UTF-8 文本。
资源文件的名称和位置始终保留；默认不导出其内容，每个资源只写入一个字节 "0"，
加 --include-assets 才写入 assets.data 的完整内容。

默认输出 exports/wiki-<Unix纳秒时间戳>.zip（相对项目根目录）。目标已存在时拒绝覆盖；
写入中途失败或中断时删除未完成的 zip。
Wiki.js 3.5.0 只允许页面与目录同名（页面导出为 <名称>.md，不冲突），资源不会与目录同名；
若数据中仍出现文件与目录同名，无法放进同一个文件夹，明确失败。
"""

import argparse
from pathlib import Path
import sys
import time
import zipfile

if __name__ == "__main__" and not __package__:
    # 以 python tools/export_wiki.py 直接运行时，让项目根目录中的 tools 与 wikijs_scan 包可导入。
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.common import PROJECT_DIRECTORY, run_tool, wiki_tree
from wikijs_scan.models import Snapshot


ASSET_PLACEHOLDER = b"0"


def write_archive(snapshot: Snapshot, output: Path, include_assets: bool) -> str:
    tree = wiki_tree(snapshot)
    folders = set(tree.folders)
    for item in tree.files:
        if item.path + "/" in folders:
            raise ValueError(f"文件与目录同名，无法导出为文件夹：{item.path}")

    root = output.name[:-len(".zip")]
    stamp = time.localtime()[:6]
    output.parent.mkdir(parents=True, exist_ok=True)
    stream = output.open("xb")
    try:
        with stream, zipfile.ZipFile(stream, "w") as archive:
            for directory in ("/", *tree.folders):
                info = zipfile.ZipInfo(root + directory, stamp)
                info.CRC = info.compress_size = info.file_size = 0
                info.external_attr = (0o40755 << 16) | 0x10
                archive.mkdir(info)
            for item in tree.files:
                info = zipfile.ZipInfo(root + item.path, stamp)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o100644 << 16
                archive.writestr(info, item.content if item.is_page or include_assets else ASSET_PLACEHOLDER)
    except BaseException:
        output.unlink(missing_ok=True)
        raise

    pages = sum(item.is_page for item in tree.files)
    asset_mode = "完整内容" if include_assets else "内容以 0 占位"
    return (f"已导出：{output.resolve()}（{output.stat().st_size} 字节）\n"
            f"目录 {len(tree.folders)} 个，页面 {pages} 个（完整内容），"
            f"资源 {len(tree.files) - pages} 个（{asset_mode}）")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="按原目录结构把 Wiki 内容导出为 zip")
    parser.add_argument("--include-assets", action="store_true",
                        help="导出资源文件的完整内容；默认关闭，资源文件只写入占位内容 0")
    parser.add_argument("-o", "--output", type=Path,
                        help="输出 zip 路径；默认 exports/wiki-<Unix纳秒时间戳>.zip")
    args = parser.parse_args(argv)
    output = args.output or PROJECT_DIRECTORY / "exports" / f"wiki-{time.time_ns()}.zip"
    if output.suffix.lower() != ".zip" or output.name[:-len(".zip")] in {".", ".."}:
        parser.error("输出文件名必须以 .zip 结尾")
    if output.exists():
        print(f"失败：输出文件已存在，不覆盖：{output}", file=sys.stderr)
        return 2
    return run_tool(lambda snapshot: write_archive(snapshot, output, args.include_assets))


if __name__ == "__main__":
    raise SystemExit(main())
