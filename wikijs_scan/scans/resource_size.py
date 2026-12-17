"""检查资源大小：只读数据库中的字节数，不读取媒体内容。

流程：遍历全部资源，验证大小元数据是非负整数，按最后一个后缀（忽略大小写）
选择 max_bytes_by_extension 中的阈值，未配置或无后缀时使用 max_bytes。
默认全局阈值为 1 MiB（1,048,576 字节），等于阈值合法，大于阈值失败。
大小缺失或无效同样失败，不能将未知大小当作零；日志仅列异常资源。
"""

from pathlib import PurePosixPath
import re

from ..models import ScanContext, ScanResult
from ._validation import validate_keys


DEFAULT_MAX_BYTES = 1_048_576


def validate_options(options: dict) -> None:
    validate_keys(options, {"max_bytes", "max_bytes_by_extension"})
    limit = options.get("max_bytes", DEFAULT_MAX_BYTES)
    if type(limit) is not int or limit < 0:
        raise ValueError("max_bytes 必须是非负整数，单位为字节")
    extensions = options.get("max_bytes_by_extension", {})
    if not isinstance(extensions, dict):
        raise ValueError("max_bytes_by_extension 必须是后缀名称到字节上限的 JSON 对象")
    seen = set()
    for extension, limit in extensions.items():
        if not isinstance(extension, str) or not re.fullmatch(r"[A-Za-z0-9]+", extension):
            raise ValueError("max_bytes_by_extension 的后缀名称必须只含英文字母或数字，不带点号")
        normalized = extension.lower()
        if normalized in seen:
            raise ValueError(f"max_bytes_by_extension 存在重复后缀（忽略大小写）：{extension}")
        seen.add(normalized)
        if type(limit) is not int or limit < 0:
            raise ValueError(f"max_bytes_by_extension.{extension} 必须是非负整数，单位为字节")


def run(context: ScanContext, options: dict) -> ScanResult:
    validate_options(options)
    default_limit = options.get("max_bytes", DEFAULT_MAX_BYTES)
    extension_limits = {
        extension.lower(): limit
        for extension, limit in options.get("max_bytes_by_extension", {}).items()
    }
    errors = []
    for asset in sorted(context.snapshot.assets, key=lambda item: item.path):
        extension = PurePosixPath(asset.path).suffix.lstrip(".").lower()
        limit = extension_limits.get(extension, default_limit)
        if type(asset.size) is not int or asset.size < 0:
            errors.append(f"{asset.path}：资源大小缺失或无效（{asset.size!r}）")
        elif asset.size > limit:
            errors.append(f"{asset.path}：{asset.size} 字节，超过阈值 {limit} 字节")
    return ScanResult(not errors, "\n".join(errors))
