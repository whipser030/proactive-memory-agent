# SQLite LTM 验收记录

1. LTM 按 run/condition/split/trial lane 隔离：已实现。
2. 同 trial 任务串行、不同 trial 受 `n_parallel` 控制：已实现并测试。
3. 旧跨会话布尔配置已移除，统一使用 `memory.harness.ltm.enabled`：已实现。
4. embedding 与 rerank 使用独立 LiteLLM 配置/API key env：已实现。
5. exact KNN 使用 `sqlite-vec`，不使用 ANN/FTS：已实现。
6. vector top 30：已固定为默认值并测试调用边界。
7. rerank top 5：已固定为默认值并测试。
8. rerank 阈值 `>=0.25`：已实现并测试边界值。
9. Schema v1 严格校验 embedding model/dimension：已实现并测试。
10. LTM append-only，无更新、删除、合并、去重和版本迁移：已实现。
11. embedding 输入仅为规范化 `content + scope`：已实现并测试。
12. 文本、metadata、向量同事务写入，向量失败整体回滚：已测试。
13. 失败、中断和 resume 已提交记录立即可见，允许重复：由直接提交和 append-only 保证。
14. Task Profile 在 Action Agent 首次调用前生成：已接入 task-start。
15. Profile 一次调用输出 WM/LTM；LTM 关闭时工具 schema 不含 LTM：已测试。
16. WM/LTM Profile 共享 source event/step：已实现。
17. Profile 格式最多修复一次，失败回退 MEM-001：已实现并测试。
18. Profile 成功时不执行 MEM-001：已在执行路由抑制。
19. 当前任务行不参与自身 LTM 检索：已测试。
20. LTM 写入口仅为 Task Profile 和明确 LTM Trigger：运行时仅暴露这两条路径。
21. Task-start 与运行期 Trigger 共用 vector + rerank 链路：已实现。
22. Task-start 返回 ID 在 session 内 cooldown：已实现。
23. WM/LTM 候选合并后只调用一次 Phase 2；无候选不调用：已实现。
24. LTM runtime 错误 fail-closed，写入现有日志/trajectory/metrics，Action 继续：已实现。
25. 新路径仅输出 `working_memory.json`、`trajectory_memory.json` 和可选 SQLite：已测试无 `memory.json`。
26. 旧 Factory 路径保持原 Agent/Prompt/interval 行为且不导入 LTM：快照与隔离回归通过。
