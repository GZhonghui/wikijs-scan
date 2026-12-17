"""非引用 scan 的行为测试：以需求中的正反例验证边界，不访问数据库。"""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import unittest

from wikijs_scan.models import Asset, Folder, GlobalSettings, Page, ScanContext, Snapshot
from wikijs_scan.scans import (
    duplicate_md5,
    folder_index,
    forbidden_patterns,
    inventory,
    naming,
    resource_folders,
    resource_location,
    resource_size,
)


def context(*, pages=(), assets=(), folders=(), settings=None):
    return ScanContext(
        Snapshot(pages=tuple(pages), assets=tuple(assets), folders=tuple(folders)),
        settings or GlobalSettings(),
    )


class InventoryTests(unittest.TestCase):
    def test_counts_last_suffix_case_insensitively_without_listing_normal_files(self):
        result = inventory.run(context(
            pages=[Page("/home.md", "home", "")],
            assets=[Asset("/images/one.PNG", 1), Asset("/images/two.png", 2), Asset("/docs/a.tar.gz", 3)],
            folders=[Folder("/images/", "images"), Folder("/docs/", "docs")],
        ), {})
        self.assertTrue(result.success)
        self.assertIn("文件夹数量：2", result.log_text)
        self.assertIn("空文件夹数量：0", result.log_text)
        self.assertIn(".png：2", result.log_text)
        self.assertIn(".gz：1", result.log_text)
        self.assertNotIn("/images/one.PNG", result.log_text)

    def test_empty_child_is_reported_but_its_parent_is_not_empty(self):
        result = inventory.run(context(folders=[
            Folder("/a/", "a"), Folder("/a/empty/", "empty"),
        ]), {})
        self.assertFalse(result.success)
        self.assertIn("空文件夹数量：1", result.log_text)
        self.assertIn("\n/a/empty/", result.log_text)
        self.assertNotIn("\n/a/\n", result.log_text)

    def test_extensionless_files_fail_even_without_empty_folders(self):
        result = inventory.run(context(assets=[Asset("/readme", 4), Asset("/.hidden", 5)]), {})
        self.assertFalse(result.success)
        self.assertIn("无后缀：2", result.log_text)
        self.assertIn("/readme", result.log_text)
        self.assertIn("/.hidden", result.log_text)

    def test_empty_snapshot_does_not_invent_root_folder(self):
        result = inventory.run(context(), {})
        self.assertTrue(result.success)
        self.assertIn("文件夹数量：0", result.log_text)


class ResourceLocationTests(unittest.TestCase):
    def test_direct_parent_and_full_directory_name_are_required(self):
        result = resource_location.run(context(
            pages=[Page("/arbitrary/page.md", "page", "")],
            assets=[
                Asset("/a/images/good.PNG", 1),
                Asset("/a/docs/good.pdf", 2),
                Asset("/a/images/sub/bad.png", 3),
                Asset("/a/myimages/bad.jpg", 4),
                Asset("/a/images/bad.pdf", 5),
            ],
        ), {})
        self.assertFalse(result.success)
        self.assertIn("/a/images/sub/bad.png", result.log_text)
        self.assertIn("/a/myimages/bad.jpg", result.log_text)
        self.assertIn("/a/images/bad.pdf", result.log_text)
        self.assertNotIn("good", result.log_text)
        self.assertNotIn("page.md", result.log_text)

    def test_custom_directories_and_extension_list(self):
        result = resource_location.run(context(
            assets=[Asset("/a/pictures/a.AVIF", 1), Asset("/a/files/b.png", 2)],
            settings=GlobalSettings(images_dir="pictures", docs_dir="files"),
        ), {"image_extensions": ["AVIF"]})
        self.assertTrue(result.success)
        self.assertEqual(result.log_text, "")

    def test_invalid_extension_list_is_rejected(self):
        for value in ("png", [".png"], [""], [7], ["a/b"]):
            with self.subTest(value=value), self.assertRaises(ValueError):
                resource_location.validate_options({"image_extensions": value})


class ResourceSizeTests(unittest.TestCase):
    def test_boundary_equal_is_allowed_and_only_larger_asset_is_reported(self):
        result = resource_size.run(context(
            pages=[Page("/large.md", "large", "x" * 100)],
            assets=[Asset("/equal.bin", 10), Asset("/large.bin", 11), Asset("/empty.bin", 0)],
        ), {"max_bytes": 10})
        self.assertFalse(result.success)
        self.assertIn("/large.bin", result.log_text)
        self.assertIn("11 字节", result.log_text)
        self.assertNotIn("/equal.bin", result.log_text)
        self.assertNotIn("/empty.bin", result.log_text)
        self.assertNotIn("/large.md", result.log_text)

    def test_default_is_one_mebibyte(self):
        result = resource_size.run(context(assets=[Asset("/limit.bin", 1_048_576)]), {})
        self.assertTrue(result.success)

    def test_extension_limits_can_raise_or_lower_global_limit(self):
        result = resource_size.run(context(
            pages=[Page("/large.md", "large", "x" * 100)],
            assets=[
                Asset("/equal.pdf", 20), Asset("/large.pdf", 21),
                Asset("/equal.png", 5), Asset("/large.png", 6),
            ],
        ), {"max_bytes": 10, "max_bytes_by_extension": {"pdf": 20, "png": 5}})
        self.assertFalse(result.success)
        self.assertEqual(result.log_text.splitlines(), [
            "/large.pdf：21 字节，超过阈值 20 字节",
            "/large.png：6 字节，超过阈值 5 字节",
        ])

    def test_unconfigured_and_extensionless_files_use_global_limit(self):
        result = resource_size.run(context(assets=[
            Asset("/equal.bin", 10), Asset("/large.bin", 11),
            Asset("/directory.pdf/readme", 11), Asset("/.hidden", 11),
            Asset("/large.pdf", 11),
        ]), {"max_bytes": 10, "max_bytes_by_extension": {"pdf": 20}})
        self.assertFalse(result.success)
        self.assertEqual(result.log_text.splitlines(), [
            "/.hidden：11 字节，超过阈值 10 字节",
            "/directory.pdf/readme：11 字节，超过阈值 10 字节",
            "/large.bin：11 字节，超过阈值 10 字节",
        ])

    def test_extension_matching_ignores_case_and_uses_last_suffix(self):
        result = resource_size.run(context(assets=[
            Asset("/photo.PnG", 20), Asset("/other.png", 20),
            Asset("/archive.tar.GZ", 30), Asset("/large.tar.gz", 31),
        ]), {"max_bytes": 1, "max_bytes_by_extension": {"PNG": 20, "gz": 30, "tar": 2}})
        self.assertFalse(result.success)
        self.assertEqual(result.log_text, "/large.tar.gz：31 字节，超过阈值 30 字节")

    def test_extension_override_keeps_default_global_limit_when_omitted(self):
        result = resource_size.run(context(assets=[
            Asset("/large.pdf", 2_097_152), Asset("/equal.bin", 1_048_576),
            Asset("/large.bin", 1_048_577),
        ]), {"max_bytes_by_extension": {"pdf": 2_097_152}})
        self.assertFalse(result.success)
        self.assertEqual(result.log_text, "/large.bin：1048577 字节，超过阈值 1048576 字节")

    def test_zero_limits_allow_only_empty_files(self):
        cases = (
            ({"max_bytes": 10, "max_bytes_by_extension": {"bin": 0}}, "/full.bin"),
            ({"max_bytes": 0, "max_bytes_by_extension": {"bin": 10}}, "/full.txt"),
        )
        for options, rejected in cases:
            with self.subTest(options=options):
                result = resource_size.run(context(assets=[
                    Asset("/empty.bin", 0), Asset("/full.bin", 1),
                    Asset("/empty.txt", 0), Asset("/full.txt", 1),
                ]), options)
                self.assertFalse(result.success)
                self.assertEqual(result.log_text, f"{rejected}：1 字节，超过阈值 0 字节")

    def test_missing_or_invalid_size_never_passes_as_zero(self):
        for options in ({}, {"max_bytes_by_extension": {"bin": 100}}):
            with self.subTest(options=options):
                result = resource_size.run(context(assets=[
                    Asset("/missing.bin", None), Asset("/negative.bin", -1), Asset("/bool.bin", True),
                ]), options)
                self.assertFalse(result.success)
                for path in ("/missing.bin", "/negative.bin", "/bool.bin"):
                    self.assertIn(path, result.log_text)

    def test_invalid_threshold_is_rejected(self):
        for value in (-1, True, 0.5, "10", None):
            for options in ({"max_bytes": value}, {"max_bytes_by_extension": {"png": value}}):
                with self.subTest(options=options), self.assertRaises(ValueError):
                    resource_size.validate_options(options)

    def test_extension_limits_require_an_object(self):
        for value in (None, [], ["png"], "png", 10, True):
            with self.subTest(value=value), self.assertRaises(ValueError):
                resource_size.validate_options({"max_bytes_by_extension": value})

    def test_extension_keys_must_be_single_suffixes_without_dots(self):
        for extension in ("", ".png", "tar.gz", " png", "png ", "a/b", "a\\b", "*", 1, None):
            with self.subTest(extension=extension), self.assertRaises(ValueError):
                resource_size.validate_options({"max_bytes_by_extension": {extension: 10}})

    def test_case_insensitive_duplicate_extension_limits_are_rejected(self):
        for limits in ({"png": 10, "PNG": 20}, {"png": 10, "PNG": 10}):
            with self.subTest(limits=limits), self.assertRaises(ValueError):
                resource_size.validate_options({"max_bytes_by_extension": limits})


class DuplicateContentTests(unittest.TestCase):
    def test_same_content_is_grouped_regardless_of_names_or_types(self):
        result = duplicate_md5.run(context(assets=[
            Asset("/b.jpg", 3, b"abc"), Asset("/a.pdf", 3, b"abc"),
            Asset("/c.bin", 3, b"abc"), Asset("/unique.png", 3, b"xyz"),
        ]), {})
        self.assertFalse(result.success)
        self.assertIn("MD5 900150983cd24fb0d6963f7d28e17f72（3 个资源）", result.log_text)
        self.assertIn("/a.pdf\n/b.jpg\n/c.bin", result.log_text)
        self.assertNotIn("/unique.png", result.log_text)

    def test_same_size_with_different_content_is_silent(self):
        result = duplicate_md5.run(context(assets=[
            Asset("/a.bin", 1, b"a"), Asset("/b.bin", 1, b"b"),
        ]), {})
        self.assertTrue(result.success)
        self.assertEqual(result.log_text, "")

    def test_hashes_raw_binary_without_text_decoding(self):
        result = duplicate_md5.run(context(assets=[
            Asset("/a.bin", 2, b"\x00\xff"), Asset("/b.bin", 2, b"\x00\xff"),
            Asset("/different.bin", 2, b"\xff\x00"),
        ]), {})
        self.assertFalse(result.success)
        self.assertIn("/a.bin\n/b.bin", result.log_text)
        self.assertNotIn("/different.bin", result.log_text)

    def test_empty_files_form_a_valid_duplicate_group(self):
        result = duplicate_md5.run(context(assets=[
            Asset("/zero-a.txt", 0, b""), Asset("/zero-b.bin", 0, b""),
        ]), {})
        self.assertFalse(result.success)
        self.assertEqual(result.log_text,
                         "MD5 d41d8cd98f00b204e9800998ecf8427e（2 个资源）：\n/zero-a.txt\n/zero-b.bin")

    def test_missing_or_invalid_content_is_not_treated_as_empty(self):
        result = duplicate_md5.run(context(assets=[
            Asset("/missing.bin", 0), Asset("/invalid.bin", 3, "abc"),
            Asset("/zero.bin", 0, b""),
        ]), {})
        self.assertFalse(result.success)
        self.assertIn("/missing.bin：资源二进制内容缺失或无效", result.log_text)
        self.assertIn("/invalid.bin：资源二进制内容缺失或无效", result.log_text)
        self.assertNotIn("/zero.bin", result.log_text)
        self.assertNotIn("abc", result.log_text)
        self.assertNotIn("（2 个资源）", result.log_text)

    def test_size_metadata_does_not_hide_duplicate_content(self):
        result = duplicate_md5.run(context(assets=[
            Asset("/missing-size.bin", None, b"abc"), Asset("/wrong-size.bin", 100, b"abc"),
        ]), {})
        self.assertFalse(result.success)
        self.assertIn("MD5 900150983cd24fb0d6963f7d28e17f72（2 个资源）", result.log_text)
        self.assertIn("/missing-size.bin\n/wrong-size.bin", result.log_text)

    def test_pages_do_not_participate_in_resource_duplicates(self):
        result = duplicate_md5.run(context(
            pages=[Page("/a.md", "a", "abc"), Page("/b.md", "b", "abc")],
            assets=[Asset("/upload.md", 3, b"abc")],
        ), {})
        self.assertTrue(result.success)
        self.assertEqual(result.log_text, "")

    def test_group_and_path_order_does_not_depend_on_input_order(self):
        assets = [Asset("/z.bin", 0, b""), Asset("/b.bin", 3, b"abc"),
                  Asset("/y.bin", 0, b""), Asset("/a.bin", 3, b"abc")]
        first = duplicate_md5.run(context(assets=assets), {})
        second = duplicate_md5.run(context(assets=reversed(assets)), {})
        self.assertEqual(first, second)
        self.assertIn("/a.bin\n/b.bin", first.log_text)
        self.assertIn("/y.bin\n/z.bin", first.log_text)


class NamingTests(unittest.TestCase):
    def test_valid_page_and_folder_names_with_resources_ignored(self):
        result = naming.run(context(
            pages=[Page("/a/hello-c2.md", "hello-c2", "")],
            folders=[Folder("/a/", "a"), Folder("/a/hello-c2/", "hello-c2")],
            assets=[Asset("/资源_图片.PNG", 1)],
        ), {})
        self.assertTrue(result.success)
        self.assertEqual(result.log_text, "")

    def test_title_mismatch_and_disallowed_characters_are_all_reported(self):
        result = naming.run(context(
            pages=[
                Page("/hello.md", "other", ""),
                Page("/Upper.md", "Upper", ""),
                Page("/hello_world.md", "hello_world", ""),
                Page("/hello.v1.md", "hello.v1", ""),
            ],
            folders=[Folder("/目录/", "目录"), Folder("/valid/", "")],
        ), {})
        self.assertFalse(result.success)
        for path in ("/hello.md", "/Upper.md", "/hello_world.md", "/hello.v1.md", "/目录/", "/valid/"):
            self.assertIn(path, result.log_text)


class ForbiddenPatternsTests(unittest.TestCase):
    def test_default_rules_scan_code_and_comments_case_sensitively(self):
        content = "doku2md_review\n```\nDOKU2MD_REVIEW\n```\n<!-- [[todo]] -->\n"
        result = forbidden_patterns.run(context(pages=[Page("/a.md", "a", content)]), {})
        self.assertFalse(result.success)
        self.assertIn("/a.md:3:1", result.log_text)
        self.assertIn("/a.md:5:6", result.log_text)
        self.assertNotIn("/a.md:1:", result.log_text)

    def test_multiline_match_reports_start_line_and_handles_all_newline_styles(self):
        content = "first\r\nsecond\r[[one\ntwo]]"
        result = forbidden_patterns.run(context(pages=[Page("/a.md", "a", content)]), {})
        self.assertFalse(result.success)
        self.assertIn("/a.md:3:1", result.log_text)
        self.assertIn("[[one\\ntwo]]", result.log_text)

    def test_custom_patterns_find_all_matches_with_bounded_preview(self):
        content = "ABC ABC\n" + "x" * 200
        result = forbidden_patterns.run(context(pages=[Page("/a.md", "a", content)]), {
            "patterns": ["ABC", "x+"],
        })
        self.assertFalse(result.success)
        self.assertEqual(len(result.log_text.splitlines()), 3)
        self.assertIn("/a.md:1:1", result.log_text)
        self.assertIn("/a.md:1:5", result.log_text)
        self.assertIn("共 200 个字符", result.log_text)
        self.assertNotIn("x" * 161, result.log_text)

    def test_no_matches_and_explicit_empty_rule_list_succeed_silently(self):
        for content, options in (("ordinary text", {}), ("[[allowed]]", {"patterns": []})):
            with self.subTest(content=content):
                result = forbidden_patterns.run(context(pages=[Page("/a.md", "a", content)]), options)
                self.assertTrue(result.success)
                self.assertEqual(result.log_text, "")

    def test_invalid_pattern_configuration_is_rejected_before_scanning(self):
        for value in (["["], [""], [7], "abc"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                forbidden_patterns.validate_options({"patterns": value})


class FolderIndexTests(unittest.TestCase):
    def test_exact_resource_directory_names_are_exempt(self):
        result = folder_index.run(context(
            pages=[Page("/a.md", "a", ""), Page("/a/b.md", "b", "")],
            folders=[
                Folder("/a/", "a"), Folder("/a/b/", "b"),
                Folder("/a/images/", "images"), Folder("/a/docs/", "docs"),
                Folder("/a/myimages/", "myimages"),
            ],
        ), {})
        self.assertFalse(result.success)
        self.assertIn("/a/myimages/：缺少对应页面 /a/myimages.md", result.log_text)
        self.assertEqual(len(result.log_text.splitlines()), 1)

    def test_asset_with_md_suffix_does_not_replace_page(self):
        result = folder_index.run(context(
            assets=[Asset("/a.md", 10)], folders=[Folder("/a/", "a")],
        ), {})
        self.assertFalse(result.success)
        self.assertIn("/a.md", result.log_text)

    def test_custom_directory_names_are_used(self):
        result = folder_index.run(context(
            folders=[Folder("/pictures/", "pictures"), Folder("/files/", "files")],
            settings=GlobalSettings(images_dir="pictures", docs_dir="files"),
        ), {})
        self.assertTrue(result.success)
        self.assertEqual(result.log_text, "")


class ResourceFoldersTests(unittest.TestCase):
    def test_special_directory_may_only_be_the_last_segment_once(self):
        result = resource_folders.run(context(folders=[
            Folder("/a/", "a"), Folder("/a/images/", "images"), Folder("/a/docs/", "docs"),
            Folder("/a/images/sub/", "sub"), Folder("/a/images/docs/", "docs"),
            Folder("/images/images/", "images"), Folder("/a/myimages/sub/", "sub"),
        ]), {})
        self.assertFalse(result.success)
        for path in ("/a/images/sub/", "/a/images/docs/", "/images/images/"):
            self.assertIn(path, result.log_text)
        self.assertEqual(len(result.log_text.splitlines()), 3)

    def test_custom_names_are_compared_as_complete_segments(self):
        result = resource_folders.run(context(
            folders=[Folder("/a/pics/", "pics"), Folder("/a/mypics/sub/", "sub")],
            settings=GlobalSettings(images_dir="pics", docs_dir="files"),
        ), {})
        self.assertTrue(result.success)
        self.assertEqual(result.log_text, "")


class ModuleContractTests(unittest.TestCase):
    MODULES = (
        inventory, resource_location, resource_size, duplicate_md5,
        naming, forbidden_patterns, folder_index, resource_folders,
    )

    def test_unknown_options_and_wrong_container_types_are_rejected(self):
        for module in self.MODULES:
            for options in ({"typo": True}, [], None):
                with self.subTest(module=module.__name__, options=options), self.assertRaises(ValueError):
                    module.validate_options(options)

    def test_scans_are_silent_and_do_not_modify_shared_snapshot(self):
        scan_context = context(
            pages=[Page("/home.md", "home", "DOKU2MD_REVIEW")],
            assets=[Asset("/images/a.png", 1, b"a"), Asset("/images/b.png", 1, b"a")],
            folders=[Folder("/images/", "images")],
        )
        before = repr(scan_context)
        output = StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            for module in self.MODULES:
                module.run(scan_context, {})
        self.assertEqual(output.getvalue(), "")
        self.assertEqual(repr(scan_context), before)


if __name__ == "__main__":
    unittest.main()
