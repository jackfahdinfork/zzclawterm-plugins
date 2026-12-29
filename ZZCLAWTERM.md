# ZzClawTerm 原生组件维护记录

组织仓 `jackfahdinfork/zzclawterm-plugins` 是独立产品仓。首轮在 `zzclawterm` 分支集成，基线是 `main` 的 `f00ff6d7a9943c47a711dea722d72f1d13c72c52`。
NyaTerm v2.1.7 锁定 `5ee34927b306d0141d6ca91b5eb9f1bb67df86ab`。逐项核对之后的 6 条提交，保留两次 IronRDP 修复、组件版本更新和三次 SPICE 构建修复，期间协议包未变。

## 依赖和顺序

[native/Cargo.toml](native/Cargo.toml) 与 [锁文件](native/Cargo.lock) 一起提交。源码来自各组织仓的 `zzclawterm` 分支。首次整合只改变 608 个包中 45 个包的 Git 来源，包版本和依赖关系不变。

| 组织仓 | 参考提交 | 固定的完整 revision | 锁定范围 |
|---|---|---|---|
| picky-rs | ded0c69d | `779c82307053a6974892693a7ed08f948950a9e7` | Picky 及三个 ASN.1 包，保留 picky =7.0.1 |
| sspi-rs | 5529a055 | `ec382960cf97cbc7f29ac3e7bfc08c397c37ef3c` | sspi 和 winscard |
| IronRDP | c84db4a6 | `cd8f0c4c5b8c68f42dfd1e06cb3581ae67422f7b` | 3 条工作区依赖、12 条补丁，共 38 个包 |
| vnc-rs | 76c47c31 | `e13511178e9cd0d9d2ecb1c581e9a7071691e1d5` | VNC 助手专用 |

1. 先提供 Picky，再提供 SSPI。Cargo 只采纳消费方根工作区的补丁，升级时同步 SSPI 和这里的四项 Picky 声明。IronRDP、VNC 可独立准备。
2. 四个 revision 都能从组织远端获取后，在干净缓存复验此工作区。首次正常推送产品分支，保留被消费的提交和不可移动的版本标签。修改补丁时先保存旧队列、基线和远端 SHA；依赖库只快进原作者镜像，再用 `git rebase --onto <新基线> <旧基线> zzclawterm` 重放，检查 `git range-diff` 和回归测试。已发布的队列如需重写，使用 `git push --force-with-lease=refs/heads/zzclawterm:<旧远端完整SHA> origin zzclawterm:refs/heads/zzclawterm`。
3. 插件产品仓以后逐项评估 NyaTerm 改动，独立维护发布线。宿主最后固定本仓完整 revision，只链接 `zzclawterm-native-protocol`，解码器保留在独立进程。

## ZzClawTerm 宿主与组件

- 协议包和七个助手统一使用 `zzclawterm-` 前缀，Cargo 输出与组件清单入口一致。Windows 追加 `.exe`。宿主使用 `ZZCLAWTERM_*_HELPER` 指定调试程序；Android 带测试端点的构建禁止打包。
- 只改命名和构建、发布标识，保留各助手的 IPC 版本及原有能力协商。原生组件发布已迁至下述 GitHub Releases 工作流。
- 本次在 Linux x86_64 上用 Rust 1.100.1 验证 8 个包的构建、Clippy 与完整测试。浏览器使用独立 D-Bus 会话、Xvfb 和 `GDK_BACKEND=x11 WEBKIT_DISABLE_DMABUF_RENDERER=1`。Python 打包测试通过，Windows 专用测试未运行。

## 首轮验证

在 `native/` 执行。Linux x86_64 使用 Rust 1.99.1，格式及 Clippy 使用 1.100.0。需要 ALSA、GTK3、WebKitGTK 4.1、libmtp、libusb、FFmpeg 8 开发文件以及 libclang。首次验证仅为当前进程映射 Git URL 到四个本地仓库，以完整 Git revision 编译，未验证 GitHub 空缓存拉取。

```sh
cargo build --locked --workspace
dbus-run-session -- xvfb-run -a cargo test --locked --workspace --all-targets --features zzclawterm-android-helper/test-support -- --test-threads=1
cargo fmt --all -- --check
cargo clippy --locked --workspace --all-targets
python3 -m unittest discover -s scripts/tests
```

- 8 个包构建通过。首次浏览器认证测试在桌面密钥环服务激活时两项超时；改用不自动启动桌面服务的独立 D-Bus 会话和 Xvfb 后，349 项通过，6 项需要真实 SPICE 运行时的测试按原设置忽略。格式和 Clippy 通过。
- Python 79 项通过，1 项仅适用于 Windows MSVC 和预置 FFmpeg。额外用临时锁文件验证来源混用、重复 SSPI 和缺失 winscard 都会被拒绝。
- 实际构建 x86_64 Linux musl 的 VNC 1.0.3 发布二进制，使用 `=0.2.3` 测试未签 ZIP 的入口和清单。解包后 IPC 13 握手、心跳、正常退出通过。未验证正式签名安装、Windows/macOS 运行、真实远程桌面和设备。

## 插件目录

宿主和站点读取组织仓 main 的 `public/v2/plugins.json`，与受保护的签名工作流合并目标一致。开发分支仅提供固定版本的协议依赖。目录为空，未继承原仓的发布者认证；新发布者需单独审核。更新校验工具的仓库、标识和环境变量后，使用 `npm ci --ignore-scripts`、`npm test` 和 `npm run validate` 验证。

## X11 组件 1.1.2

IPC v2 通过固定字段传递托盘、剪贴板、PRIMARY、WGL、DPI 和本机选择的程序路径，
保留私有认证文件、从 `:0` 开始顺序分配的显示编号和进程树回收。主程序复用协议层的参数格式化。
Linux 协议与生命周期测试 76 项通过；Windows 流程对默认和自定义路径分别启动实例。

使用 jackfahdin/ZzXsrv v21.1.16.2 的 Slim 便携包。裁剪由 ZzXsrv 负责，插件工作流
只编译 Helper，下载 ZIP 后校验固定的 SHA-256，解包到 `vcxsrv/`。更新时一并核对
`native/scripts/release/prepare_x11.py` 的版本、构建提交和 ZIP 摘要。离线打包可设置
`ZZCLAWTERM_X11_ARCHIVE`，来源与摘要仍须在签名前通过检查。
恢复所有 IPv4 网卡监听，保留 Xauthority 认证及禁用 IPv6 的启动参数。
验证：Linux 协议及生命周期测试 76 项通过，打包测试 74 项通过、1 项 Windows 专用测试跳过。
Windows 产物由 x11-check 核对 0.0.0.0 监听和认证。

Slim 接入验证：Linux 上用 v21.1.16.2 完整版重新打出的 Slim ZIP 和已有的 Windows
Helper 离线试包，1,349 个运行库文件逐项一致，PE 架构、组件清单及发布来源检查通过。
Python 测试 79 项通过、1 项平台专用测试跳过；两个工作流通过 actionlint。
正式使用的 Slim ZIP 来自 [ZzXsrv 构建 51300303039](https://github.com/jackfahdin/ZzXsrv/actions/runs/51300303039)
（提交 `fb640c4807a7c534fb513f5a911158b886b4086f`），原标签未移动。
从 GitHub Releases 重新下载后已验证 SHA-256 和 1,349 个运行库文件的解包及来源。

### X11 独立签名发布

Windows 验证任务生成未签名包，本地可用 `native/scripts/release/sign_x11.py` 验证单版本签名。正式发布沿用独立的 `x11-ipc2` 标签与专用公钥。

## 官方原生组件 GitHub Releases

- 七个 Helper 各自发布签名索引，X11 沿用其独立标签，其余使用 `native-<组件>`。客户端只需要 GitHub Releases。保留历史版本并按运行库区分 ZIP，避免 Linux 同架构包互相覆盖。
- `zzclawterm` 分支的受保护环境验证宿主范围、完整平台矩阵及构建号，再用项目自己的 Minisign 密钥签名。上传任务不接收私钥，回读版本包后才切换索引。操作和恢复见 [发布说明](native/README.md)。
- 验证：Linux x64 实际构建、打包、签名 VNC 1.0.3，通过宿主验签、解压和清单检查。Python 发布测试 74 项通过、1 项 Windows 测试跳过，覆盖签名、版本冲突、上传重试、索引恢复及重定向；actionlint 检查通过。未发布线上版本。
- Ubuntu 22.04 的系统源缺少 Minisign。原生组件检查、签名和公开回验共用主仓同版本的 Minisign 0.12 安装脚本，校验 SHA-256 后仅放入任务临时目录。Linux 实测下载、校验和签名测试通过，三个工作流通过 actionlint。

### 发布测试隔离

- 测试默认拒绝调用真实 GitHub CLI。模拟中断和重试时，只有索引切换成功才更新一次标题；标题未变时不写入。
- 验证：空的 GitHub CLI 配置下运行 `python3 -m unittest discover -s native/scripts/tests`，79 项通过，3 项因缺少 Minisign 或平台不匹配而跳过。

## Browser 组件 1.3.0

- 基线 `e631cf9`。嵌入式网页原先仅支持 HTTP 认证。增加用户主动触发的表单填入，保留 IPC v2，通过 `origin_bound_login_fill` 协商。旧组件及旧应用仍可正常浏览。
- 新请求只带编号，复用连接已有凭据。原生宿主核对当前 URL，主文档再次检查来源与表单目标；不处理跨站、多个不明确的密码框、注册密码及已被替换的字段，不自动提交或读取表单值。结果只返回编号和固定状态。
- Linux 在 Xvfb 下隔离桌面 D-Bus，运行 `cargo test --locked -p zzclawterm-native-protocol -p zzclawterm-browser-helper -- --test-threads=1`，共 125 项通过，包含 WebKitGTK 真实页面、认证、导航与证书回归。两个包通过 Clippy。Windows GNU 目标对浏览器组件及测试做了交叉编译检查；实际 WebView2 操作需 Windows 环境验证。
- Windows 测试中的浏览器可预先建立连接，接收端又会继承非阻塞模式。认证和页面加载共用回环测试服务，接收连接后显式切回阻塞读写，用 1 秒超时与 8 KiB 上限等待完整请求头。超时或截断时不返回页面。
- 验证：在隔离桌面会话的 Xvfb 下重新通过 125 项协议和浏览器测试；原生工作区格式检查、浏览器所有目标的严格 Clippy、Windows GNU 交叉检查通过。
