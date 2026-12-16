# 研迹 Paper2Lab 桌面版

## 使用

支持 Windows 10 22H2 和 Windows 11 x64。请先核对文件来源和随附的 SHA-256。本地构建没有代码签名，Windows 可能显示“未知发布者”。组织策略要求签名时，请由管理员按组织的发布流程签名、复核。

| 文件 | 使用方式 |
| --- | --- |
| `Paper2Lab-版本-win-x64-setup.exe` | 运行中文向导，选择空文件夹或原安装目录，按需创建桌面快捷方式。默认安装到当前用户的 `%LOCALAPPDATA%\Programs\Paper2Lab`。 |
| `Paper2Lab-版本-win-x64-portable.zip` | 完整解压后打开 `Paper2Lab\Paper2Lab.exe`。保留相邻的程序文件、运行库和许可文件。 |
| 课题交接 ZIP | 在 **课题组 → 导入交接包** 中选中原始 ZIP，先看预览，再确认导入。 |

桌面窗口需要 [Microsoft Edge WebView2](https://learn.microsoft.com/microsoft-edge/webview2/concepts/distribution)。完整安装包在检测不到该组件时才调用微软离线安装程序。免安装版使用电脑上已有的组件。阅读、核验、绘图、导入原文和课题交接可离线操作。联网检索、外部模型和 SMTP 发送按需使用。

照片识别自带本地模型。它和 Origin 接口需要 [Visual C++ v14 x64 运行库](https://learn.microsoft.com/zh-cn/cpp/windows/latest-supported-vc-redist)。生成原生工程还需要 [Origin 2021 或更新版本](https://pypi.org/project/originpro/)及有效授权。普通图表和 CSV 导出无需 Origin。

### 资料与备份

- 安装版与免安装版共用当前 Windows 账户的 `%LOCALAPPDATA%\Paper2Lab\data`。不接管源码工作台的 `storage`，也不使用环境变量 `PAPER2LAB_DB`。旧课题可先从原工作台导出交接包。首次进入会看到标明“模拟”的教学论文。
- **文件 → 打开数据目录** 可定位资料。完整备份前退出研迹，等窗口关闭后整体复制 `data`，包含主库、方法记录和课题库。完整备份可能包含联系人和本机邮件，请妥善保管。新生优先使用经过审核的交接包和单独交接的联系名片。
- 退出时只记忆白名单内的论文、页码、视图和课题等导航字段。未提交的表单不恢复。交接说明参见[询问、回信与归档](../../docs/contracts/group-inquiries.md)。
- 更新前先完整备份，关闭窗口后运行新安装包。卸载时从 Windows 的“已安装的应用”选择研迹，程序会保留资料。回退时先卸载程序，安装已验证的旧版，必要时在关闭软件后以对应版本的完整备份恢复，先另存当前资料。

## 从源码制作本地交付物

在 Windows x64 构建机的仓库根目录执行。需要 Git、uv、Windows 自带的 .NET Framework 4.8 编译器和上述 C++ 运行库。使用干净的构建环境，不要覆盖正在使用的虚拟环境。首次获取依赖需要联网。

```powershell
uv sync --locked --python 3.12
uv venv --python 3.12 storage/ocr-env
uv pip install --python storage/ocr-env/Scripts/python.exe -c desktop/windows/workers.txt rapidocr==3.10.1 onnxruntime==1.32.0
uv venv --python 3.12 storage/origin-env
uv pip install --python storage/origin-env/Scripts/python.exe -c desktop/windows/workers.txt originpro==1.1.15 originext==1.2.6
```

将以下工具放入本地忽略目录 `tmp/windows/tools`。也可以用 `--tools` 指定其他目录。获取工具后检查来源、签名和哈希，勿将下载的二进制文件提交到仓库。

| 位置 | 来源及校验 |
| --- | --- |
| `webview2.nupkg` | [Microsoft.Web.WebView2 1.0.4402.50](https://www.nuget.org/packages/Microsoft.Web.WebView2/1.0.4402.50)。构建脚本核对固定 SHA-256。 |
| `Inno/ISCC.exe` 及完整编译器目录 | [Inno Setup 7.1.1 x64](https://github.com/jrsoftware/issrc/releases/tag/is-7_1_1) 的便携安装，含简体中文语言文件。发行安装包校验值为 `8a5a6711c3766a6e5fb74f280ba0e3551e719ce94538d901fdbd1f8f9920b3f0`。另核对编译器本身的 SHA-256。 |
| `MicrosoftEdgeWebView2RuntimeInstallerX64.exe` | [微软 Evergreen 独立安装程序](https://developer.microsoft.com/microsoft-edge/webview2/) 的 x64 版。该文件随版本变化，构建时检查微软 Authenticode 签名并输出本次哈希。 |

```powershell
.venv/Scripts/python.exe -m desktop.windows.build
```

默认交付目录为 `outputs/研迹桌面版`。程序、免安装包与安装器使用 `pyproject.toml` 中的版本。可用 `--output` 指定新目录。仅需测试程序目录时可传 `--stage-only`，此时无需 Inno Setup 和 WebView2 离线安装程序。每次构建使用新的 `tmp/windows/package-*` 暂存目录。

### 运行与验收边界

1. `build.py` 从 Git 跟踪的前后端源码和明确列出的资源构建，校验主依赖、工作进程版本、wheel 文件哈希和授权文件。Python 运行时来自构建环境的 CPython 3.12 x64。发布前仍应逐项复核来源与第三方许可。
2. `Program.cs` 限制单实例，`LocalService.cs` 用私有管道启动 `server.py`。服务只绑定随机回环端口，验证本机 Host 和每次启动生成的请求头。管道关闭后退出。此机制无法隔离已取得同一系统账号控制权的进程。
3. `Workbench.cs` 仅向本次本机服务附加会话标识。网页不获得宿主对象或消息桥，用户点击的外部 HTTPS 地址交给系统浏览器。退出等待下载完成，避免 WebView2 取消尚未完成的导出。
4. `setup.iss` 只安装当前用户的程序和快捷方式。安装目录与个人资料分开。程序运行中禁止覆盖。验证用例和限制见[桌面验收记录](../../docs/validation/windows-desktop.md)。
