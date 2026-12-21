---
name: ifeishu-mcp-ops
description: 涉及 i讯飞 链接、云文档、知识库、多维表格、任务、聊天、妙记或其他 i讯飞 业务时，用当前 ifeishu MCP 选择唯一操作路径。也用于连接、认证、权限和兼容性排障。
---

# i讯飞 MCP 业务调用与排障

Codex、WorkBuddy、AStudio 的 i讯飞操作统一使用 ifeishu MCP。当前工具定义、`ifeishu_conventions` 与实际服务代码优先于旧文档快照；不固定宣称有多少工具或永久可用能力。

## 调用顺序

1. 每个会话首次办理 i讯飞 业务先读 `ifeishu_conventions`。有链接先 `ifeishu_inspect`，按类型选择工具。解析成功后仍需核实实际访问结果。
2. 优先选能完成本次操作的后台专用工具。需要扩展能力时查 `ifeishu_capabilities`，按定义用 `ifeishu_read` 或 `ifeishu_change`。业务专项技能负责内容和流程，共用这一个连接。不另启服务、不直调 CLI/API、不并行试多个入口。
3. 后台无法满足且范围已获授权时，按服务规范选择一种客户端或网页操作。界面操作串行，优先复用匹配的会话。遇到窗口冲突或用户切换时停止。授权只覆盖约定的目标、操作和范围。
4. 同一变更只提交一次。执行前核对目标和现状，按工具要求预览，预览不能代替授权。执行后回读，结果不明时先核实，不换入口重发。

## 能力与权限

先核对当前会话实际暴露的动作、参数与限制。单目录优先 `ifeishu_drive(action="list")`，目录树或增量比对用 `ifeishu_drive_scan`，本人待办用 `ifeishu_task(action="my")`。能从后台取得结果时不打开界面。工具已注册、调用成功、目标有权限和结果完整是不同判断。仅排障时不触发业务写入或额外上传。区分聊天后台接口与客户端能力，不能从一者的结果推断另一者。

## 排障顺序

1. 会话未发现工具：检查当前应用的 MCP 连接和已有配置，重新加载会话；Codex 的 `[mcp_servers.ifeishu]` 不得在清理中删除。不要直接用 CLI 绕行。
2. 已发现但调用失败：先 `ifeishu_selftest(quick=True)` 诊断连通性；按需完整自检。自检是只读诊断，不能代替目标资源权限验证。
3. 链接先 inspect，再核对目标类型/token。权限、字段、参数错误按 hint 修正；仅暂态网络/限流的读取适合有限退避。写入结果不确定先读现状，不能盲目重试创建、追加或删除。
4. 对照 [平台兼容与工具分流](references/platform-compatibility.md)；附件问题看 [Base 附件](references/base-attachments.md)。明确能力缺口，普通业务任务到此说明，只有单独维护任务才修改服务。

## 维护时按需读取

- [架构与工程约束](references/architecture.md)：stdout 协议、认证边界、批量参数、错误和重试。
- [设备接入](references/deployment.md)：跨设备配置和验证边界。
- [公有云经验提炼](references/reusable-workflows.md)：保留的通用经验、未迁入的公有云功能。

维护前确认改动范围，优先本地单元检查和只读自检。真实创建/清理云端测试资源需要明确限定目标的授权；不要把技能中的冒烟说明当作授权。技能不保存凭据，不默认下载安装/升级依赖，不修改现有认证或 MCP 服务代码。
