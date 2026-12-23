# Official native components

Independent Rust workspace for Android, USB MTP, Browser, X11, Builtin RDP, VNC and SPICE. Each helper has
its own SemVer in Cargo.toml. zzclawterm-native-protocol owns bounded wire contracts;
the application pins it by exact Git revision. No crate depends on the app checkout.
Windows Native RDP remains in ZzClawTerm.

## RDP presentation

RDP IPC 13 supports an optional `frame_update_complete` boolean in `ClientHello`
and `ServerHello.capabilities`. Missing fields mean false. The helper advertises
support, but emits `FrameUpdateComplete { session_id, epoch, sequence }` only when
the application opted in. Legacy applications continue receiving the existing
bitmap packets. New applications receiving an older helper's capabilities can
treat each bitmap as an update boundary.

All bitmap regions for a submission precede its completion message on the pipe.
Completion sequences start at one and increase within an epoch. A connection,
reconnection or framebuffer size change starts a new epoch before new pixels;
requesting a full frame keeps the current epoch. Completion flushes the buffered
writer even while more output is queued. Large regions are split into rows that
fit the existing frame-packet byte limit.

The helper honors the saved GFX request at 32-bit color depth. Other color depths
keep bitmap updates without rewriting the saved request. GFX codec selection and
frame acknowledgments stay inside IronRDP; the decoder runs only in the helper.
The legacy bitmap-codec list is independent of GFX negotiation. Setting
`ZZCLAWTERM_RDP_METRICS=1` adds numeric IPC write/flush and output-queue wait timings
to stderr without logging hosts, accounts, clipboard data or framebuffer pixels.

RDP 1.2.2 supports GNOME remote-login handover through FreeRDP's enhanced
server-redirection header and RDSTLS encrypted-password authentication.
The redirected TLS certificate must exactly match the certificate supplied
by the broker, and configured certificate rejection remains authoritative.
RDSTLS authentication finishes before MCS; encrypted credentials are never
sent as a normal Client Info password. The component uses rustls and retains
IPC 13, relay approval and existing persisted data formats. On November 27,
2026, a Windows client successfully connected to Ubuntu running GNOME Remote
Desktop 50.2 and FreeRDP 3.32.1; RDSTLS handover and desktop frames were verified.

FreeRDP's combined RDSTLS version 1/2 advertisement is accepted while the
helper continues authenticating with version 1. A timeout after activation
reports that the first desktop frame is missing rather than reporting an
unfinished security negotiation.

For connection troubleshooting, set `ZZCLAWTERM_RDP_PHASE_LOG` to a writable file
before launching the application. The helper appends only allowlisted phase
names, its process ID and elapsed milliseconds; identities, credentials and
protocol payloads are excluded. Logging stops when the file reaches 1 MiB;
remove or rotate it manually before collecting another diagnostic run. A
`dvc_capabilities_response_generated` milestone means the reply was encoded,
not that the server received it.

## RDP authentication (1.2.4)

CredSSP negotiation follows `use_nla`, including when the supplied password is
missing or empty. Password presence never silently selects TLS instead. The
application collects missing credentials before starting a Builtin NLA session
and explicitly sends `use_nla = false` for its No authentication mode. Windows
Native RDP retains the installed system component's authentication flow.

A server's `HYBRID_REQUIRED_BY_SERVER` rejection is a negotiation failure, while
`STATUS_LOGON_FAILURE` remains an authentication failure even inside NLA or X224
context. Confirmed transport failures still use the existing error-chain policy.
Certificate validation, IPC 13 and stored formats are unchanged. Diagnostics
retain only allowlisted numeric session options, never raw stderr or credentials.

Ship with a host that supports component recovery. Users update
the RDP component manually in Plugins; updating the application alone does not
replace an already installed compatible helper. Validate Windows authentication
and Builtin/Native recovery before publishing through the protected signing
pipeline. Unit and lifecycle checks run with:

```sh
cargo test --locked -p zzclawterm-rdp-helper
cargo check --locked -p zzclawterm-rdp-helper
cargo clippy --locked -p zzclawterm-rdp-helper --all-targets
```

## RDP clipboard ownership (1.2.3)

IPC 13 adds opt-in `managed_clipboard` fields to ClientHello and server
capabilities. Both default to false. Only negotiated peers exchange the managed
clipboard commands/events. Without client opt-in the helper disables clipboard
redirection and emits a nonfatal update notice; a new application similarly
turns off the ephemeral clipboard setting when connecting to an older helper.
Saved connection settings and backup formats do not change.

The application owns one persistent system clipboard connection, observes local
text/file changes and grants a session an authorization epoch and private cache
root. The helper never accesses the system clipboard. It accepts snapshots only
for the active epoch, returns Started/Ready events tagged with that epoch and
request plus the last observed local clipboard revision, and sends file paths relative to the application-provided cache root.
The application acknowledges remote publications using Observed commands without
echoing their contents; delayed Started notifications cannot rebase onto a newer
local copy. Local snapshot scanning runs on a bounded worker; revocation is not queued
behind a directory scan. Completed file caches survive helper shutdown so a
local paste can finish. The application validates paths, checks clipboard
freshness, publishes content and reports transfer completion. Partial downloads
are cancelled on revocation; late stream responses cannot fail a newer transfer.

Drain access permits an existing remote download to finish after Alt+Tab, but
starts no new copies. Switching sessions or locking the application revokes the
epoch. The application must recheck both epoch and local clipboard contents
before publication, including after cache validation. A missing format response
reports a nonfatal timeout and requires manual reconnect if it never arrives;
reusing the outstanding slot would misidentify a late response.

Validation: Linux protocol/state tests and helper lifecycle tests cover legacy
handshakes, revoked requests, drain access, repeated text/file transitions,
retained caches and stale chunks. Windows/macOS and live Windows RDP clipboard
interoperability require platform smoke testing before component publication.

## Development

Run from this directory:

```sh
python scripts/release/prepare_android.py --target x86_64-pc-windows-msvc
# Export FFMPEG_DIR printed by preparation; add its bin directory to PATH on Windows.
cargo test --workspace --all-targets --features zzclawterm-android-helper/test-support
cargo clippy --workspace --all-targets
cargo fmt --all -- --check
python -m unittest discover -s scripts/tests
```

The Android native linking acceptance test requires prepared FFmpeg and MSVC.
ZZCLAWTERM_ANDROID_DEPS_DIR and ZZCLAWTERM_SPICE_DEPS_DIR can point to external caches.
Never point a production helper at the synthetic test endpoint: that option exists
only with the default-off test-support feature.

```sh
# Set HOST_VERSION to a tested ZzClawTerm SemVer requirement before packaging.
python scripts/release/components.py build --component vnc --target x86_64-pc-windows-msvc
python scripts/release/components.py package --component vnc --target x86_64-pc-windows-msvc --runtime windows-msvc --host-version "$HOST_VERSION" --archive dist/vnc.zip
```

Android packages own adb, FFmpeg and the embedded scrcpy server. SPICE packages own
its dynamic runtime. Component packaging checks inventory, executable architecture,
macOS deployment version and Linux glibc requirements. Helpers retain decoder panic
containment and server-facing security policy enforcement.

RDP and VNC also publish a fully static x86_64 musl package. Build from this
directory so Docker can copy both the preparation script and its pinned dependency
manifest:

```sh
docker build --build-arg RUST_VERSION=1.99.1 -t native-musl -f scripts/compat/linux-musl/Dockerfile .
docker run --rm -e COMPONENT=vnc -v "$(pwd)/..:/src" -w /src/native native-musl bash scripts/compat/linux-musl/build.sh
```

ARM musl is not currently built by the release workflow. Android and SPICE retain
their glibc packages because their bundled resources require glibc. The signing
and public verification matrix must match the packages the workflow produces.

## 发布到 GitHub Releases

在 `jackfahdinfork/zzclawterm-plugins` 的 **Official native components** 工作流中选择
`zzclawterm` 分支、组件和宿主范围 `>=0.3.0, <0.4.0`。先用 `publish=false` 验证。
确认同一提交的各平台构建通过后才使用 `publish=true`。每次只发布一个组件，
版本取自对应 Helper 的 Cargo.toml，更新时同步 Cargo.lock。

- 为 `native-signing` 环境配置审批，限制为 `zzclawterm` 分支。
  `NATIVE_SIGNING_KEY_B64` 和 `X11_SIGNING_KEY_B64` 分别保存原生组件与 X11 的
  Minisign 私钥文件的 Base64 内容（无人值守签名）。公钥分别对应
  `scripts/release/native-public-key.txt`、`x11-public-key.txt`，须与主程序固定值一致。
  上传任务只使用自带的 GitHub 令牌和 `contents: write`，不接收私钥。
- 也可在签名机使用已登录的 GitHub CLI 和 Minisign，将 `NATIVE_SIGNING_KEY_FILE`
  指向本机私钥。将同一提交的该组件全部未签名 ZIP 放在 dist，以下命令在 native 目录运行：

```sh
python3 scripts/release/publish.py prepare --component vnc --revision "$REVISION" --host-version '>=0.3.0, <0.4.0' --directory dist --output signed
python3 scripts/release/publish.py publish --component vnc --revision "$REVISION" --host-version '>=0.3.0, <0.4.0' --directory signed --output publication.json
python3 scripts/release/verify_public.py --component vnc --version 1.0.3
```

`REVISION` 是已验证构建的完整提交号。RDP/VNC 每版 8 个包，Android/SPICE/MTP 各 7 个，
Browser 4 个，X11 1 个。脚本检查平台、版本、IPC 和构建号，签署文件清单和索引。
每个组件的 Release 标签是 `native-<组件名>`，X11 使用 `x11-ipc2`。
安装程序从标签下的 `index.json` 选择最高兼容稳定版本。文档站通过索引附件标签
`版本 | 宿主范围` 展示已发布版本，实际安装仍由主程序验签。

更新前会验证原索引，保留历史版本。先上传并回读带版本、目标和运行库的 ZIP，
再将原索引改名备份并切换新索引。若上传中断，复用原签名产物重试发布步骤；
已有的同名 ZIP 必须逐字节一致。若切换时进程被强制终止，先检查 Release，
必要时把对应的 `previous-<附件编号>.json` 恢复为 `index.json`。不要删除历史 ZIP。

## Application installation and compatibility

In ZzClawTerm's Plugins page, install a native component or import an official signed
ZIP. First use of an unavailable Android/RDP/VNC/SPICE backend also offers download
and installation. Check for updates from the component menu, then explicitly apply
the available update; no background automatic replacement occurs. The menu also
supports rollback, disable and uninstall. An update leaves existing sessions on
their leased version; new sessions use the new selection. Compatible installations
survive application upgrades. Windows Native RDP remains application-owned.

Helper versions are independent of application versions. Selection checks host
SemVer bounds, target/runtime and the component's IPC version. Bump the affected
IPC constant on incompatible wire changes, publish that protocol commit, then
update the application's exact Git revision. Decoder fixes with unchanged contracts
do not require an application release. The first rollout requires users to install
a ZzClawTerm build containing the independent-component client.

Validate download/install/launch using an isolated application data directory.
Exercise updates and rollback with controlled test versions, not fake production
releases. Real Android and remote-server sessions and Linux/macOS runtime checks
remain separate acceptance steps; record unavailable devices/platforms explicitly.

Host acceptance commands (run in the ZzClawTerm repository):

```powershell
$env:ZZCLAWTERM_TEST_NATIVE_COMPONENT = 'vnc' # repeat for rdp, spice, android
cargo test -p zzclawterm-plugin-host --test native_acceptance public_release_installs_and_reopens_in_isolated_registry -- --ignored
# Local signed test ZIPs only; these versions must never be published.
$env:ZZCLAWTERM_NATIVE_TEST_OLD = 'absolute/path/to/old.zip'
$env:ZZCLAWTERM_NATIVE_TEST_NEW = 'absolute/path/to/new.zip'
cargo test -p zzclawterm-plugin-host --test native_acceptance signed_import_update_rollback_and_failed_install_preserve_selection -- --ignored
```

These tests create isolated registries and reject helper path overrides. They
validate installation and selection, not real-device or remote-server sessions.
The publication job also verifies the public downloads, with bounded retries for
index cache propagation; its result is included in the publication summary.

## X11 component

Windows x64 X11 packages contain `zzclawterm-x11-helper.exe` and the Slim portable
ZIP contents from `jackfahdin/ZzXsrv` v21.1.16.2. The Windows workflow builds
only the helper. It verifies the ZIP against the SHA-256 pinned in
`scripts/release/prepare_x11.py` before extracting it into `vcxsrv/`.
For offline packaging, set `ZZCLAWTERM_X11_ARCHIVE` to the same ZIP; the same
checksum is required. When updating ZzXsrv, review and update `VERSION`,
`REVISION` (the build commit) and `SHA256` together. The release URL, digest
and source revision are recorded in `SOURCE.json` and checked before signing.
The component owns no framebuffer IPC.
It starts one shared authenticated server per application and defaults clipboard off.
The package includes misc/scalable fonts; upstream's optional 75/100-DPI bitmap
encoding collections are omitted to fit the existing 4096-file manifest limit.

The X11 control pipe is bounded and versioned. Each server has a private
authority file and a kill-on-close Job Object; EOF, Stop and helper death clean
up its process tree. Runtime validation uses the actual staged package:

```sh
python scripts/release/verify_x11.py target/x11-smoke
```

The X11 validation workflow builds on Windows and verifies authentication,
the IPv4 wildcard listener, simultaneous independent instances, ordinary shutdown and
forced helper death. Desktop rendering, clipboard opt-in, DPI and multi-monitor
behavior also require an interactive Windows smoke test before release.

X11 使用上述统一发布流程和单独的签名密钥。旧版 `sign_x11.py` 仅用于离线验证单份构建，
其单版本索引不能覆盖线上历史版本。新控制协议需要新标签。
