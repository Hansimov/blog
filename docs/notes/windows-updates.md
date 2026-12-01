# Win 10 关闭自动更新

::: tip Win10注册表关闭自动更新方法分享！ - 腾讯云开发者社区 - 腾讯云
* https://cloud.tencent.com/developer/news/988091

通过注册表编辑器关闭Windows自动更新_注册表关闭windows更新 - CSDN博客
* https://blog.csdn.net/xingshanchang/article/details/132824714

Win 10如何使用注册表禁用自动更新-百度经验
* https://jingyan.baidu.com/article/8ebacdf013582f08f65cd58d.html
:::

1. `win` + `r` 打开运行窗口，输入 `regedit`，回车，打开注册表编辑器。
2. 定位到 `HKEY_LOCAL_MACHINE\SOFTWARE\Policies\Microsoft\Windows`
3. 右键 `Windows`，新建 `项`，命名为 `WindowsUpdate`（若已存在则不必创建）
4. 右键 `WindowsUpdate`，新建 `项`，命名为 `AU`
5. 在 `AU` 右侧空白处，右键新建 `DWORD (32 位) 值`，命名为 `NoAutoUpdate`
6. 双击 `NoAutoUpdate`，修改数值数据为 `1`
7. 重启电脑生效

## 长期停更可能造成 WSLg 的 DLL 依赖不兼容

“无法加载远程桌面服务 ActiveX 控件，请确保 `rdclientax.dll` 在路径中”不一定表示文件丢失。
2026-12 的一次检查发现，Windows 10 22H2 仍为 `19045.4780`，而 WSL 目录中的
`msrdc.exe` 和 `rdclientax.dll` 都是 `1.2.7214.0`，文件存在、微软签名有效且版本匹配。
只读解析 DLL 的 PE 导入表后确认它依赖 `KERNEL32!GetTempPath2W`，当前系统却没有导出该接口。
因此问题是系统 API 依赖不满足，不是简单的 PATH 缺失或 ActiveX 注册失败。

微软说明，该 API 在安装 2025 年 3 月及后续适用更新后也可用于部分较早 Windows 版本，见
[GetTempPath2W 文档](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-gettemppath2w)。
需要 Linux 图形应用时，应安排适用于实际 Windows 版本的受支持系统更新；不要直接套用其他 Windows 版本的 KB 编号，
也不要从第三方下载 DLL、复制到 System32 或修改微软签名的二进制文件来掩盖依赖问题。

如果只使用命令行 WSL／Docker、不使用 Linux 图形应用，可在用户明确同意后，在 `%USERPROFILE%\.wslconfig`
的现有 `[wsl2]` 段中加入以下设置；有原配置时先备份并保留其他键，不要重复创建同名段：

```ini
[wsl2]
guiApplications=false
```

该设置关闭 WSLg，不是禁用 Windows 远程桌面。它在 WSL 2 虚拟机下次启动时生效；
先用 `wsl --list --running` 检查是否有运行中的发行版，不要为了应用设置直接中断 Docker 或其他工作负载。
说明见 [Microsoft 的 WSL 配置文档](https://learn.microsoft.com/en-us/windows/wsl/wsl-config)。
本次在没有运行中发行版时应用设置，随后命令行 Python 正常运行，未观察到 `msrdc.exe` 被拉起；未修改系统 DLL。
恢复图形功能时，在系统依赖已满足后删除该键或设为 `true`，并安排 WSL 停止／重新启动。
