# 照片分组与演示文稿架构

## 明确需求

唯一应用入口是根目录 `snap-to-slide.py`。从 Mac 系统照片图库读取指定时间段的静态照片，比较排序后相邻照片的拍摄时间差分组，每组一页或多页，整个时间段一份 PPT。不引入 AI、资料库管理、识别或质证功能。

## 分层

入口加载 `config.yaml`、注入 `common.env`、初始化日志及 Context。桌面启动器控制 PageService 生命周期；后台模式直接运行同一服务。

PageService 提供静态网页和本机会话 API。Workbench 串行执行扫描或导出，通过状态快照向页面报告进度。导出必须指定有效扫描 ID。取消通过线程 Event 传递；退出取消任务并等待清理后释放端口。

扫描编排调用 PhotosSource 获取照片 ID 和拍摄时间，再做时间过滤、排序、相邻差分组，生成数量、时间范围和页数预览。时间范围为左闭右开；差值大于阈值新建分组。配置、API、页面和导出报告均使用 `gap_seconds`，单位秒，默认 10 秒；旧的 `gap_minutes` 请求明确拒绝并提示刷新。

导出编排按扫描快照请求 JPEG，将各组按页容量拆分并生成 PPT。图片读取失败保留位置，不重新分组。文件先写入临时目录，完成后原子移动到输出目录；异常及取消清理临时目录。

基础模块不读取全局业务配置；Context 和编排层负责传递参数。PhotoKit 原生实现集中在 Swift helper，Python 不直接访问 Photos.sqlite 或图库内部文件。

## 平台边界

Swift helper 编译为本地 app bundle，包含照片权限用途说明及照片访问 entitlement，做本机临时签名。通过 `/usr/bin/open -n -W` 交由 LaunchServices 启动完整 app，避免把隐私权限归属到 Code Runner / VS Code。只有用户触发请求权限、扫描或导出时才请求照片权限。PhotoKit 授权 API 名为 readWrite，本实现不调用任何图库写入 API。

helper 将 JSON 行写入每次调用专有的私有临时目录，成功时写入完成标记，避免将启动失败误判成空图库。`open` 等待本次 app 退出，取消通过文件标记和任务截止时间通知 helper，不依赖杀死启动命令来终止应用。异常收尾超过等待上限时保留取消标记，待本次应用退出后清理。

照片只读取系统照片图库。若 macOS 仅授权部分照片，预览显示提示。云端照片默认不下载；开启下载后每张请求有超时。PhotoKit 获取当前编辑后的静态图像，HEIC / RAW 的呈现交由系统处理。

浏览器模块与业务服务独立，使用本次创建窗口的 ID 防止移动已有窗口，主显示器工作区由 AppKit 提供。自动化不可用则回退默认浏览器；默认浏览器下无法保证窗口定位。

## 本地接口

服务仅监听回环地址，校验 Host、写请求 Origin 和随机会话令牌，不开放跨域访问；页面设置 CSP 和禁止嵌入。下载仅接受本会话已生成文件的名称，不开放任意路径读取。

任务、扫描快照及下载映射仅保存在当前服务内存，不跨重启恢复。完成文件保留在配置输出目录。首版支持取消，不支持中断续传或手动调组；预览展示分组时间及数量，不下载缩略图。

## 原生接口参考

- [Apple PhotoKit 资源获取与授权](https://developer.apple.com/documentation/photokit/fetching-assets)
- [Apple PhotoKit 图像请求](https://developer.apple.com/documentation/photos/phimagemanager/requestimage(for:targetsize:contentmode:options:resulthandler:))
- [python-pptx 图片插入接口](https://python-pptx.readthedocs.io/en/latest/api/shapes.html)
