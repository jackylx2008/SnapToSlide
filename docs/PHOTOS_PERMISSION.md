# macOS 照片访问权限

## 如何授权

1. 退出旧版项目的所有启动窗口，用 Code Runner 重新运行根目录入口并打开新页面。
2. 点击页面「请求照片权限」。程序编译并由 macOS 系统启动独立的 **SnapToSlide Photos** 应用，只申请权限，不扫描照片。
3. 在系统弹窗允许照片访问。完成后页面显示授权状态，再执行时间筛选及分组。
4. 后续可在「系统设置 → 隐私与安全性 → 照片」修改 **SnapToSlide Photos** 的权限；页面也提供「打开照片权限设置」按钮。

这里管理的是请求照片访问的应用，不需要把 Python 脚本加入列表。只有部分照片授权时，扫描仅包含允许访问的部分。

## 为什么旧版列表中找不到项目

旧实现从 Python 直接启动 app 内部二进制，系统可能把访问请求的责任归属到 VS Code 或终端。修正后的实现通过 LaunchServices 启动完整 app，以 `local.snaptoslide.photos` 为应用标识，并提供照片用途说明和照片访问 entitlement。

## 已拒绝或没有弹窗

- 已拒绝的请求通常不会反复弹窗，先打开照片权限设置并允许该应用，再回到页面请求权限。
- 系统提示访问受到限制时，检查屏幕使用时间或设备管理限制。
- 更新原生组件会重新编译、临时签名；开发期间系统可能要求重新授权。
- 确认当前页面来自最新启动器，旧后台服务不会自动加载新的 Python 代码。

仍无法恢复时，可自行在终端执行以下命令，仅撤销本应用的照片授权记录，再点击页面「请求照片权限」重新选择。此命令不会授予权限，也不修改其他应用的设置：

```bash
tccutil reset Photos local.snaptoslide.photos
```

## 参考

- [Apple：控制 Mac 上的照片访问](https://support.apple.com/guide/mac-help/mchl244f2895/mac)
- [Apple：请求照片库授权](https://developer.apple.com/documentation/photos/phphotolibrary/requestauthorization(for:handler:))
- [Qt：macOS 应用启动方式与权限归属](https://www.qt.io/blog/the-curious-case-of-the-responsible-process)
