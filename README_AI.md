# README (AI)

面向个人写作规范的 **Wiki.js 3.5.0 数据库扫描工具**。
只读加载页面原始 Markdown、目录、资源元数据及资源二进制内容；扫描本身不导出文件树，导出由 `tools/` 中的独立工具完成。
各 scan 独立返回结果，由入口按配置顺序执行并统一写日志。

要求 Python 3.11+、PostgreSQL 18；数据库只有一个站点，内容语言为 `en`，页面全部为 Markdown，
所有资源的完整二进制内容都保存在数据库的 `assets.data` 中。
不符合这些前提或目录数据不完整时，程序明确失败，不把未扫描的数据当作正常结果。

## 安装与运行

```bash
python -m pip install -r requirements.txt
```

编辑本目录的 `config.json`，将 `global.database` 设置为恢复后的数据库连接信息。
示例默认地址为 `127.0.0.1:55432`、数据库 `wiki`、用户 `wikijs`；密码需要填写备份中原有的密码。
`global.database.schema` 默认是 `wiki`，须与原 Wiki.js 配置的 `db.schema` 一致。
`dbname` 是数据库名，`schema` 是该数据库内存放表的命名空间，两者可以不同。
例如原库的表在 `public` 下，就将 `schema` 改为 `public`；自定义名称按原样填写。
这个默认值对应 [Wiki.js 3.5.0 的示例配置](https://github.com/requarks/wiki/blob/3.5.0/config.sample.yml#L16-L24)。

同一台机器上使用本工具恢复的数据库时，连接配置示例为：

```json
"database": {
  "host": "127.0.0.1",
  "port": 55432,
  "dbname": "wiki",
  "schema": "wiki",
  "user": "wikijs",
  "password": "备份数据库原来的密码",
  "connect_timeout": 10,
  "statement_timeout_ms": 30000,
  "sslmode": "prefer"
}
```

数据库在另一台机器上时，`host` 填那台机器的可访问地址，`port` 填实际开放的端口。
已恢复成功的数据库只需修改连接配置，无须重新恢复备份。

```bash
python main.py
```

`main.py` 不接收业务参数，始终读取脚本旁的 `config.json`，从其他工作目录运行也一样。
控制台逐项输出 `scan_id：成功/失败` 和总结果；详细内容写入
`logs/<Unix纳秒时间戳>.txt`。每次运行创建新文件，记录起止时间、耗时、扫描结果和失败原因。
各 scan 自身不打印、不写文件。配置或连接失败也会记录日志；日志目录不可写时直接报错。

退出码：`0` 全部成功；`1` 有规则失败、依赖不满足或违反过滤限制；`2` 配置、连接、I/O 或 scan 运行异常。

## 恢复数据库副本

如果已经有可访问的副本数据库，直接配置连接并扫描即可。恢复是一个独立的显式操作：

```bash
python restore_database.py /path/to/wiki-prod_db-data.tar.gz
```

此脚本接收用户现有备份脚本生成的**停库整卷 tar.gz**，从同一个 `config.json` 读取：

| 配置 | 默认值 / 用途 |
|---|---|
| `global.restore.image` | `postgres:18.6-trixie`，与源数据库相同的镜像 |
| `platform` | `linux/amd64`，与源数据库相同架构 |
| `volume_name` | `wiki-prod_db-data` |
| `container_name` | `wikijs-scan-db` |
| `bind_host` | `127.0.0.1`，宿主机端口绑定地址 |
| `host_port` | `55432`，须与 `global.database.port` 相同 |
| `ready_timeout_seconds` | `60`，启动等待时限 |

脚本校验归档、恢复空卷，将卷挂载到 `/var/lib/postgresql`，映射容器的 `5432` 端口，
再通过 `global.database` 中的地址和凭据验证连接。镜像未安装时会下载。只启动数据库，不启动 Wiki.js。

- 归档必须保留 `18/docker/PG_VERSION` 等原始层级、权限及 UID/GID。
- 恢复保留原数据库名、用户名和密码。修改 `POSTGRES_*` 初始化变量不会修改恢复库；本脚本也不修改凭据。
- 目标容器已存在、卷被容器使用或卷非空时，拒绝覆盖。
- 仅支持普通 local Docker 卷与普通文件/目录归档；不支持通过链接安排的外部 tablespace/WAL。
- 恢复失败时保留已创建的数据，便于排查，不自动删除或清空卷。
- 如果需要从其他机器连接，将 `bind_host` 设置为目标宿主机的绑定地址，并让 `database.host` 指向可连接的宿主机地址。

备份格式依据：[现有备份脚本](https://raw.githubusercontent.com/GZhonghui/Tools/refs/heads/main/Wikijs/backup_wikijs_volume.sh)。

## 辅助工具

`tools/` 下是独立的只读工具，与 `main.py` 读取同一个 `config.json`，不运行 scan，也不写日志。
快照加载与扫描相同：一次只读事务，包含全部资源二进制内容，前提不满足时同样明确失败。
脚本可以从任意工作目录运行。退出码：`0` 成功，`2` 配置、连接或 I/O 失败，`130` 被中断。

工具与扫描一样按 **Wiki.js 3.5.0** 编写，共用同一个数据库加载器（3.5.0 的读取依据见“数据与边界”）。
两个工具已在由 3.5.0 全部 45 个迁移建出的 PG18 数据库上实际运行过。
导出布局依据：[存储布局](https://github.com/requarks/wiki/blob/3.5.0/backend/helpers/storageFiles.ts)。

### 列出文件树

```bash
python tools/list_tree.py > tree.txt
```

按层级输出全部目录（含空目录）、页面和资源，每个文件附字节数与 SHA-256，末尾汇总数量和总字节数：

```text
/
├── guides/
│   ├── images/
│   │   └── a.png  10240 B  sha256:e96760a8…
│   └── intro.md  26 B  sha256:2a8b1367…
└── guides.md  22 B  sha256:cf3e155d…
```

页面字节是 `pages.content` 的 UTF-8 编码，与导出的 `.md` 文件逐字节相同；资源字节是 `assets.data` 的原始内容。
同一目录内按名称排序，目录 `a/` 与同名页面 `a.md` 相邻。
本 wiki 禁用 live notes（见 `PLAN.md`），正常不会有 `/n/`；若出现，其中的图片作为普通资源照常列出和导出。

### 导出内容

```bash
python tools/export_wiki.py                    # 资源内容以 0 占位
python tools/export_wiki.py --include-assets   # 资源完整导出
python tools/export_wiki.py -o /path/to/wiki.zip
```

- 按 Wiki 原有结构导出为 zip。归档顶层是与 zip 同名（去掉 `.zip`）的文件夹，空目录也保留。
- 页面写为 `<路径>.md`，始终导出完整正文。布局与 3.5.0 磁盘/git 存储目标相同（页面 `<路径>.md`，资源 `<目录>/<文件名>`），
  但不加站点/语言前缀，不把 `home` 映射为 `README.md`，也不添加 YAML front matter：`.md` 内容就是 `pages.content` 原文。
- `--include-assets` 默认关闭。关闭时资源文件名称和位置不变，内容只有一个字节 `0`；打开后写入完整二进制内容。
  无论是否打开，加载快照时都会读取资源内容。
- 默认输出 `exports/wiki-<Unix纳秒时间戳>.zip`，`-o` 必须以 `.zip` 结尾。
  目标已存在时拒绝覆盖；写入失败或中断时删除未完成的 zip。
- 3.5.0 只允许页面与目录同名（导出为 `a.md` 与 `a/`，不冲突），资源不会与目录同名。
  若数据中仍出现文件与目录同名（如资源 `/a` 与目录 `/a/`），无法放进同一个文件夹，导出明确失败。

新增工具时，在 `tools/` 新建脚本，开头参照现有脚本处理导入路径；
用 `common.run_tool(action)` 加载快照并输出 `action` 返回的文本，需要文件视图时使用 `common.wiki_tree(snapshot)`。

## 配置组织

配置分为 `global` 与 `scans`。完整默认配置见 [config.json](config.json)。

`global` 包含数据库连接、恢复参数、`scan_order`、`IMAGES_DIR`、`DOCS_DIR` 和 `external_prefixes`。
目录设置是**单级名称**，不带 `/`，默认分别为 `images`、`docs`。
数据库配置支持 `host`、`port`、`dbname`、`schema`（默认 `wiki`）、`user`、`password`、`sslmode`、
`connect_timeout`（秒）和 `statement_timeout_ms`（每条查询的超时毫秒数）。

每个 scan 的配置形状相同，例如：

```json
{
  "enabled": true,
  "depends_on": ["reference_format"],
  "filter": {
    "enabled": false,
    "prefixes": ["/draft/"]
  },
  "options": {}
}
```

- `scan_order` 决定顺序，`enabled` 决定是否执行；未进入顺序列表的项不执行。
- `depends_on` 是本项执行前必须成功完成的 scan ID。默认依赖见下表。
- 不自动排序、不检查依赖环。前置禁用、失败或尚未执行，本项记失败并跳过；其他项继续。
- 各配置、选项和正则会先验证。未知字段、重复 JSON 键、错误类型会报错。
- 不同 scan 的 options 独立；引用的公共路径规则放在 global，保证前后项解释一致。

## 十二个 scan case

| ID | 规则与失败条件 | 允许过滤 | 默认前置 |
|---|---|---|---|
| `inventory` | 统计目录、空目录、各后缀数量；空目录或无后缀文件失败 | 否 | — |
| `resource_location` | 图片必须直接在 images 下，其他资源直接在 docs 下 | 是 | — |
| `resource_size` | 资源超过对应后缀的大小上限时失败；未单独配置则使用 `max_bytes`，默认 1 MiB | 否 | — |
| `duplicate_md5` | 多个资源的二进制内容具有相同 MD5 时失败，列出摘要和各组全部路径 | 否 | — |
| `naming` | 页面/目录 title 等于末级名称，且名称只含 `[a-z0-9-]+` | 是 | — |
| `forbidden_patterns` | 原始页面全文命中配置中的正则即失败 | 否 | — |
| `reference_format` | 引用格式错误、block 相对路径、自引用或 block 解析失败 | 否 | `inventory` |
| `reference_targets` | 引用目标在当前视图中不存在即失败 | 是 | `reference_format` |
| `orphan_files` | 任意页面或资源入链数为零即失败 | 是 | `reference_format` |
| `connectivity` | 所有文件不属于恰好一个弱连通分量即失败 | 是 | `reference_format` |
| `folder_index` | 文件夹缺少同路径页面即失败，末级 images/docs 除外 | 是 | — |
| `resource_folders` | images/docs 重复、相互嵌套，或其下存在子文件夹时失败 | 否 | — |

禁用过滤的集合定义在 `main.py`。对这些项打开 `filter.enabled`，该项会失败并记录配置原因，后续继续。

选项：

- `resource_location.options.image_extensions`：默认 `png, svg, jpg, jpeg, gif, webp`；不带点，忽略扩展名大小写。
- `resource_size.options.max_bytes`：全局大小上限，默认 `1048576` 字节（1 MiB）。
- `resource_size.options.max_bytes_by_extension`：后缀名到大小上限的对象，默认 `{}`；未单独配置的后缀和无后缀资源使用 `max_bytes`。
  键不带点号，只含英文字母或数字，匹配忽略大小写；同时配置 `png` 和 `PNG` 等重复后缀会报错。
  按最后一个后缀匹配，例如 `archive.tar.gz` 使用 `gz` 的上限。
  所有上限均为非负整数字节数，允许 `0`；等于上限允许，超过上限的日志会列出实际采用的阈值。
  资源缺少有效大小时明确失败。
- `forbidden_patterns.options.patterns`：Python 正则字符串数组，默认 `DOKU2MD_REVIEW` 与 `\[\[[\s\S]*?\]\]`。
  JSON 中反斜杠需双写，示例已在默认配置中。默认大小写敏感，扫描包含代码块和注释的原始全文，报告行列及有限预览。
- 其他项的 `options` 为 `{}`。

例如，将 `resource_size` 的 `options` 设置为：

```json
{
  "max_bytes": 1048576,
  "max_bytes_by_extension": {
    "pdf": 10485760,
    "png": 524288
  }
}
```

此时 PDF 上限为 10 MiB，PNG 上限为 512 KiB，其余资源仍使用 1 MiB 上限。

`duplicate_md5` 按资源二进制内容计算 MD5 并判重。
相同 MD5 的资源作为疑似重复项报告；同样大小但 MD5 不同的资源通过此项检查。
判重不依赖大小元数据，大小阈值仍由 `resource_size` 独立检查。
空二进制内容是合法的空文件，多个空文件具有相同 MD5，也会被报告为重复。
页面不参与资源判重。
根目录 `/` 不算文件夹。文件后缀按最后一个点判断，`.tar.gz` 归入 `.gz`。
`/a.md` 是 `/a/` 的同名页面，不是它的内部文件；`/a/` 没有实际子项时仍是空目录。

## 过滤语义

所有过滤默认关闭。开启后使用**区分大小写的纯前缀匹配**，没有 glob 或正则：

- `/home` 会过滤 `/home.md`、`/home/`、`/home/topic.md`、`/homepage.md`。
- `/home/` 会过滤该目录及其内容，不过滤 `/home.md`。
- `*` 没有通配含义；递归排除目录应写 `/home/`，不要写 `/home/*`。

每项从完整只读快照生成自己的视图，互不影响。被过滤的页面、资源、目录相当于不存在，
被过滤页面的出链也消失。保留页面指向被过滤文件时，存在性扫描会失败。
这不是“只免除某个报错”：例如过滤 `/home.md` 也会删除它对其他文件的引用。

## 引用解析规则

只解析四类来源：Markdown `[]()`、`![]()`、`block-gallery` 和 `block-links-grid` 的 `url`。
普通代码块、行内代码、注释、HTML 属性、引用式链接和自动链接不参与提取。
图片按 Wiki.js 的 `markdown-it-imsize` 支持尺寸后缀 `![alt](/a.png =100x200)`，宽或高可省略其一，标题写在尺寸之前；
编辑器调整图片大小时会写出这种形式。尺寸前没有空格时（`/a.png=100x200`）后缀属于地址本身，与 Wiki.js 一致。
gallery/grid 内的数据代码块必须解析；优先使用首个代码块，支持 fenced 与缩进形式。
grid 使用安全 YAML 解析，非空但格式错误、不是列表或缺少字符串 `url` 都会报错。
空 grid 或空列表表示没有引用。暂不扫描 grid 的其他资源字段。
block 打开标记的下一行若恰好是 `---`，到容器内下一个 `---` 为止是 MDC 的 YAML 属性，不属于正文，其中内容不产生引用；
links-grid 没有代码块时也从属性之后读取 YAML。与 Wiki.js 3.5.0 一致，属性只在这个位置识别，
容器内其他位置的 `---` 仍按 Markdown 解析（3.0.2 会把容器内任意位置的 `---` 当作属性）。

路径遵循本项目的个人规范：

1. 将 `/_files/` 替换为 `/`。这里只替换字符串前缀。
2. 以 `global.external_prefixes` 中任意字符串开头的引用跳过，默认 `http`、`mailto`。
3. 去掉查询参数和锚点；剩余空地址属于自引用，失败。URL 路径转义在去参数之后解码。
4. 普通链接（`[]()` / grid）无后缀时补 `.md`；图片和 gallery 不补。
5. `/` 从 Wiki 根解析；`./` 从来源页面父目录解析，block 内禁止相对路径。
   裸路径和直接以 `../` 开头的路径不合规范。
6. 归一化之后，目标等于来源页面属于自引用，失败。格式 scan 不查询目标是否存在。

例如 `[下载](/_files/docs/manual)` **按要求匹配 `/docs/manual.md`**。
`![](/_files/images/pic.png)` 匹配 `/images/pic.png`。
`[标题](#section)` 与显式指向自己页面的链接都会失败。

后续三项分别使用自己的视图检查目标、零入链和弱连通：

- 自引用已经由前置项拒绝，外链不计入图。
- 不存在的目标不会生成虚构节点；所有现存页面与资源都作为节点，包括完全没有引用的文件。
- 弱连通忽略边方向，允许环；两个页面引用同一资源也会连接起来。
- 空图有零个连通分量，因此连通性扫描失败；只有一个文件的图则有一个分量。
- 零入链和弱连通是独立规则，后两项不依赖目标存在性扫描成功。

## 数据与边界

数据库适配使用显式列选择，在一个 `READ ONLY / REPEATABLE READ` 事务中加载
`global.database.schema` 指定的 `sites`、`pages`、`tree`、`assets`。schema 名按 SQL 标识符安全引用，
不依赖连接的 `search_path`，也不会在目标表缺失时自动改读其他 schema。
遇到表不存在错误时，检查数据库名和 schema 是否与恢复的原库一致。
页面正文来自 `pages.content`，目录由 tree 显式记录构建，
`folderPath` 的每级十六进制编码先还原为 UTF-8。页面路径统一追加逻辑 `.md` 后缀。
资源二进制内容来自 `assets.data`，保存在内存快照的 `Asset.content` 中，用于计算 MD5。
页面与资源按 `tree.tree` 的 `page` / `asset` 类型及对应的 `pages` / `assets` 记录区分，不按文件后缀推断。
MD5 判重仅包含数据库中实际登记为 `asset` 的资源；页面不参与。
资源的 `data` 缺失、为 `NULL` 或不是二进制时，快照加载明确失败；空二进制内容不属于缺失。
只读账号需要上述查询列的 `SELECT` 权限，其中包括 `assets.data`；不读取 `assets.preview`。
完整二进制内容会增加数据库传输量和内存占用，运行时应为全部资源内容预留内存。

该工具以数据库中的完整资源内容为数据来源，不访问文件缓存或外部存储，
也不扫描页面历史、权限可见性或 HTML 编辑器内容。Markdown lint 按方案暂不实现。

已对照 Wiki.js 3.5.0 的源码与迁移确认：

- 上述四张表中用到的列名与类型与 3.0.2 相同；3.5.0 新增的 `pages.isEditLocked` 与扫描无关。
- `tree.folderPath` 是逐级 UTF-8 十六进制编码的 ltree，根目录条目为空 ltree；页面、资源与各自的 tree 行共用 id。
- 新建页面、资源或目录时会显式创建全部祖先目录；Markdown 页面（含可视化编辑器写的页面）的 `contentType` 都是 `markdown`。
- `assets.data` 只在数据库是该类文件的存储目标时写入，其他存储目标下为 `NULL`，此时快照加载失败。
- 3.5.0 要求 PostgreSQL 17 及以上；恢复使用的 PG18 镜像满足要求。
- gallery、links-grid 组件以及 `markdown-it` 15.0.3、`markdown-it-mdc` 0.2.12 与 3.0.2 相同；
  渲染器中影响引用提取的变化只有上面的 YAML 属性位置。`markdown-it-imsize` 两版相同，尺寸语法已与其 JS 实现逐例对照。
  新增的简写引用式链接、裸 URL 反斜杠处理不影响提取，因为引用式链接和自动链接本就不提取。
- 本 wiki 禁用 live notes（见 `PLAN.md`），正常不会有其图片。3.5.0 把它们存为隐藏目录 `/n/` 下的普通资源；
  若出现，扫描不作特殊处理，会按资源位置、入链等规则照常报告。

### 与 Wiki.js 3.5.0 渲染的已知差异

以下两处与 Wiki.js 3.5.0 的实际渲染不同，在 3.0.2 时已经存在。
2026-12-17 决定暂不修改：当前目标只是兼容 3.5.0。除非某个扫描结果确实由它们导致，否则不要顺手修复。

1. **开头的 `---…---` 按 front matter 跳过。** Wiki.js 3.5.0 的渲染器和 `markdown-it-mdc` 都不处理 front matter，
   `pages.content` 正常也不含 front matter（只有磁盘/git 存储写出的文件才有）。
   因此这一段在 Wiki.js 中作为正文渲染，其中的链接是真实链接，扫描却不提取。
   修复方式：去掉 `parse_markdown` 中的 front matter 跳过（保留 BOM 与换行统一），并调整相关测试。
2. **以链接开头的脚注定义被漏掉。** `[^1]: [来源](/x)` 被 CommonMark 解析为引用式链接定义，`/x` 不提取；
   `[^1]: 见 [来源](/x)` 不受影响。Wiki.js 启用了 `markdown-it-footnote`，会把它渲染为链接。
   修复方式：引入 `mdit-py-plugins` 的脚注规则（0.8.0 兼容 `markdown-it-py` 4.x），需要新增依赖。

已核对、没有差异：站点默认 `allowHTML: true`，与扫描的 HTML 设定一致；
`markdown-it-expand-tabs` 只在显示代码块时展开 Tab，不影响解析。

实现依据：[数据库 schema](https://github.com/requarks/wiki/blob/3.5.0/backend/db/schema.ts)、
[目录编码](https://github.com/requarks/wiki/blob/3.5.0/backend/helpers/common.ts)、
[渲染器](https://github.com/requarks/wiki/blob/3.5.0/frontend/src/renderers/markdown.js)、
[gallery](https://github.com/requarks/wiki/blob/3.5.0/blocks/block-gallery/component.js)、
[links-grid](https://github.com/requarks/wiki/blob/3.5.0/blocks/block-links-grid/component.js)。
正文提取参考该版本的渲染行为，路径规范以本项目定义为准。

## 结构与扩展

```text
/
├── main.py
├── restore_database.py
├── config.json
├── requirements.txt
├── README.md                   # 给人看的简介
├── README_AI.md                # 本文件
├── AGENTS.md                   # AI Agent 的仓库约定（文档归属）
├── CLAUDE.md                   # 只导入 AGENTS.md，供 Claude Code 自动加载
├── PLAN.md                     # 需求方案，AI 不编辑
├── DESIGN.md
├── wikijs_scan/
│   ├── models.py / database.py / filtering.py
│   ├── markdown.py / references.py
│   ├── config.py / registry.py / runner.py
│   ├── restore.py
│   └── scans/                  # 每项一个模块
├── tools/                      # 独立只读工具
│   ├── common.py
│   ├── list_tree.py
│   └── export_wiki.py
└── tests/
```

新增 scan：

1. 在 `wikijs_scan/scans/` 新建模块，模块头注释写清范围、流程和成败条件。
2. 实现 `validate_options(options)` 和 `run(context, options) -> ScanResult`。
   使用 `context.snapshot` 与 `context.settings`，只返回 `ScanResult(success, log_text)`，不执行数据库或输出操作。
3. 在 `registry.py` 注册由小写字母和下划线组成的稳定 ID。
4. 在 `config.json` 添加配置、顺序与依赖。如果规则禁止过滤，将 ID 加入 `main.py` 的集合。
5. 增加能验证规则边界的测试。不要让 scan 互相调用或依赖另一个 scan 的中间状态。

详细设计见 [DESIGN.md](DESIGN.md)。旧 `wikijs_check` 包和磁盘目录 CLI 已移除。

## 验证

常规测试不连接 Docker 或真实数据库：

```bash
python -m unittest discover -s tests
```

可选的真实 PostgreSQL 验证：

```bash
python tests/integration_postgres.py
```

此测试只创建随机命名的测试容器和卷，使用官方 PG18 镜像，验证真实 SQL、
`wiki` 与自定义 schema、允许读取资源 `data` 但禁止读取 `preview` 的账号权限、
全部 scan、停库备份与恢复后的快照一致性。
结束后清理本次测试资源；不使用 `config.json` 中的数据库连接，不接触已有数据库。

Wiki.js 3.5.0 兼容性于 2026-12-17 手动验证，未纳入自动测试：

- 在 PG18 中依次执行 Wiki.js 3.5.0 自带的全部 45 个迁移，得到真实 schema，再按 3.5.0 的写入方式填入数据。
  `main.py` 的 12 项全部通过，`tools/` 的两个工具输出正确。
- 数据中包含紧跟 block 打开标记的 YAML 属性，属性里放了一个指向不存在页面的链接；改动前的解析器会误报 `reference_targets`。
- 图片尺寸语法用 `markdown-it` 15.0.3 加 Wiki.js 的 imsize 模块逐例对照 28 个用例，结果与 Python 实现一致。
