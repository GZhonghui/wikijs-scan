"""tools/ 下的文件树与导出工具：只替换数据库加载边界，验证输出内容与归档结构。"""

import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from tools import common, export_wiki, list_tree
from wikijs_scan.models import Asset, Folder, Page, Snapshot


PROJECT = Path(__file__).resolve().parents[1]
PHOTO = b"\x89PNG\x00\xff" + b"x" * 10


def sample():
    return Snapshot(
        pages=(Page("/guides.md", "guides", "[intro](/guides/intro)\n"),
               Page("/guides/intro.md", "intro", "# 介绍\n"),
               Page("/empty-page.md", "empty-page", "")),
        assets=(Asset("/guides/images/photo.png", len(PHOTO), PHOTO),),
        folders=(Folder("/empty/", "empty"), Folder("/guides/", "guides"),
                 Folder("/guides/images/", "images")),
    )


def sha(data):
    return hashlib.sha256(data).hexdigest()


class WikiTreeTests(unittest.TestCase):
    def test_pages_are_utf8_and_missing_ancestors_are_added(self):
        snapshot = Snapshot(pages=(Page("/a/b/c.md", "c", "中文"),),
                            assets=(Asset("/a/d.png", 1, b"\x00"),))
        tree = common.wiki_tree(snapshot)
        self.assertEqual(tree.folders, ("/a/", "/a/b/"))
        self.assertEqual([(item.path, item.is_page, item.content) for item in tree.files],
                         [("/a/b/c.md", True, "中文".encode("utf-8")), ("/a/d.png", False, b"\x00")])

    def test_unsafe_paths_and_assets_without_content_are_rejected(self):
        for snapshot in (Snapshot(pages=(Page("/../x.md", "x", ""),)),
                         Snapshot(folders=(Folder("/a//", "a"),)),
                         Snapshot(assets=(Asset("relative.png", 0, b""),)),
                         Snapshot(assets=(Asset("/a.png", 0),))):
            with self.subTest(snapshot=snapshot), self.assertRaises(ValueError):
                common.wiki_tree(snapshot)


class ListTreeTests(unittest.TestCase):
    def test_tree_lists_folders_files_sizes_and_sha256(self):
        intro = "# 介绍\n".encode("utf-8")
        link = b"[intro](/guides/intro)\n"
        expected = "\n".join([
            "/",
            "├── empty/",
            f"├── empty-page.md  0 B  sha256:{sha(b'')}",
            "├── guides/",
            "│   ├── images/",
            f"│   │   └── photo.png  {len(PHOTO)} B  sha256:{sha(PHOTO)}",
            f"│   └── intro.md  {len(intro)} B  sha256:{sha(intro)}",
            f"└── guides.md  {len(link)} B  sha256:{sha(link)}",
            "",
            f"目录 3 个，页面 3 个，资源 1 个，文件合计 {len(PHOTO) + len(intro) + len(link)} 字节",
        ])
        self.assertEqual(list_tree.render_tree(sample()), expected)

    def test_empty_wiki_is_only_the_root(self):
        self.assertEqual(list_tree.render_tree(Snapshot()),
                         "/\n\n目录 0 个，页面 0 个，资源 0 个，文件合计 0 字节")


class WikiJs350RowsTests(unittest.TestCase):
    """按 Wiki.js 3.5.0 的写入方式构造数据库行，经真实加载器转换后再生成文件树与导出。

    根目录条目的 folderPath 为空 ltree，目录名逐级 UTF-8 十六进制编码，页面和资源与 tree 行共用 id；
    页面可以与目录同名；live notes 图片是隐藏目录 n 下的普通资源。
    """

    NOTE_IMAGE = "n/3f1c2b9e-0000-4000-8000-000000000000.png"

    def snapshot(self):
        from wikijs_scan.database import snapshot_from_rows

        pages, tree, assets = [], [], []

        def entry(row_id, kind, path):
            parent, _, name = path.rpartition("/")
            label = ".".join(part.encode("utf-8").hex() for part in parent.split("/") if part)
            tree.append({"id": row_id, "folder_path": label, "file_name": name, "kind": kind,
                         "locale": "en", "title": name})

        for index, folder in enumerate(("guides", "资料", "资料/images", "n")):
            entry(f"folder-{index}", "folder", folder)
        for index, (path, content) in enumerate((("guides", "# guides\r\n"), ("资料/笔记", None))):
            entry(f"page-{index}", "page", path)
            pages.append({"id": f"page-{index}", "path": path, "title": path.rpartition("/")[2],
                          "content": content, "content_type": "markdown", "locale": "en"})
        for index, (path, data) in enumerate((("资料/images/空.png", b""), (self.NOTE_IMAGE, b"\x89PNG"))):
            entry(f"asset-{index}", "asset", path)
            assets.append({"id": f"asset-{index}", "file_name": path.rpartition("/")[2],
                           "file_size": len(data), "data": data})
        return snapshot_from_rows(pages, tree, assets)

    def test_tree_from_350_rows(self):
        note = self.NOTE_IMAGE.rpartition("/")[2]
        self.assertEqual(list_tree.render_tree(self.snapshot()), "\n".join([
            "/",
            "├── guides/",
            f"├── guides.md  10 B  sha256:{sha(b'# guides' + bytes([13, 10]))}",
            "├── n/",
            f"│   └── {note}  4 B  sha256:{sha(bytes([0x89]) + b'PNG')}",
            "└── 资料/",
            "    ├── images/",
            f"    │   └── 空.png  0 B  sha256:{sha(b'')}",
            f"    └── 笔记.md  0 B  sha256:{sha(b'')}",
            "",
            "目录 4 个，页面 2 个，资源 2 个，文件合计 14 字节",
        ]))

    def test_export_from_350_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "wiki.zip"
            export_wiki.write_archive(self.snapshot(), output, include_assets=False)
            with zipfile.ZipFile(output) as archive:
                files = {info.filename: archive.read(info) for info in archive.infolist()}
        self.assertEqual(files, {
            "wiki/": b"", "wiki/guides/": b"", "wiki/n/": b"", "wiki/资料/": b"", "wiki/资料/images/": b"",
            "wiki/guides.md": b"# guides\r\n", "wiki/资料/笔记.md": b"",
            "wiki/资料/images/空.png": b"0", f"wiki/{self.NOTE_IMAGE}": b"0",
        })


class ExportArchiveTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.output = self.directory / "nested" / "wiki-test.zip"

    def read(self):
        with zipfile.ZipFile(self.output) as archive:
            self.assertIsNone(archive.testzip())
            return {info.filename: archive.read(info) for info in archive.infolist()}

    def test_default_keeps_asset_names_with_placeholder_and_pages_in_full(self):
        summary = export_wiki.write_archive(sample(), self.output, include_assets=False)
        self.assertEqual(self.read(), {
            "wiki-test/": b"", "wiki-test/empty/": b"", "wiki-test/guides/": b"",
            "wiki-test/guides/images/": b"",
            "wiki-test/empty-page.md": b"",
            "wiki-test/guides.md": b"[intro](/guides/intro)\n",
            "wiki-test/guides/intro.md": "# 介绍\n".encode("utf-8"),
            "wiki-test/guides/images/photo.png": b"0",
        })
        self.assertIn("资源 1 个（内容以 0 占位）", summary)
        self.assertIn(str(self.output.resolve()), summary)

    def test_full_export_matches_tree_listing(self):
        export_wiki.write_archive(sample(), self.output, include_assets=True)
        listing = list_tree.render_tree(sample())
        files = {name: data for name, data in self.read().items() if not name.endswith("/")}
        self.assertEqual(files["wiki-test/guides/images/photo.png"], PHOTO)
        for name, data in files.items():
            with self.subTest(name=name):
                self.assertIn(f"{name.rpartition('/')[2]}  {len(data)} B  sha256:{sha(data)}", listing)

    def test_directories_are_marked_as_directories(self):
        export_wiki.write_archive(sample(), self.output, include_assets=False)
        with zipfile.ZipFile(self.output) as archive:
            self.assertTrue(archive.getinfo("wiki-test/empty/").is_dir())
            self.assertFalse(archive.getinfo("wiki-test/guides.md").is_dir())
            archive.extractall(self.directory / "extracted")
        self.assertTrue((self.directory / "extracted" / "wiki-test" / "empty").is_dir())

    def test_existing_output_is_never_overwritten(self):
        self.output.parent.mkdir()
        self.output.write_bytes(b"keep")
        with self.assertRaises(FileExistsError):
            export_wiki.write_archive(sample(), self.output, include_assets=False)
        self.assertEqual(self.output.read_bytes(), b"keep")

    def test_failed_write_removes_partial_archive(self):
        with patch.object(zipfile.ZipFile, "writestr", side_effect=OSError("disk full")), \
                self.assertRaises(OSError):
            export_wiki.write_archive(sample(), self.output, include_assets=False)
        self.assertFalse(self.output.exists())

    def test_file_and_folder_with_same_name_is_rejected_before_writing(self):
        snapshot = Snapshot(assets=(Asset("/guides", 0, b""),), folders=(Folder("/guides/", "guides"),))
        with self.assertRaises(ValueError):
            export_wiki.write_archive(snapshot, self.output, include_assets=False)
        self.assertFalse(self.output.exists())


class CommandLineTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.config = json.loads((PROJECT / "config.json").read_text(encoding="utf-8"))
        self.stdout, self.stderr = io.StringIO(), io.StringIO()

    def run_main(self, module, argv, snapshot=None, error=None):
        config_path = self.directory / "config.json"
        config_path.write_text(json.dumps(self.config), encoding="utf-8")
        with patch.object(common, "CONFIG_PATH", config_path), \
                patch("wikijs_scan.database.load_snapshot", return_value=snapshot, side_effect=error) as load, \
                patch("sys.stdout", self.stdout), patch("sys.stderr", self.stderr):
            code = module.main(argv)
        return code, load

    def test_list_tree_prints_to_stdout(self):
        code, load = self.run_main(list_tree, [], sample())
        self.assertEqual(code, 0)
        load.assert_called_once()
        self.assertTrue(self.stdout.getvalue().startswith("/\n├── empty/\n"))
        self.assertEqual(self.stderr.getvalue(), "")

    def test_export_switch_defaults_to_placeholder(self):
        for argv, photo in (([], b"0"), (["--include-assets"], PHOTO)):
            output = self.directory / f"export-{len(argv)}.zip"
            code, _ = self.run_main(export_wiki, [*argv, "-o", str(output)], sample())
            with self.subTest(argv=argv), zipfile.ZipFile(output) as archive:
                self.assertEqual(code, 0)
                self.assertEqual(archive.read(f"export-{len(argv)}/guides/images/photo.png"), photo)

    def test_existing_output_fails_before_database_access(self):
        output = self.directory / "exists.zip"
        output.write_bytes(b"keep")
        code, load = self.run_main(export_wiki, ["-o", str(output)], sample())
        self.assertEqual(code, 2)
        load.assert_not_called()
        self.assertEqual(output.read_bytes(), b"keep")
        self.assertIn("不覆盖", self.stderr.getvalue())

    def test_output_must_be_zip(self):
        for name in ("wiki.tar.gz", "wiki", ".zip"):
            with self.subTest(name=name), self.assertRaises(SystemExit) as raised:
                self.run_main(export_wiki, ["-o", str(self.directory / name)], sample())
            self.assertEqual(raised.exception.code, 2)

    def test_database_errors_hide_password(self):
        self.config["global"]["database"]["password"] = "tool-secret"
        for module, argv in ((list_tree, []), (export_wiki, ["-o", str(self.directory / "x.zip")])):
            with self.subTest(module=module.__name__):
                code, _ = self.run_main(module, argv, error=ValueError("failure tool-secret"))
                self.assertEqual(code, 2)
                self.assertIn("failure ***", self.stderr.getvalue())
                self.assertNotIn("tool-secret", self.stdout.getvalue() + self.stderr.getvalue())
        self.assertFalse((self.directory / "x.zip").exists())

    def test_scripts_run_directly_from_any_directory(self):
        for script in ("list_tree.py", "export_wiki.py"):
            with self.subTest(script=script):
                result = subprocess.run([sys.executable, str(PROJECT / "tools" / script), "--help"],
                                        cwd=self.directory, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
