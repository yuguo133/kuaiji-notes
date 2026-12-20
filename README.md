# 快记 Kuaiji

「快记」是一款本地优先的笔记与 OCR 工具，包含 **Windows 电脑版** 与 **Android 手机版**。两端共用同一套蓝白主题和「记笔记 / 笔记工坊 / 笔记库」结构，支持截图识字、随手写、悬浮球、闪卡复习、模糊搜索、导出多种格式，以及通过 `.kuaiji` 文件离线互传笔记。

> 所有笔记、图片和数据库均保存在本机，不需要注册账号，也不会上传到服务器。

## 下载

公开下载页：[Releases · v1.4.3](https://github.com/yuguo133/kuaiji-notes/releases/tag/v1.4.3)

| 平台 | 文件 | 大小 | 说明 |
| --- | --- | --- | --- |
| Windows 10/11 x64 | [`Kuaiji-Windows-x64.zip`](https://github.com/yuguo133/kuaiji-notes/releases/download/v1.4.3/Kuaiji-Windows-x64.zip) | 342.4 MB | 解压后双击 `快记.exe`，内置 Python 运行时和离线 OCR / 翻译模型；已包含工坊定型页、存入前预览和带按钮提示的 3 处修复 |
| Android 8.0+ | [`Kuaiji-Android-1.4.3.apk`](https://github.com/yuguo133/kuaiji-notes/releases/download/v1.4.3/Kuaiji-Android-1.4.3.apk) | 96.6 MB | arm64-v8a / armeabi-v7a，debug 签名，覆盖安装旧版会保留并迁移数据 |

也可以从 Release 页面直接下载。每个版本均附 SHA-256 校验值。

## 主要功能

### Windows 电脑版

- **记笔记**：草稿自动保存、图片与 OCR 识字、标签 / 分类 / 置顶、富文本文字标注（荧光笔、彩色字、字号、字体、加粗斜体下划线）。
- **笔记工坊**：多选整理、合并成一篇、生成复习闪卡。
- **笔记库**：模糊搜索、错别字 / 跳字容错、#标签搜索，以及按图片 OCR、图表、表格、公式信息搜索。
- **小工具**：Python 图表（matplotlib，8 个模板 + 可编辑代码）、Excel 风格表格（导入 xlsx / xlsm / csv / tsv）、LaTeX 数学公式。
- **截图识字与划词存**：全局快捷键截图、框选 / 整屏识别、悬浮球划词存；默认快捷键 `Ctrl+Shift+A` 截图、`Ctrl+Alt+N` 随手写、`Ctrl+Alt+V` 剪贴板存、`Ctrl+Alt+K` 搜索。
- **导出**：Markdown、HTML、Word、PDF、TXT、印象笔记 `.enex`，以及复制 Markdown / 复制富文本。
- **双端共享**：设置 →「共享与迁移…」导出 / 导入 `.kuaiji` 离线共享包。

### Android 手机版 1.4.3

- **悬浮球**：半透明多段渐变小球（默认 70% 不透明度）；点球截屏识字；长按 0.26 秒展开扇形 5 项：截图 / 随手写 / 笔记库 / 搜索 / 隐藏。展开时可拖动球，扇形跟随并自动朝屏幕内侧展开。
- **离线 OCR**：内置 PP-OCRv4 检测 / PP-OCRv5 识别模型（ONNX Runtime Android），截屏框选或整屏识别后进入笔记工坊整理。
- **随手写 / 贴屏 / 系统分享存字**：悬浮球旁小浮窗随手写、笔记贴到屏幕浮窗、系统分享「划词存」。
- **笔记库与搜索**：模糊搜索、多关键词、错别字 / 漏字 / 跳字缩写容错，支持搜索图片 OCR、图表、表格、公式和图片文件名，并显示命中理由。
- **复习与闪卡**：间隔复习、闪卡翻面、相关笔记、反思总结「提一句」。
- **导出和共享**：TXT / PDF / Markdown / HTML / Word `.docx` / 印象笔记 `.enex` / 复制 Markdown / 复制富文本；支持 `.kuaiji` 双端离线共享。

## 安装与使用

### Windows

1. 下载 `Kuaiji-Windows-x64.zip` 并完整解压到任意文件夹。
2. 打开解压后的 `快记` 文件夹，双击 `快记.exe`。
3. 详细操作和更新说明见压缩包内 `使用说明.txt`。

### Android

1. 下载 `Kuaiji-Android-1.4.3.apk` 并安装（首次安装需允许「安装未知应用」）。
2. 打开快记 → 右上角齿轮 → 悬浮球「去开启」→ 允许通知 → 开启「显示在其他应用上层」→ 返回点「开启悬浮球」。
3. 按提示授予截屏和悬浮窗权限即可使用。详细说明见 [`android/README.md`](android/README.md)。

## 校验值

```text
Kuaiji-Windows-x64.zip（原文件名：快记-Windows-x64-最新修复版.zip）
SHA-256: b33b3d39a69b88aebd74075aa9e5fc66184408aab0874c1961657aaeb4b5ec3e

Kuaiji-Android-1.4.3.apk（原文件名：快记-Android-1.4.3.apk）
SHA-256: 68081543c3cc2e3c2e3e2a05d0e5ab9ab6cb4311548ad9617ca8015c948c6824
```

## 仓库结构

```text
windows/    Windows 版源码、资源与更新说明（完整离线模型随 Release 压缩包提供）
android/    Android 工程源码、Preview 截图、Gradle 配置与 1.4.3 完整更新日志
```

说明：为保持仓库轻量，`windows/app/models/*/model/model.bin` 两个 82.7 MB 的翻译模型未放入 Git，已包含在 Windows Release 压缩包中。Android 项目中的 `.gradle/`、`.kotlin/`、`build/` 等本地构建缓存未提交。

## 数据与隐私

- 应用没有服务器端，也不依赖账号登录；笔记保存在本机数据库，图片保存在本机应用目录。
- `.kuaiji` 双端共享为手动离线导入导出，不是云同步。
- Release 与仓库中不包含任何用户数据库、笔记内容或密钥。
