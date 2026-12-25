# S7-200 SMART 与 McgsPro 离线工程工具

**[直接下载最新版 ZIP](https://github.com/pengcanlyu/s7-smart-mcgs-offline/archive/refs/heads/main.zip)** · [中文操作手册](OFFLINE.md)。无需 GitHub 账号。解压后进入含 `setup.ps1` 的目录，从下面第 1 步开始。

给一台从未接触项目的 Windows 电脑使用。**只处理已保存的离线文件，不连接硬件。** 本仓库不含客户工程、导出物、厂家软件、许可证、账号或上游发行包。读工程、改副本、原厂验证是三个独立步骤。

1. 先读 [中文操作手册](OFFLINE.md)。Codex 可直接阅读 [任务入口](SKILL.md)，不必先注册 Skill。
2. 在 Windows PowerShell 7.2+（`pwsh`）中进入仓库。准备 uv 或 Python 3.12 x64；PLC 需要已安装的 Micro/WIN SMART V2.8，HMI 需要能用的 ACE 数据库提供程序。
3. 检查 `setup.ps1` 中的下载来源及版本，再在新目录运行。只做一边可加 `-Component PLC` 或 `-Component HMI`。默认不改 Codex 配置，不启动编辑器。

```powershell
pwsh -NoProfile -File .\setup.ps1
$Root = Join-Path $HOME '.local/share/s7-offline'
& "$Root/.venv/Scripts/python.exe" -I -B -X utf8 .\check.py --root $Root
pwsh -NoProfile -File "$Root/hmi/run.ps1" doctor
```

4. `smoke.ps1` 对自己的样本做离线检查；`-TestHmiEdit` 才会生成带未绑定测试变量的独立大屏副本。PLC 修改必须先走 `smart_copy_project`。不要把试写样本当成交付工程。
5. 若要给 Codex 注册 PLC 工具，手动合并新生成的 `smart200-mcp.toml`，不要覆盖已有配置。`offline.py` 仅注册 13 个本地工具，不启动上游全功能服务。白名单不是系统级安全沙箱。

## 代码与依赖边界

- [Smart200MCP](https://github.com/xzcnmb/Smart200MCP/tree/0e32cc40dc27d607b138e0f1e2f7ecb0356dee2d)：从作者发布目录拉取指定 wheel，不在本仓库重新分发。`offline.py` 是另写的受限入口，不是上游完整实现。
- [mcgs-engineering-skill](https://github.com/SuperWater925/mcgs-engineering-skill/tree/806fddb1e9ef5beadc329bd83f613ef8d0301ea1)：按提交下载原项目并保留自带许可。`webui_export.py` 是独立的本地扩展，需要由安装脚本放在上游 scripts 目录。原包的说明文件不自动注册为指令。
- 两个载荷都校验 SHA-256；Python 直接依赖指定版本，但不承诺间接依赖完全锁定。安装需要获取依赖，处理工程时不需要上传工程。请将工作文件保存在仓库之外。
- 对其他型号、驱动、受保护程序块和不支持的归档，明确停止并改用原厂离线编辑。工具不替代安全审查、原厂校验或现场验收。
