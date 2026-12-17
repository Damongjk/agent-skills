# 设备接入

优先读取当前设备的 MCP 配置。Codex 通常使用 `~/.codex/config.toml` 的 `[mcp_servers.ifeishu]`。已配置的服务项目即使位于旧应用目录中，也不能仅凭目录名将其当成残留清理。

旧运行环境 `~/AppData/Local/hermes/hermes-agent/venv/Scripts/python.exe` 仍可能承载 MCP 依赖。先读取实际配置核实，不把系统 Python 或另一托管环境当成可直接替换。WorkBuddy/AStudio 使用各自当前 MCP 配置，避免复制凭据到 Agent 文件。

Mac：使用可用且含 MCP 依赖的 Python、可用的私有云适配器和该设备自己的安全认证方式。Windows 的 D 盘、exe 和注册表不能复制即运行。在 macOS 和 Windows 上均以当前客户端配置、已注册工具和获准的只读自检为准。一台设备连通不代表另一台可用，也不代表具体资源有权限。公司网络限制下，不自动下载依赖或启用内网穿透。

个人业务索引保存在 `~/.cc-switch/local-context/ifeishu-resources.json`，包含内部资源/人员坐标，没有认证凭据；与技能 Git 包分离。换设备需要时通过用户批准的内部渠道传递该文件并验证权限；不要随技能推送外部仓库，也不要把缺失索引当作资源不存在。
