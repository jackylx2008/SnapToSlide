# SnapToSlide

读取 Mac「照片」系统图库中指定时间范围的照片，按相邻拍摄时间差分组，将整个时间段生成一份 PPT。每组从新页开始，按每页容量自动拆成一页或多页。

## 环境准备

运行需要 macOS、Python 3.13 和 Xcode Command Line Tools。首次读取时在项目 `.runtime/` 中编译原生 PhotoKit 适配器，并请求系统照片权限；启动窗口和网页本身不会扫描图库。

推荐建立本机 Conda 前缀环境（包含 Tk）：

```bash
conda env create --prefix ./.conda -f environment.yml
./.conda/bin/python snap-to-slide.py
```

若已有支持 Tk 的 Python，也可使用 venv：

```bash
python3 -m venv .venv
./.venv/bin/python -m pip install -r requirements.txt
./.venv/bin/python snap-to-slide.py
```

若缺少 Swift 编译工具，运行 `xcode-select --install` 安装。Windows / Linux 可运行分组与 PPT 测试，系统照片读取仅支持 macOS。环境目录不得跨平台复用。

## 使用

使用 VS Code Code Runner 时，在本机 `.vscode/settings.json` 中将执行器指向项目环境，再打开 `snap-to-slide.py` 点击 Run Code。配置示例见 [Code Runner 配置](docs/VSCODE_CODE_RUNNER.md)。IDE 配置已被 Git 忽略，克隆项目后需在本机创建；配置未生效时执行 `Developer: Reload Window`。

1. 执行根目录 `snap-to-slide.py`，在桌面启动窗口点击「启动 / 打开页面」。
2. 首次使用先点击「请求照片权限」，在系统弹窗中允许「SnapToSlide Photos」。随后选择开始、结束时间、分组间隔及每页照片数，点击「读取照片并预览分组」。
3. 确认照片数、分组及预计页数，点击「生成 PPT」，完成后下载 PPT 或处理报告。
4. 关闭网页不停止服务，可在启动窗口重新打开；在启动窗口点击「退出」会取消任务并清理本次临时文件。

无 Tk 或只需后台服务时：

```bash
./.venv/bin/python snap-to-slide.py --headless
```

手动访问控制台显示的本机 URL；Ctrl+C 取消任务并退出。服务仅监听 `127.0.0.1`。配置端口占用时自动选择空闲端口，以实际显示的地址为准。

## 处理规则

- 网页输入为本机时区；开始时间包含在内，结束时间不包含在内。例如选择整天，结束时间应设为次日 00:00。
- 分组间隔单位为 **秒**，默认 **10 秒**（配置字段 `gap_seconds`）。按拍摄时间排序；相邻照片时间差 **大于** 阈值时开始新组，等于阈值仍在同组。分组不限制该组总时长。
- 每页可选 1、2、4、6、9 张，同组保持连续，下一组从新页开始。整个时间段输出一个 16:9 `.pptx`，不添加额外封面页。
- 图片保持比例、完整展示，附拍摄时间；使用照片当前编辑版本，最长边约 2560 像素。Live Photo 使用静态照片，视频不导入；按 PhotoKit 默认规则不包含隐藏照片，不存在拍摄日期的照片不参与筛选。
- 默认不下载仅存于 iCloud 的照片；可在页面允许下载。单张失败保留占位，并写入 JSON 处理报告；全部失败或没有照片时不生成空 PPT。
- 更改设置后重新扫描；导出使用上一次已确认的分组快照。若扫描后照片被删除或撤销授权，导出时作为失败项处理。
- PPT 和 JSON 报告保存到 `output/`，重试生成新文件，不覆盖旧文件。临时图片在完成、失败或取消后清除。报告含照片本地标识，应与 PPT 一并视为个人数据。

## 配置与目录

系统照片权限列表不需要添加 `.py` 文件。照片组件通过 macOS LaunchServices 以独立 app 身份启动，权限名称为 **SnapToSlide Photos**。若权限被拒绝，可在网页点击「打开照片权限设置」，或手动进入系统设置 → 隐私与安全性 → 照片后允许该应用。列表没有该应用时先在网页请求权限。详细排查见 [照片权限说明](docs/PHOTOS_PERMISSION.md)。

更新代码后，请先退出所有旧的项目启动窗口，再用 Code Runner 重新运行入口并打开新页面。旧网页仍使用分钟字段时，服务会要求刷新，防止单位误用。

`config.yaml` 为统一配置入口；`common.env` 为本机覆盖文件，进程环境变量优先。需要时参考 `common.env.example` 新建本地文件；已有 `common.env` 不需要覆盖。模板遗留的 AI 环境变量不被本程序使用。

```text
snap-to-slide.py        唯一应用入口，默认 Tk 启动器，可选 --headless
logging_config.py      控制台和 logs/ 滚动日志
flows/modules/         配置、数据模型、照片读取、PPT、浏览器适配
flows/workflows/       扫描分组与 PPT 导出编排
flows/gui/             桌面启动器、HTTP 服务、网页
flows/native/          PhotoKit Swift 源码
tests/                 临时样本与模拟图库测试
docs/                  架构与使用说明
```

浏览器优先使用 Mac 上的 Google Chrome 独立窗口，按本次新窗口 ID 和页面标题定位到主显示器可用区域；可能请求系统的 Chrome 自动化授权。定位超时保持窗口打开；失败时回退到默认浏览器。其他平台使用默认浏览器，不控制窗口位置。浏览器行为不影响后台服务存活。

## 验证

```bash
./.venv/bin/python -m unittest discover -s tests -v
./.venv/bin/python -m compileall -q snap-to-slide.py logging_config.py flows tests
./.venv/bin/python -m pip check
```

测试使用临时生成图片和模拟图库，不扫描真实照片。真实 PhotoKit 授权、iCloud 下载和多显示器浏览器定位仍需在目标 Mac 上实际操作验证。精确依赖版本记录在 `requirements-lock.txt`，可用 `pip install -r requirements-lock.txt` 重建本次验证的依赖。

## 文档与 Git 同步

- [更新记录](docs/CHANGELOG.md)
- [项目架构](docs/ARCHITECTURE.md)
- [启动窗口使用说明](docs/启动窗口使用说明.md)
- [照片权限说明](docs/PHOTOS_PERMISSION.md)
- [Code Runner 配置](docs/VSCODE_CODE_RUNNER.md)
- [跨平台开发约定](docs/CROSS_PLATFORM_PROGRAMMING.md)
- [Git 与群晖同步说明](docs/GitHub.md)

远端仓库：[jackylx2008/SnapToSlide](https://github.com/jackylx2008/SnapToSlide)，SSH 地址为 `git@github.com:jackylx2008/SnapToSlide.git`，主分支为 `main`。

本地环境、`.vscode/`、`.runtime/`、日志、输出和 `common.env` 已忽略；只同步源码、依赖声明、配置示例及文档。切换机器前保存并推送，另一台机器拉取后按依赖声明重建本地环境。
