# 私有平台兼容与工具分流

按当前会话的 ifeishu MCP 工具定义与 conventions 选择路径。表中省略工具名前缀 `ifeishu_`。不同设备与部署可用动作可能不同，以下不代表已对业务数据完成读写测试。

| 对象/问题 | 当前做法与边界 |
| --- | --- |
| 任意资源链接、Wiki 包装 | 先 inspect，使用 canonical 类型/token；Wiki node 偶发 131005，不反复猜 node/space ID |
| Docx 正文 | doc_read、doc_create、doc_update；写前先读，可用时传 `expected_content_hash` 检查并发变化，写后回读。原生结构按能力表用 read 或 change，正文、表格与评论分别核对 |
| Base | base_query 列表/字段/记录、base_write 批量记录；不能枚举所有 Base，真实链接定位。材料追加可先用 base_materials_plan 只读预览，计划不授权提交 |
| Drive 单层目录 | `drive(action="list", folder_token=...)`，每页最多 200 项。按 `has_more` 将返回的 `next_page_token` 传入下一页的 `page_token`。只返回本层元数据，正文另读。上传、下载、导出、移动、建目录、删除分别核对授权 |
| Drive 目录树 | `drive_scan` 以 roots 启动 start，记录 scan_id，用 resume 续扫，status 查进度，retry_failed 重试失败目录。用 results 按 next_offset 读完结果。此工具的 list 列本机扫描任务，不列云端文件。只读云端但会在服务设备保存进度 |
| 增量与回退 | 使用同范围完整 baseline_scan_id。失败或未完成的扫描不能作为完整基线，not_observed 不代表删除。缺少 drive_scan 时逐层分页列目录，按 token 防环，不跟随快捷方式。受限或缺页时说明未覆盖范围 |
| Sheets | sheet 的 create/sheets/read/write/append；先列 sheets 得 sheet_id，range 用 ID 而非标题，二维数组，检查 updatedCells 与回读。新建表格用 sheet 的 create，在已有表格中新建工作表用 change 的 sheet.create。其他动作按能力表核对 |
| Task | 用 task 的 my 查询本人待办，已完成项按需另查 completed=True。详情用 read 的 task.get。create/update 及 change 中的完成、重开等操作需相应授权。任务结果不能替代审批或日程 |
| Markdown 普通文件 | 与 Docx 区分；历史 patch/overwrite 为 no version returned，不反复重试，不默认删后重建 |
| 搜索 | 索引弱，空结果不代表不存在；优先已知链接+inspect，不以空列表推断权限 |
| IM 聊天 | 后台会话列表自检与客户端能力分开。后台历史、搜索和话题接口未经目标验证不作为常规来源。失败或空结果不能证明没有消息 |
| 客户端聊天 | 在授权范围内，按人或群及时段用 client_range，整日且已定位时优先 quiet。找候选或跨会话检索用 client_search，打开选定结果用 client_open。分享链接单条读取用 web 的消息动作，消息详情用 client_detail。正文、翻页和下载分别核对范围，客户端复读一致也不能证明服务端全量 |
| 妙记 | 先 inspect，用 read 的 meeting.records 核对关联资料。需正文或转写且后台不足时，经授权用 web 的客户端动作，不并行开其他浏览器 |
| 其他能力 | 不从群列表或任务推断可发送消息、读邮箱、会议、日历或审批。不调用已退役框架、套用公有云命令或自动扩权 |

## 错误解释

- 91402：检查资源与权限；自检的占位 Base token 失败不代表整条链路断开。真实业务目标先 inspect，不把该错误永远归为正常。
- 1254045：字段名不符；先 list_fields。1254066 等人员/类型转换失败，确认字段类型及 ID 命名空间。
- 99991672：scope；99991668/1770032：资源或身份权限。按实际 hint 与当前授权检查，不主动公开资源、不默认扩大权限。
- 232025：先区分机器人身份与用户身份。机器人未开通不能推断用户读取结果。避免重复重试，不依赖已退役 Gateway。
- 9499：核对参数层级与工具公共契约；不要拿内部 batch_delete 示例直接调用 MCP。

分享范围遵守当前租户规范，仅租户范围可读/可编辑；无相应 MCP 能力时说明缺口，不另开直连通道。建字段先核对 change 是否提供 base.create_field、字段类型和目标权限。定义存在不代表所有字段类型均可创建。
