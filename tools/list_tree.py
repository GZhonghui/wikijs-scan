#!/usr/bin/env python3
"""列出 Wiki 文件树：python tools/list_tree.py > tree.txt

从项目根目录的 config.json 读取数据库连接，只读加载一次快照，按层级输出全部目录（含空目录）、
页面（.md）和资源文件；每个文件附字节数和 SHA-256。同一目录内按名称排序，
因此目录 a/ 与其同名页面 a.md 相邻。页面字节是 pages.content 的 UTF-8 编码，
与 export_wiki.py 导出的 .md 文件一致；资源字节是 assets.data 的原始内容。
结果写到标准输出，末尾附目录、页面、资源数量与文件总字节数。退出码同 common.run_tool。
"""

import argparse
from collections import defaultdict
import hashlib
from pathlib import Path
import sys

if __name__ == "__main__" and not __package__:
    # 以 python tools/list_tree.py 直接运行时，让项目根目录中的 tools 与 wikijs_scan 包可导入。
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.common import WikiFile, run_tool, wiki_tree
from wikijs_scan.models import Snapshot


def _split(path: str) -> tuple[str, str]:
    """把 /a/b.md 或 /a/b/ 拆成父目录 /a/ 与末级名称 b.md 或 b。"""
    parent, _, name = path.rstrip("/").rpartition("/")
    return parent + "/", name


def render_tree(snapshot: Snapshot) -> str:
    tree = wiki_tree(snapshot)
    children: dict[str, list[tuple[str, str, WikiFile | None]]] = defaultdict(list)
    for folder in tree.folders:
        parent, name = _split(folder)
        children[parent].append((name, folder, None))
    for item in tree.files:
        parent, name = _split(item.path)
        children[parent].append((name, item.path, item))

    lines = ["/"]

    def walk(directory: str, prefix: str) -> None:
        # 同名时目录排在文件前；名称不同时按名称排序。
        entries = sorted(children.get(directory, ()), key=lambda entry: (entry[0], entry[2] is not None))
        for index, (name, path, item) in enumerate(entries):
            last = index == len(entries) - 1
            branch = "└── " if last else "├── "
            if item is None:
                lines.append(f"{prefix}{branch}{name}/")
                walk(path, prefix + ("    " if last else "│   "))
            else:
                digest = hashlib.sha256(item.content).hexdigest()
                lines.append(f"{prefix}{branch}{name}  {len(item.content)} B  sha256:{digest}")

    walk("/", "")
    pages = sum(item.is_page for item in tree.files)
    total = sum(len(item.content) for item in tree.files)
    lines.append("")
    lines.append(f"目录 {len(tree.folders)} 个，页面 {pages} 个，资源 {len(tree.files) - pages} 个，"
                 f"文件合计 {total} 字节")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="列出 Wiki 文件树，每个文件附字节数与 SHA-256")
    parser.parse_args(argv)
    return run_tool(render_tree)


if __name__ == "__main__":
    raise SystemExit(main())
