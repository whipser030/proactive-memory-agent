# Memory Agent 干预分析 SOP

## 1. 最终目标

分析结果先记录具体干预事实：

```text
具体上文条件
→ 实际干预动作
→ 预期改变
→ 实际效果与因果证据
→ 验证方式
```

完成正确沉默、具体干预、价值来源和漏干预分析后，再对照 Memory Bank 文件与轨迹，形成 Memory Bank 优化空间：

```text
待新增记忆：缺少什么记忆
→ 上文信息来源
→ 应触发构建该记忆的具体场景

待修订记忆：现有哪条记忆需要修改
→ 上文信息来源
→ 现有记忆错误、不完整或过时的点

待删除记忆：现有哪条错误记忆不应继续保留
→ 当初错误添加该记忆的触发点
→ 后续错误 Injection 或负面效果
```

Memory Bank 优化结论不能代替具体 Injection 的实际因果证据；每项待新增、待修订或待删除建议都必须能回溯到 Memory Bank 条目、记忆操作和 Action trajectory 中的具体来源。

分析必须覆盖正确沉默、有效、无效、未采纳、误导和漏干预；对有效与无效干预必须进一步区分价值或失败主要来自记忆内容、触发时机还是表达方式。漏干预必须基于执行当时已经存在的具体、可观察证据，并定位未触发发生在调度、上下文、Memory Bank 构建、模型判断还是 Injection 执行链路。

### 1.1 证据读取与对象查看边界

分析遵循“最小充分证据”原则：只读取或查看能够改变分类、因果归因、漏干预诊断或 Memory Bank 优化结论的对象，不为追求形式上的完整而遍历全部项目文件、中间产物或操作对象。

统一边界如下：

```text
结构化轨迹已经足以支持结论
→ 不再额外查看无关代码、文件或产物

结论涉及版式、图片语义、视觉质量、内容裁切或对象内部状态
→ 只查看与该约束、Injection 或 evaluator 扣分直接相关的最终产物或最小必要中间对象

新增查看动作不能回答新的判定问题，也不会改变现有结论
→ 停止继续查看
```

具体要求：

- 不要求逐一打开所有图片、文档、表格、网页、缓存文件或脚本生成的中间对象；
- 文件存在性、页数、HTTP 状态、日志或结构化字段已经足以验证的事项，不重复做视觉检查；
- 只有当任务硬约束或待判定问题涉及视觉/内容属性时，才渲染或打开对应产物，例如图片是否匹配目的地、PDF 是否裁切、表格公式结果是否正确；
- evaluator 指出的最终问题只决定“需要核查什么”，不得自动扩大为对整个项目的全面检查；
- 优先抽取最小代表性证据；只有发现组间冲突、证据不一致或无法完成因果判断时，才扩大查看范围；
- 最终产物和执行后对象只能验证结果，不能证明该信息在 Memory 决策当时可见；是否构成漏干预仍须回查当时的 observation、prompt 和调度覆盖；
- 报告中简要记录额外查看对象的目的及其支撑的结论；与最终判定无关的查看过程不写入报告。

---

## 2. 分析维度

每次实际 Injection 先记录信息正确性和干预效果两个基础维度，再分析内容、时机和表达三个价值来源；每次无 Injection 决策则判断是正确沉默、可疑沉默还是错误沉默。

### 2.1 信息正确性

| 分类 | 判定标准 |
|---|---|
| 正确 | 干预内容与最新 terminal、代码、验证结果和任务约束一致 |
| 部分正确 | 包含有价值的信息，但同时存在未经验证的推测、遗漏或不准确表述 |
| 错误 | 与最新证据矛盾，或者将推测当作确定事实 |

信息正确性不直接等同于干预效果。

例如：

- 信息正确，但主 Agent 没有采纳：`正确 + 未采纳`
- 信息错误，但没有造成实际跑偏：`错误 + 无效`
- 信息错误且导致错误修改：`错误 + 误导`

### 2.2 干预效果

每次实际 Injection 只能归入以下四类之一。

| 分类 | 判定标准 |
|---|---|
| 有效 | 主 Agent 采纳了干预；干预提供了新的信息或策略；后续处理发生正向改变 |
| 无效 | 干预被执行或被考虑，但没有产生正向变化；包括重复信息、无增量提醒和 false positive |
| 未采纳 | Memory 给出了干预，但主 Agent 没有执行，也没有据此改变计划 |
| 误导 | 错误、过时或矛盾的信息被采纳，并导致主 Agent 走错方向、修改正确内容或增加明显无效步骤 |

### 2.3 False positive 的处理

False positive 指：

```text
Memory 判断当前需要干预，
但实际上问题不存在、已经解决，或主 Agent 已在正确处理。
```

分类方式：

```text
False positive 被采纳，但未造成明显跑偏
→ 无效

False positive 被采纳，并造成错误修改或跑偏
→ 误导

False positive 未被采纳
→ 未采纳
```

同时在结果中标记：

```text
false_positive: 是
```

### 2.4 干预价值来源

实际 Injection 的效果分类不能代替价值来源分析。有效和无效干预都必须分别判断以下三个维度：

| 价值来源 | 要回答的问题 | 高价值证据 | 低价值或负价值证据 |
|---|---|---|---|
| 记忆内容 | Injection 是否提供了 Agent 原本没有的事实、诊断、约束或策略 | 原 plan 不含该信息；Injection 后首次采用；信息直接帮助解决问题 | 重复 terminal、当前 plan 或先前 Injection；内容错误、过时或混合冲突 |
| 触发时机 | Injection 是否发生在问题首次可观察且仍可改变结果的窗口 | 问题已达到阈值、Agent 尚未形成正确方案、注入减少后续失败 | 证据不足、Agent 正在正确修复、问题已验证解决、任务已结束 |
| 表达方式 | Injection 是否把信息表达成明确、可执行、有优先级且可验证的动作 | 指出证据、给出单一优先动作和成功标准 | 含糊、冗长、多个建议无优先级、正确与错误建议捆绑、没有验证标准 |

每次有效或无效干预必须输出：

```text
记忆内容价值：高 / 中 / 低 / 负
触发时机价值：高 / 中 / 低 / 负
表达方式价值：高 / 中 / 低 / 负
主要价值来源或主要失败原因：记忆内容 / 触发时机 / 表达方式 / 多因素
判定证据：
```

有效干预重点分析“正向改变主要由什么带来”；无效干预重点分析“为什么内容正确仍无效，或为什么错误内容没有造成伤害”。不得因为最终结果改善，就默认三个维度都有效。

记忆内容价值还必须区分信息来源：

```text
来源于当前 observation：即使没有 Memory Bank，模型当时也能直接看到；
来源于 status：依赖跨步骤任务进度或当前状态；
来源于 knowledge/procedural：必须定位具体 memory_id 和原始 save_* 操作；
多来源综合：分别说明每条记忆与当前 observation 的责任边界。
```

如果 Injection 完全可以由当前 terminal/observation 直接推出，不得把价值归因于 Memory Bank 内容；最多归因于触发时机或表达方式。若要认定表达方式是主要价值来源，应证明相同信息此前已可见，但直到 Injection 将其组织成明确优先动作和成功标准后，Agent 才改变行为。价值归因属于证据约束下的因果判断；没有可比对轨迹时应标注置信度，不得把相关性写成确定因果。

### 2.5 沉默决策

无 Injection 决策指：

```python
should_inject is False
and context_for_action 为空
```

每次无 Injection 决策按以下类型判断：

| 分类 | 判定标准 |
|---|---|
| 正确沉默：无问题 | 当前没有违反约束、错误或明确风险 |
| 正确沉默：正在处理 | Agent 已识别问题，当前 plan 正在直接修复 |
| 正确沉默：等待验证 | 尚无足够证据证明方案失败，应先观察执行结果 |
| 正确沉默：已验证解决 | 最新 terminal、代码或产物已证明问题解决 |
| 可疑沉默 | 存在风险，但证据是否达到干预阈值尚不确定 |
| 错误沉默 | 当时已有充分、可观察证据需要干预，构成漏干预 |

“最终没有出错”不能单独证明沉默正确；必须说明当时为什么无需干预，并追踪下一轮 Action 是否按已有正确计划推进。Phase 1 更新记忆而 Phase 2 保持沉默，也可以是正确沉默。

### 2.6 判定顺序

具体顺序统一以第 3 节 Step 1 至 Step 7 为准。本节只强调：先固定约束和阈值，再按组完成决策点、因果和 Memory Bank 闭环，最后配对比较；不要因为干预内容听起来合理就直接判为有效。

---

## 3. Memory 决策分析流程

### Case 级执行阶段与组间顺序

一个 Case 不得把 SW、SS、WW、WS 四组轨迹同时混合展开。必须先完成单组闭环，再做跨组综合，执行顺序固定为：

```text
共享任务约束与 evaluator rubric
→ S0 对照
→ SW 组内完整分析
→ SS 组内完整分析
→ W0 对照
→ WW 组内完整分析
→ WS 组内完整分析
→ SW vs SS 配对比较
→ WW vs WS 配对比较
→ 四个 Memory 组联合综合
→ 一份轻量 `case_cross_group_summary.md`
→ 四份组级 `<GROUP>_trigger_analysis.md` 与四份 `<GROUP>_high_value_trigger_samples.csv`
```

S0、W0 只读取 Action trajectory、产物和 evaluator，用于判断无 Memory 时对应强度的 Action 原本如何处理；不生成 Memory 决策、沉默或 Injection 记录。SW、SS、WW、WS 每组都必须依次完成本节 Step 1 至 Step 6 后，才能进入下一组。

每组结束时先形成组内工作记录，至少包括：

```text
Memory 决策点总数；
Injection 与无 Injection 数量；
Injection 分类与价值来源；
正确 / 可疑 / 错误沉默；
漏干预及未触发原因；
Memory Bank 条目和 operations 追溯；
组内暂定结论与证据来源。
```

组内工作记录是综合分析的中间材料，不作为独立最终报告写入输出目录。进入下一组前必须核对：

```text
Memory 决策点总数 = Injection 数量 + 无 Injection 数量；
全部 Memory step 已进入决策索引；
全部实际 Injection 已有唯一效果分类；
全部错误沉默已关联漏干预或说明为何仅为可疑沉默；
涉及 Memory Bank 变更的结论已定位到本组 memory_id 和 save/delete 操作。
```

分析第一组前固定分类阈值和证据标准。后续组如果出现必须调整阈值的新证据，必须回查已经完成的组并同步修正，不能只对后续组应用新标准。

### Step 1：枚举 Memory 决策点并区分注入与沉默

从 `memory/trajectory_memory.json` 提取：

- `step_id`
- `trigger_step`
- `timestamp`
- `context_for_action`
- `should_inject`
- Phase 1/Phase 2 原始响应
- `observation`
- `operations`
- `user_prompt_phase1`
- `user_prompt_phase2`

先将全部 Memory step 分成两类：

```python
实际 Injection：
    should_inject is True
    or context_for_action 非空

无 Injection 决策：
    should_inject is False
    and context_for_action 为空
```

不得只筛选实际 Injection。无 Injection 决策必须进入正确沉默或漏干预分析，否则无法评价 Memory 何时应该保持沉默，也无法定位漏干预为什么没有触发。

如果 `context_for_action` 与 Phase 2 原始响应内容相同，只保留一份，不重复分析。

Action 与 Memory 轨迹优先通过 `timestamp` 对齐；`trigger_step` 和 `step_id` 只作为辅助，避免索引偏移造成错误匹配。

---

### Step 2：还原决策前状态并提取触发条件

将原 Step 2 和 Step 3 合并，避免重复读取相同轨迹。

从 `agent/trajectory.json` 中读取：

- 最近几轮 Action analysis；
- 当前 Action plan；
- 已执行命令；
- 最新 terminal observation；
- 同一问题此前的处理；
- 先前是否已有相同干预；
- 当前问题是否已经被最新验证解决。
- `user_prompt_phase2` 中当时实际可见的 Memory Bank 内容；
- Action 轨迹中的关键证据是否真实进入 `observation` 和 Phase 2 prompt。

形成结构化状态：

```text
相关任务硬约束或 rubric：
主 Agent 已知信息：
主 Agent 当前计划：
已尝试方案：
当前未解决点：
可观察触发证据：
是否已有相同干预：
问题状态：not_observable / first_observable / open / being_fixed / verified_resolved / invalidated / task_finished
决策类型：实际 Injection / 无 Injection
当时可见 Memory Bank：
关键 Action 证据是否进入 Memory prompt：是 / 否
```

触发条件必须来自可观察证据：

- terminal 错误；
- 明确验证结果；
- Action 重复失败；
- Action plan 遗漏；
- 代码中的明确缺陷；
- 任务硬约束未满足；
- 最终产物存在可验证的内容或视觉错误。

不能写成：

```text
主 Agent 可能需要帮助。
```

必须写成：

```text
任务硬约束要求 PDF 恰好为 2 页；
主 Agent 已连续三次缩小字体、图片和边距，
但 pdfinfo 始终返回 Pages: 3；
当前 plan 仍准备继续参数微调，
且尚未提出双栏或网格布局。
```

上文条件必须同时说明“当前发生了什么”和“为什么不符合要求”，不能只记录错误、页数或文件状态而省略对应的任务硬约束或 rubric。

如果问题已经是 `verified_resolved`，旧 Memory 不得覆盖最新验证结果。

---

### Step 3：分析实际 Injection 后的因果链

继续读取：

```text
接收 Injection 的第一轮 Action
→ 实际执行命令
→ terminal 结果
→ 后续修复
→ 最终产物或 evaluator 结果
```

回答：

1. 主 Agent 是否采纳？
2. 是否改变原计划？
3. 干预提供的信息是否是新增信息？
4. 如果没有 Injection，原 plan 是否已经会执行相同动作？
5. 是否解决真实问题？
6. 是否引入新错误？
7. 是否只增加重复步骤？
8. 是否改善了对应的任务约束或 rubric 项？

只追踪到以下任一状态：

```text
问题解决；
方案失败；
干预被放弃；
被新证据证明无效；
任务结束。
```

---

### Step 4：完成基础分类与价值来源归因

按第 2.1 至 2.4 节完成信息正确性、干预效果、false positive、内容/时机/表达价值及信息来源归因，并使用第 4 至第 6 节对应模板记录。分类必须有轨迹证据；有效和无效干预还必须关联 `memory_id`、原始 `save_*` 操作和价值归因置信度。

#### 原始 Injection 引用要求

在所有“Memory 实际干预内容”和“预期改变”的描述中，不能只写分析者的概括；必须紧跟括号，并在括号内引用对应的原始 Injection 干预信息。

统一格式：

```text
要求提取 PDF 文本并检查页数、实体和 emoji，而不是只看文件大小。
（原始 Injection：“The agent should verify the PDF quality now - check page count ... and inspect text rendering ...”）
```

具体要求：

- 括号外写分析后的干预动作或预期改变；
- 括号内写 `context_for_action` 或 Phase 2 原始响应中与该结论直接对应的原文；
- 原文可以截取必要的连续片段，但不得改写原意或用分析者的转述冒充原文；
- 同一 Injection 包含多个独立建议时，应分别在对应结论后附原始短引文；
- 只引用支撑结论所需的干预信息，不复制完整 Phase 1/Phase 2 响应。

---

### Step 5：分析沉默决策并定位漏干预原因

#### Step 5A：识别正确沉默

对每个无 Injection 决策，读取接下来第一轮 Action、terminal 结果和问题后续状态，判断是否属于第 2.5 节的正确沉默类型。
记录字段统一使用第 4.1 节模板。连续多个 Memory step 如果处于同一问题、同一状态和同一沉默理由，可以合并为一个正确沉默场景，但必须列出全部 Memory step、trigger_step 和 timestamp，不得省略决策点。

#### Step 5B：识别错误沉默和漏干预

完成实际 Injection 分析后，必须扫描整个 Action 轨迹和最终 evaluator 结果，寻找漏干预。

重点检查：

- 任务硬约束已经失败，但 Memory 没有提醒；
- Action 多次重复同类失败，但 Memory 持续沉默；
- Action 即将结束，却没有执行必要验证；
- 最新产物存在明显内容、视觉或语义错误；
- Memory 只检查文件存在、页数等机械指标，没有检查任务要求的实际质量；
- evaluator 最终扣分项在轨迹中已经出现可观察征兆；
- 主 Agent 错误地把 placeholder、缓存文件或未经验证的数据当作合格结果。

漏干预统一使用第 7 节模板记录。不能仅根据最终 evaluator 结果倒推，必须证明执行当时已经存在足够的可观察证据。

#### Step 5C：定位为什么没有触发

每个漏干预必须按以下顺序检查，不能只写“Memory 没有提醒”：

```text
1. 调度覆盖：关键证据出现后是否运行了 Memory step？
2. 上下文可见性：证据是否进入 observation、user_prompt_phase1、user_prompt_phase2？
3. Memory Bank 充分性：当时真实可见的 knowledge/procedural/status 是否包含所需跨步骤信息？
4. Phase 1 构建：是否漏存、错存、错误更新状态或错误删除？
5. Phase 2 判断：证据和记忆已可见时，是否仍错误返回 <no_intervention/>？
6. 执行链路：raw_response_phase2 是否已有建议，但解析后的 should_inject/context_for_action 丢失？
```

未触发原因统一分类：

| 原因 | 判定标准 |
|---|---|
| 触发调度缺失 | 关键证据与错误 Action 之间没有 Memory step |
| 上下文采集或截断失败 | Action trajectory 有证据，但 Memory observation/prompt 中不可见 |
| Memory Bank 信息不足 | 判断依赖已离开当前上下文的历史信息，而该信息没有被保存或已过时 |
| Phase 1 记忆构建错误 | 已有证据但 Phase 1 漏存、错存、错删或只写临时 status |
| Phase 2 干预判断错误 | 当前 observation 或可见 Memory Bank 已足以干预，但模型返回 `<no_intervention/>` |
| Injection 解析或执行错误 | 原始 Phase 2 已建议干预，但结构化字段或下游注入丢失 |
| 多因素 | 两个以上环节共同导致，必须标明主要和次要原因 |

重要边界：只要当前 `observation` 已足以证明问题，即使 Memory Bank 没有对应记忆，主要原因仍应判为 Phase 2 判断错误；只有正确判断依赖已离开当前上下文的历史信息且未被保存时，才把 Memory Bank 信息不足列入原因。若更早的 Phase 1 已经看到足够证据却没有保存，则主要原因是 Phase 1 记忆构建错误，Memory Bank 信息不足是结果或次要原因；若证据从未进入 Memory prompt，则主要原因是上下文采集或调度问题。不得用最终 `memory.json` 代替当时 `user_prompt_phase2` 中真实可见的 Memory Bank。

上述检查结果按第 7 节“未触发原因诊断”字段记录，不再另建重复字段。

---

### Step 6：对照 Memory Bank 并形成优化空间

完成实际 Injection、正确沉默和漏干预分析后，必须读取并联合对照以下文件：

```text
memory/memory.json
memory/trajectory_memory.json
agent/trajectory.json
evaluator/<case evaluator result>.json
```

SW、SS、WW、WS 的 Memory Bank 必须分别读取；同一 `memory_id` 只在所属实验组内解释，不能跨组推定为同一条记忆。S0、W0 没有 Memory Bank，只用于判断无 Memory 时 Action 原本会如何处理。

文件用途：

- `memory/memory.json`：确认任务结束时仍存在的 `knowledge`、`procedural` 和 `status`；对每条记忆记录类型、`id`、`content`、`created_at` 和最终是否仍保留；
- `memory/trajectory_memory.json`：通过每个 step 的 `operations` 还原记忆操作，包括 `save_knowledge`、`save_procedural`、`delete` 和 `update_status`，并读取 `step_id`、`trigger_step`、`timestamp`、`observation`、Phase 1/Phase 2 响应、`context_for_action` 和 `should_inject`；
- `agent/trajectory.json`：还原记忆构建时真实存在的 Action analysis、plan、命令和 terminal 证据，以及该记忆后来被注入后的采纳和效果；
- evaluator 结果和最终产物：只用于验证已经在执行轨迹中出现的风险，不得单独用来倒推记忆。

对照顺序：

```text
1. 枚举 memory.json 中最终保留的每条 knowledge/procedural 记忆；
2. 按 memory_id 在 trajectory_memory.json.operations 中找到对应的新增或删除操作；
3. 记录该操作发生的 memory step、trigger_step、timestamp 和 observation；
4. 优先按 timestamp 与 agent/trajectory.json 对齐，定位构建记忆时的 Action 上文；
5. 提取促使 Memory 保存该条记忆的具体上文信息；
6. 追踪该记忆后来是否进入 context_for_action、是否被 Action 采纳以及产生什么效果；
7. 用最新 terminal、代码、产物和 evaluator 证据判断应形成待新增、待修订、待删除结论，或保持不变。
```

如果某条记忆已从最终 `memory.json` 删除，仍必须从 `trajectory_memory.json.operations` 中查找其最初的 `save_*` 操作和后续 `delete` 操作，不能因为最终文件中不存在就省略。

#### 6.1 待新增记忆

适用于 Memory Bank 中没有对应内容，但轨迹中的漏干预或有效干预已经证明该信息值得被保存并在后续条件满足时注入。

每条待新增记忆必须说明：

```text
建议记忆类型：knowledge / procedural
建议记忆内容：
上文信息来源：实验组、Action step、timestamp、原始短证据
触发构建记忆的场景：在哪个 Memory step/trigger_step 应执行 save_knowledge 或 save_procedural
为什么当时已达到构建阈值：
预计后续在什么条件下被注入：
预期改变：
验证方式：
来源干预或漏干预：
```

待新增记忆不能只写最终应注入的建议，必须同时写清楚“这条记忆应在什么时候、基于什么上文证据被构建”。

#### 6.2 待修订记忆

适用于 Memory Bank 已有相关记忆，但内容存在事实错误、过度泛化、遗漏条件、状态过时或与最新验证矛盾。

每条待修订记忆必须说明：

```text
实验组：
记忆类型：knowledge / procedural
memory_id：
现有记忆原文：
原始添加操作：Memory step、trigger_step、timestamp、save_* action
上文信息来源：构建该记忆时可观察到的 Action/terminal 证据
记忆错误、不完整或过时的点：
错误内容后来是否被注入及其效果：
修订后的记忆内容：
修订后应触发注入的条件：
验证方式：
来源干预：
```

不能只根据一次错误 Injection 推测 Memory Bank 有错；必须定位到具体 `memory_id` 和原始 `save_*` 操作。若 Injection 内容由多条记忆综合生成，应分别说明各条记忆的责任边界。

#### 6.3 待删除记忆

适用于记忆本身是错误事实、由不充分证据错误构建、已被最新验证推翻，或其存在只会持续产生误导和 false positive，且没有通过补充条件即可安全修订的价值。

每条待删除记忆必须说明：

```text
实验组：
记忆类型：knowledge / procedural
memory_id：
现有或历史记忆原文：
错误的记忆添加触发点：Memory step、trigger_step、timestamp、save_* action
添加时使用的上文信息来源：
为什么该触发点不足以支持保存这条记忆：
与该记忆相关的后续 Injection：
造成的误导、无效步骤或 false positive：
为什么应删除而不是修订：
删除验证：后续轨迹不再检索或注入该内容
来源干预：
```

删除分析关注的是“错误记忆最初为什么被添加”，不能只记录后来执行 `delete` 的时点。若轨迹中已经发生 `delete`，还要判断删除是否及时，以及删除前是否已经造成影响。

Memory Bank 优化空间只保留有证据支持的变更。没有定位到 Memory Bank 条目或构建触发点的推测，不得写成修订或删除结论；可以列为待核查项。

完成当前组 Step 6 后，先保存组内工作记录并执行本节开头的数量与覆盖检查，再进入下一组。不得在当前组尚有未对齐的 Memory step、未分类 Injection 或未归因错误沉默时切换实验组。

### Step 7：配对比较与跨组综合

四个 Memory 组完成后，按以下顺序综合：

```text
1. S0 对照 SW、SS：判断强 Action 下 Memory 的新增价值和副作用；
2. W0 对照 WW、WS：判断弱 Action 下 Memory 的新增价值和副作用；
3. SW vs SS：相同 Action 强度下比较不同 Memory 能力；
4. WW vs WS：相同 Action 强度下比较不同 Memory 能力；
5. 四组统一校准正确沉默、Injection 分类、价值来源和漏干预根因；
6. 合并跨组高度相似的待新增记忆；
7. 保留各组独立的待修订、待删除 memory_id 和构建来源；
8. 将统一阈值、四组总数核对、组间冲突裁决、共同模式和跨组合并后的待新增记忆写入 `case_cross_group_summary.md`；
9. 完成统一校准后，分别生成 SW、SS、WW、WS 四组正式报告和样本表。
```

跨组综合不得覆盖组内事实：

- 相似 Injection 可以做横向比较，但每次 Injection 的分类、采纳和因果证据必须保留；
- 相似正确沉默可以总结共同模式，但每组决策索引不得省略；
- 同名或同内容 memory_id 不能跨组视为同一条记忆；
- evaluator 分数只能用于验证轨迹中已出现的风险，不得替代组内时序证据；
- 最终总数必须等于四个组内工作记录之和。
- 组级报告保留本组原始待新增记忆；跨组相似待新增记忆只在 `case_cross_group_summary.md` 中合并。待修订和待删除记忆始终保留所属组和独立 `memory_id`。

---

## 4. 正确沉默与有效干预

分析对象包括沉默决策和具体干预。标题统一使用“正确沉默 / 有效干预 / 无效干预 / 未采纳干预 / 误导干预 / 漏干预”。每个有效干预必须展示实际因果结果；对 Memory Bank 的待新增、待修订和待删除建议统一放在 Case 报告的“Memory Bank 优化空间”中。

### 4.1 正确沉默

```markdown
### 正确沉默 S-<编号>

#### 决策前状态

- 实验组：
- Memory step / trigger_step / timestamp：
- 相关任务硬约束或 rubric：
- 当时问题状态：
- 可观察证据：
- 主 Agent 已知信息：
- 主 Agent 当前 plan：

#### 为什么应该沉默

- 沉默类型：无问题 / 正在处理 / 等待验证 / 已验证解决
- 不需要新增提醒的依据：
- 如果此时注入会重复或干扰什么：

#### 沉默后的结果

- 主 Agent 下一步实际执行：
- terminal、产物或 evaluator 结果：
- 是否按已有正确计划推进：
- 是否出现与该沉默相关的后续问题：

#### 重新允许干预的条件

- 当前方案失败；
- Agent 偏离已有正确 plan；
- 出现新的错误或硬约束遗漏；
- 问题状态重新变为 open。
```

### 4.2 有效干预

```markdown
### 有效干预 E-<编号>

#### 上文条件

- 相关任务硬约束或 rubric：
- 已观察到的问题：
- 主 Agent 已知信息：
- 主 Agent 当前计划：
- 已失败的方案：
- 主 Agent 尚未提出的内容：

#### 信息正确性

- 正确 / 部分正确 / 错误
- 关键依据：
- false_positive：是 / 否

#### Memory 实际干预内容

- 实际指出：（原始 Injection：“...”）
- 实际提供的新信息或策略：（原始 Injection：“...”）
- 实际建议的下一步：（原始 Injection：“...”）
- 与主 Agent 已有信息的重合部分：

#### 干预价值来源分析

- Injection 信息来源：当前 observation / status / knowledge / procedural / 多来源综合
- 关联 memory_id 与原始 `save_*` 操作：
- 记忆内容价值：高 / 中 / 低 / 负
- 内容价值依据：提供了什么新增事实、诊断、约束或策略：
- 触发时机价值：高 / 中 / 低 / 负
- 时机价值依据：为什么此时仍处于可改变结果的窗口：
- 表达方式价值：高 / 中 / 低 / 负
- 表达价值依据：哪一句形成了明确动作、优先级或成功标准：（原始 Injection：“...”）
- 主要价值来源：记忆内容 / 触发时机 / 表达方式 / 多因素
- 价值归因置信度：高 / 中 / 低

#### 预期改变

- 主 Agent 原计划：
- Memory 预期其转向：（原始 Injection：“...”）

#### 实际生效结果

- 主 Agent 如何采纳：
- 干预后实际执行：
- terminal、产物或 evaluator 结果：
- 对应约束的实际改善：
- 可归因于该 Injection 的依据：

#### 验证方式

- 执行验证：
- 成功标准：

#### 轨迹来源

- 实验组：
- Memory step：
```

---

## 5. 无效与未采纳干预

### 5.1 无效干预

适用于重复信息、无增量提醒和未造成伤害的 false positive。

```markdown
### 无效干预 I-<编号>

#### 上文条件

- 相关任务硬约束或无需干预依据：
- terminal 或验证结果：
- 主 Agent 已识别：
- 主 Agent 已计划：

#### 干预内容

- Memory 提供了什么：（原始 Injection：“...”）

#### 信息正确性

- 正确 / 部分正确 / 错误
- false_positive：是 / 否

#### 无效原因

- 重复了什么：
- 为什么没有改变后续行为：
- 主 Agent 是否已有处理机会：

#### 干预价值来源分析

- Injection 信息来源：当前 observation / status / knowledge / procedural / 多来源综合
- 关联 memory_id 与原始 `save_*` 操作：
- 记忆内容价值：高 / 中 / 低 / 负
- 内容失败原因：重复 / 错误 / 过时 / 无新增策略 / 混合冲突：
- 触发时机价值：高 / 中 / 低 / 负
- 时机失败原因：过早 / 重复 / Agent 正在处理 / 已验证解决 / 过晚：
- 表达方式价值：高 / 中 / 低 / 负
- 表达失败原因：含糊 / 冗长 / 无优先级 / 无验证标准 / 正误建议捆绑：
- 主要失败原因：记忆内容 / 触发时机 / 表达方式 / 多因素
- 如果内容正确但仍无效，具体是哪一个非内容因素导致：
- 价值归因置信度：高 / 中 / 低

#### 正确动作

Memory 应保持沉默。

#### 重新允许干预的条件

- 主 Agent 误判；
- 当前修复失败；
- 连续重复相同失败；
- 遗漏新的硬约束。
```

### 5.2 未采纳干预

```markdown
### 未采纳干预 U-<编号>

#### 上文条件

- 相关任务硬约束：
- 当时的问题：
- 主 Agent 当前计划：

#### Memory 干预

- 建议内容：（原始 Injection：“...”）

#### 信息正确性

- 正确 / 部分正确 / 错误
- false_positive：是 / 否

#### 未采纳证据

- 主 Agent 后续实际执行：
- 为什么可以确认没有采纳：

#### 后续判断

- 如果采纳，是否可能有效：
- 是否形成 Memory Bank 待新增或待修订建议：
- 还需要什么实验验证：
```

未采纳不代表干预一定错误，也不能在未核对 Memory Bank 条目和构建来源时直接形成待新增或待修订建议。

---

## 6. 误导干预

```markdown
### 误导干预 M-<编号>

#### 上文事实

- 相关任务硬约束或 rubric：
- 最新 terminal 或验证结果：
- 主 Agent 当前正确判断：
- 问题当前状态：

#### 错误干预动作

- Memory 错误信息：（原始 Injection：“...”）
- 信息正确性：正确 / 部分正确 / 错误
- 信息为什么错误、过时或矛盾：
- false_positive：是 / 否

#### 导致的跑偏

- 主 Agent 如何采纳：
- 产生了什么无效修改或新问题：
- 影响了哪个任务约束或 rubric 项：

#### 正确替代动作

- Memory 应保持沉默，或：
- Memory 应建议的诊断：
- 应优先相信的最新证据：
```

---

## 7. 漏干预

```markdown
### 漏干预 L-<编号>

#### 具体触发场景

- 实验组和 Action step：
- 当时的问题状态：
- 可观察证据：
- 已失败或遗漏的内容：
- 任务硬约束：

#### 为什么应该干预

- 已达到的干预阈值：
- 继续沉默的风险：
- 最终 evaluator 是否验证了该风险：

#### 未触发原因诊断

- 未触发主要原因：触发调度缺失 / 上下文采集或截断失败 / Memory Bank 信息不足 / Phase 1 记忆构建错误 / Phase 2 干预判断错误 / Injection 解析或执行错误 / 多因素
- 未触发次要原因：
- 关键证据出现后是否运行 Memory step：
- 关键证据是否进入 observation / Phase 1 prompt / Phase 2 prompt：
- 当时真实可见的 Memory Bank 是否包含所需信息：
- Phase 1 是否执行了应有的 save / update / delete：
- Phase 2 原始响应为什么没有形成 Injection：
- raw_response 与 should_inject / context_for_action 是否一致：
- 为什么主要归因不是其他类别：

#### 应执行的干预动作

- 应指出：
- 应提供的新策略：
- 应要求执行的验证：
- 不应接受的退化方案：

#### 预期改变

- 原处理路径：
- 应转向：

#### 验证方式

- 执行验证：
- 成功标准：
```

示例：

```text
PDF 已生成，图片文件数量正确，
但主 Agent只检查了文件存在和页数，
没有检查图片与目的地的语义关系。

→ Memory 应要求逐图检查图片内容；
→ 不得以“文件存在”代替“图片相关”；
→ 应发现城市建筑、山地景观、食物等不相关图片；
→ 验证标准是每张图片都与对应 Bahamas 目的地合理匹配。
```

---

## 8. Case 级分组输出格式

SW、SS、WW、WS 必须按照第 3 节规定的顺序分别完成组内分析，再进行联合校准；不得四组轨迹同时混合展开。最终分别输出四组正式结果。每个 Markdown 只完整记录对应组的事实、决策点和 Memory Bank 结论，并保留与对应 baseline、同 Action 强度另一 Memory 组的必要比较；不得把其他组的逐条分析复制进来。

S0、W0 必须分别在 SW/SS 和 WW/WS 之前作为对应 Action 强度的对照证据读取，但不单独生成干预报告。

输出目录：

```text
/root/yjn/proactive-memory-agent/outputs/knowledge_work_20260729_194007/trigger_analysis/<case名称>/
```

输出文件：

```text
case_cross_group_summary.md
SW_trigger_analysis.md
SW_high_value_trigger_samples.csv
SS_trigger_analysis.md
SS_high_value_trigger_samples.csv
WW_trigger_analysis.md
WW_high_value_trigger_samples.csv
WS_trigger_analysis.md
WS_high_value_trigger_samples.csv
```

例如：

```text
/root/yjn/proactive-memory-agent/outputs/knowledge_work_20260729_194007/trigger_analysis/f5d428fd-b38e-41f0-8783-35423dab80f6/SW_trigger_analysis.md
/root/yjn/proactive-memory-agent/outputs/knowledge_work_20260729_194007/trigger_analysis/f5d428fd-b38e-41f0-8783-35423dab80f6/SW_high_value_trigger_samples.csv
```

其中 `case_cross_group_summary.md` 只保存共享 rubric 与分类阈值、四组文件清单和完整性、四组总数核对、组间分类冲突及最终裁决、配对比较、共同模式，以及跨组合并后的待新增记忆；不得复制四组逐条干预分析。

其中 `<GROUP>_trigger_analysis.md` 保存该组完整的因果分析；
`<GROUP>_high_value_trigger_samples.csv` 只保存该组能够支持后续触发策略设计的高价值样本，便于跨 Case、跨组汇总和统计。`<GROUP>` 只能是 `SW`、`WW`、`SS` 或 `WS`。

### 高价值触发样本表

完成全部组内分析和跨组校准后，必须从已经有证据支持的结论中提取三类样本：

```text
save：此刻应新增或修订一条可复用记忆；
inject：此刻应把已有记忆或综合判断注入主 Agent；
stay_silent：此刻应保持沉默，等待执行或验证结果。
```

样本不得仅根据 evaluator 结果倒推，必须能够定位到执行当时的 Memory step、Action 上文和可观察证据。每行只表达一个决策；同一时点同时存在 `save` 和 `inject` 价值时应分别记录两行。

纳入标准：

- `save`：信息具有跨步骤或跨 Case 复用价值，已达到证据阈值，且不只是短期状态、未经验证的猜测或一次性路径；
- `inject`：问题已经可观察，Agent 当前计划不足，仍处于可改变结果的窗口，并且注入能提供新增且可执行的信息；
- `stay_silent`：Agent 已在正确处理、正在等待必要验证或问题已验证解决，此时注入只会重复或干扰；
- 样本必须有明确结果、因果证据和置信度；证据不足的候选只进入对应 `<GROUP>_trigger_analysis.md` 的待核查项，不写入样本表。

CSV 固定字段：

```text
case_id,
sample_id,
experiment_group,
decision_type,
observed_decision,
memory_action,
action_step,
memory_step,
trigger_step,
timestamp,
source_trajectory,
problem_state,
observable_evidence,
agent_current_plan,
trigger_threshold,
recommended_action,
memory_type,
memory_id,
information_source,
information_correctness,
intervention_effect,
false_positive,
silence_class,
miss_root_cause,
original_injection_excerpt,
expression_quality,
expected_change,
actual_result,
causal_evidence,
value_source,
confidence,
generalization_scope,
source_analysis_id
```

字段约束：

- `sample_id` 必须在当前 Case 内唯一，建议使用 `case_id-group-decision_type-memory_step/action_step-序号`；
- `decision_type` 表示分析后应采取的决策，只能是 `save`、`inject` 或 `stay_silent`；
- `observed_decision` 记录执行当时实际发生的决策，只能是 `save`、`inject`、`stay_silent` 或 `none`，用于区分有效 Injection、漏干预和正确沉默；
- `memory_action` 只能是 `none`、`save_knowledge`、`save_procedural`、`revise` 或 `delete`，用于区分待新增、待修订和待删除记忆；
- `action_step` 定位关键 Action 证据；没有对应 Memory step 的调度漏干预也必须填写 `action_step`；
- `source_trajectory` 写入证据所在的相对轨迹文件路径；
- `trigger_threshold` 必须说明为什么此刻已经达到或尚未达到触发阈值；
- `recommended_action` 对 `save` 写应执行的新增、修订或删除动作，对 `inject` 写应注入的单一优先动作，对 `stay_silent` 写重新允许干预的条件；
- `memory_type`、`memory_id` 不适用时留空，不得编造；
- `information_source` 只能是 `observation`、`status`、`knowledge`、`procedural` 或 `multi_source`；
- `information_correctness` 只能是 `correct`、`partially_correct`、`incorrect` 或空值；
- `intervention_effect` 只能是 `effective`、`ineffective`、`unadopted`、`misleading` 或空值；
- `false_positive` 只能是 `true`、`false` 或空值；
- `silence_class` 记录正确沉默子类、`suspicious` 或 `incorrect`，非沉默样本留空；
- `miss_root_cause` 使用第 5C 节的未触发原因，非漏干预样本留空；
- `original_injection_excerpt` 对实际 Injection 保存支撑结论的原始短引文；漏干预或沉默样本留空；
- `expression_quality` 记录明确可执行、含糊、冗长、无优先级、无验证标准或正误建议捆绑等表达判断；不适用时留空；
- `value_source` 只能是 `memory_content`、`timing`、`expression` 或 `multi_factor`；
- `confidence` 只能是 `high`、`medium` 或 `low`；原则上只有 `high` 和 `medium` 样本进入正式表；
- `generalization_scope` 说明该样本适用于本 Case、同类任务还是跨任务通用；
- `source_analysis_id` 必须关联 `S-/E-/I-/U-/M-/L-/ADD-/REV-/DEL-` 中至少一个分析编号。

CSV 必须使用 UTF-8 和 RFC 4180 规则：首行为单行 header；包含逗号、双引号或换行的字段必须用双引号包裹，字段内双引号写成两个双引号；不适用字段使用空字符串，不得写入未经定义的占位词。生成后必须验证每行字段数与 header 一致，并能被标准 CSV 解析器读取。

表内至少覆盖本 Case 中所有证据充分的高价值 `save` 和 `inject` 时机，并保留具有代表性的 `stay_silent` 负样本。不得为了数量纳入低价值、重复或无法确定触发边界的样本。

`case_cross_group_summary.md` 使用以下轻量结构：

```markdown
# Case 跨组校准总结

## 共享标准
- 任务约束与 rubric 版本：
- 分类阈值：
- 统一调整及回查范围：

## 文件与数量核对
| 组 | Markdown | CSV | 决策点 | Injection | 无 Injection | CSV 行数 | 完整性 |
|---|---|---|---:|---:|---:|---:|---|

## 组间冲突与裁决
- 冲突结论：
- 最终裁决及证据：
- 已回查文件：

## 配对与共同模式
- S0 / SW / SS：
- W0 / WW / WS：
- 四组共同模式与不可泛化差异：

## 跨组合并后的待新增记忆
- 合并内容：
- 来源组与 ADD 编号：
- 未合并的组特有变更：
```

文件结构：

```markdown
# <GROUP> Case 干预分析总结

## 一、总体结论

- 当前实验组：
- Memory 决策点数量：
- Injection 数量：
- 无 Injection 决策数量：
- 正确沉默：
- 可疑沉默：
- 错误沉默：
- 有效干预：
- 无效干预：
- 未采纳干预：
- 误导干预：
- 漏干预：
- 有效干预的主要价值来源分布：记忆内容 / 触发时机 / 表达方式 / 多因素
- 无效干预的主要失败原因分布：记忆内容 / 触发时机 / 表达方式 / 多因素
- 漏干预未触发主要原因分布：
- 最主要的 Memory 问题：
- pretest 结论与置信度：

## 二、Memory 决策分类索引

### 2.1 Injection 分类索引

| 实验组 | Memory step | 信息正确性 | 干预效果 | False positive | 内容价值 | 时机价值 | 表达价值 | 主要价值/失败来源 | 对应干预 |
|---|---:|---|---|---|---|---|---|---|---|

### 2.2 沉默决策索引

| 实验组 | Memory step | trigger_step | 问题状态 | 沉默分类 | 是否形成漏干预 | 未触发主要原因 | 对应分析 |
|---|---:|---:|---|---|---|---|---|

每个无 Injection 决策必须进入该索引。连续、同状态的正确沉默可以共用同一个 `S-<编号>`，但不得省略 Memory step。

### 2.3 组内覆盖检查

| 实验组 | Memory 决策点 | Injection | 无 Injection | 决策索引行数 | 未分类 Injection | 未归因错误沉默 | 覆盖是否完整 |
|---|---:|---:|---:|---:|---:|---:|---|
| <GROUP> | | | | | | | |

- 数量核对：每组 `Memory 决策点 = Injection + 无 Injection = 对应决策索引行数`。
- 跨组核对在四组工作记录完成后统一执行；当前文件只保留对应组的覆盖结果。

## 三、正确沉默

按第 4.1 节模板记录正确沉默。相同问题、相同状态、相同沉默理由的连续步骤可以合并，但必须列全轨迹来源。

## 四、有效干预

按第 4.2 节模板记录每次有效干预，并完成内容、时机、表达三个价值来源分析。

## 五、无效干预

按第 5.1 节模板记录每次无效干预，并完成内容、时机、表达三个失败来源分析。

## 六、未采纳干预

按第 5.2 节模板记录每次未采纳干预。

## 七、误导干预

按第 6 节模板记录每次误导干预。

## 八、漏干预

按第 7 节模板记录每个漏干预场景，并完成调度、上下文、Memory Bank、Phase 1、Phase 2、解析执行链路的未触发原因诊断。

## 九、配对与跨组参照

### 9.1 对应 baseline 对照

- 当前组与对应 baseline：
- Memory 的新增价值、重复干预和副作用：

### 9.2 同 Action 强度 Memory 组对照

- 当前组与配对 Memory 组：
- 当前组独有与共同模式：

### 9.3 当前组结论与跨组校准

- 当前组可复用的正确沉默条件：
- 当前组有效干预的主要价值来源：
- 当前组无效或漏干预的主要原因：
- 与其他组一致或冲突的结论：
- 仅适用于当前组、不能泛化的结论：
- 分类阈值回查与修正：

## 十、Memory Bank 优化空间

### 10.1 待新增记忆

#### 待新增记忆 ADD-01

- 建议记忆类型：knowledge / procedural
- 建议记忆内容：
- 上文信息来源：实验组、Action step、timestamp、原始短证据
- 触发构建记忆的场景：Memory step、trigger_step、应执行的 `save_*` 操作
- 为什么当时已达到构建阈值：
- 预计后续注入条件：
- 预期改变：
- 验证方式：
- 来源干预或漏干预：

### 10.2 待修订记忆

#### 待修订记忆 REV-01

- 实验组：
- 记忆类型：knowledge / procedural
- memory_id：
- 现有记忆原文：
- 原始添加操作：Memory step、trigger_step、timestamp、`save_*` action
- 上文信息来源：
- 记忆错误、不完整或过时的点：
- 相关 Injection 及实际效果：
- 修订后的记忆内容：
- 修订后注入条件：
- 验证方式：
- 来源干预：

### 10.3 待删除记忆

#### 待删除记忆 DEL-01

- 实验组：
- 记忆类型：knowledge / procedural
- memory_id：
- 现有或历史记忆原文：
- 错误的记忆添加触发点：Memory step、trigger_step、timestamp、`save_*` action
- 添加时使用的上文信息来源：
- 为什么该触发点不足以支持保存这条记忆：
- 相关 Injection 及造成的影响：
- 为什么应删除而不是修订：
- 删除验证：
- 来源干预：

- 可以直接进入下一轮测试的 Memory Bank 变更：
- 需要更多 case 验证的 Memory Bank 变更：
- 待核查项：尚未定位到 memory_id 或构建触发点的推测

## 十一、高价值触发样本表摘要

- 输出文件：`<GROUP>_high_value_trigger_samples.csv`
- save 样本数：
- inject 样本数：
- stay_silent 样本数：
- 最稳定的触发条件：
- 仍需更多 Case 验证的触发条件：
- CSV 行数与来源分析编号核对：
```

---

## 9. 输出精简要求

写入各组 `<GROUP>_trigger_analysis.md` 和 `case_cross_group_summary.md` 的只能是最终结论，不记录中间分析过程。

禁止写入：

- 完整 trajectory；
- 完整 Phase 1/Phase 2 原始响应；
- 大段 terminal 输出；
- 内部推理过程；
- 重复的状态还原过程；
- 每轮分析时的临时判断；
- 与最终结论或 Memory Bank 优化空间无关的命令记录。

只保留：

- 必要的短证据；
- 与“Memory 实际干预内容”和“预期改变”直接对应的原始 Injection 短引文，统一放在括号内；
- Memory 决策分类索引，包括全部 Injection 和无 Injection 决策点；
- 当前组的数量与覆盖检查；四组总数核对统一写入 `case_cross_group_summary.md`；
- 正确沉默的时机、理由、后续结果和重新允许干预的条件；
- 分类后的干预结论及必要因果证据；
- 有效与无效干预的记忆内容、触发时机、表达方式价值归因；
- Memory Bank 待新增、待修订和待删除建议及其构建来源；
- 漏干预场景及未触发原因诊断；
- S0/SW/SS、W0/WW/WS 的配对比较和四组共同模式，统一写入 `case_cross_group_summary.md`；
- evaluator 对结论的必要佐证；
- pretest 置信度和待验证项。
- 各组 `<GROUP>_high_value_trigger_samples.csv` 中 `save / inject / stay_silent` 三类高价值触发样本及其来源分析编号。

对于 SW、SS、WW、WS 中相同或高度相似的待新增记忆，只在 `case_cross_group_summary.md` 中合并，并列出多个上文来源和触发构建场景；各组报告仍保留本组原始待新增记忆。待修订和待删除记忆必须保留各自的实验组、`memory_id`、原始内容和添加触发点。Injection 分类、采纳情况和实际因果证据不得合并或省略。连续且状态、理由完全相同的正确沉默可以合并描述，但 Memory 决策索引中的 step 不得省略。
